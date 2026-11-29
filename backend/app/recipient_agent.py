"""Bounded investigation tools and optional hosted consumer for the shared queue."""
import asyncio
from datetime import timedelta
from uuid import uuid4

from pydantic import Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import recipient_investigations as queue
from app.models import AgentCredential, RecipientInvestigation, utc_now
from app.applications import InvalidApplication, ApplicationNotFound
from app.recipient_reports import PageReports, derived_report, durable_call
from app.recipient_research import PublicRecipientResearch, RECIPE, usable_url, normalized, employer_excerpt
from app.recipient_sources import vacancy_snapshot, enrich_recruiting_links, source_host, platform, application_routes
from app.mailbox_matching import company_identity, role_identity


class InspectRequest(queue.LeaseRequest):
    url: str = Field(min_length=8, max_length=2048)


class SearchRequest(queue.LeaseRequest):
    purpose: str = Field(pattern='^(exact_vacancy|employer_careers|recruiting_contact)$')


def state(session, provider=None, executor=None):
    counts = {}
    for row in session.scalars(select(RecipientInvestigation)):
        counts[row.state] = counts.get(row.state, 0)+1
    credential = session.get(AgentCredential, 1)
    external_configured = bool(credential and all(credential.permissions.get(k) for k in ('read', 'edit')))
    try:
        readable = bool(provider and hasattr(provider, 'can_read_messages') and provider.can_read_messages())
    except Exception:
        readable = False
    connection = executor.status() if executor and hasattr(executor, 'status') else {}
    return {'counts': counts, 'concurrency_limit': queue.LIMIT,
        'executor': {'mode': 'configured_worker' if executor else 'external_agent',
            'configured': bool(executor) or external_configured, **connection,
            'state': 'investigating' if counts.get('RUNNING') else
                'ready' if connection.get('connected') else
                'blocked' if connection.get('connection_state') in ('auth_required', 'unavailable', 'provider_blocked') else
                'waiting_for_agent' if counts.get('WAITING_AGENT') or counts.get('RETRY') else 'idle'},
        'mailbox': {'available': readable,
            'message': None if readable else 'Reconnect Google in Settings → Connections to inspect linked application messages. Public investigation remains available.',
            'settings_url': '#/settings?tab=connections'}}


class InvestigationTools:
    """The REST/MCP agent and a configured consumer use this same bounded path."""
    def __init__(self, engine, settings, provider=None, researcher_factory=None):
        self.engine, self.settings, self.provider = engine, settings, provider
        self.researcher_factory = researcher_factory or (lambda: PublicRecipientResearch(settings.app_data_dir/'recipient-agent-search.sqlite3'))

    def _reserve(self, data, owner, kind, url=''):
        with Session(self.engine) as session:
            session.execute(text('BEGIN IMMEDIATE'))
            row, app = queue.owned(session, data.task_id, data.lease_id, owner)
            current = [o for o in row.observations if o.get('attempt') == row.attempts and o.get('kind') == kind]
            budget = {'page': 6, 'search': 2, 'mailbox': 1}[kind]
            if len(current) >= budget:
                raise InvalidApplication('This investigation attempt reached its evidence budget. Report the evidence or a bounded retryable outcome.')
            observation = {'id': str(uuid4()), 'kind': kind, 'attempt': row.attempts, 'url': url,
                'at': utc_now().isoformat(), 'report': {'outcome': 'pending'}}
            row.observations = row.observations+[observation]
            value = {k: getattr(app, k) for k in ('id', 'company', 'job_title', 'job_url', 'location', 'source', 'contract_type', 'email_reference')}
            value['employer_context'] = row.evidence.get('diagnostics', {}).get('employer_context')
            # Previously inspected exact listings may establish a legitimate
            # employer-domain trail, but arbitrary search hits never do.
            for old in row.observations:
                trail = old.get('report', {}).get('trail') or {}
                if trail.get('employer_context'):
                    value['employer_context'] = trail['employer_context']
                if not value['job_url'] and trail.get('vacancy_url'):
                    value['job_url'] = trail['vacancy_url']
                listing = old.get('report', {}).get('listing_evidence') or {}
                if old.get('employer_supported') and listing.get('employer_url'):
                    value['employer_context'] = {'domain': source_host(listing['employer_url']), 'status': 'confirmed',
                        'company': app.company, 'evidence_source': 'inspected_exact_application_vacancy', 'evidence_url': old['url']}
            session.commit()
            return observation, value

    def _save(self, data, owner, observation):
        with Session(self.engine) as session:
            session.execute(text('BEGIN IMMEDIATE'))
            row, app = queue.owned(session, data.task_id, data.lease_id, owner)
            row.observations = [observation if o['id'] == observation['id'] else o for o in row.observations]
            row.lease_until = min(utc_now()+timedelta(seconds=180), row.claimed_at+timedelta(minutes=15))
            row.updated_at = utc_now()
            session.commit()
        return observation

    async def inspect(self, data, owner):
        if not usable_url(data.url) or source_host(data.url).endswith('google.com'):
            raise InvalidApplication('Inspect a public vacancy/employer URL. Use the scoped mailbox operation for private messages.')
        observation, app = self._reserve(data, owner, 'page', data.url)
        researcher = self.researcher_factory()
        try:
            page = await asyncio.wait_for(researcher.web.crawl(data.url, recipe=RECIPE, contacts=True,
                structured=True, mode='auto', employer=app['company'], vacancy_url=app['job_url'], include_text=True,
                refresh=True, max_tokens=14000), timeout=22)
            page = enrich_recruiting_links(researcher.web, data.url, page, 'auto')
            page['listing_evidence'] = vacancy_snapshot(researcher.web, data.url, page, 'auto')
            page['employer_excerpt'] = employer_excerpt(app['company'], page.get('text', ''))
            listing = page['listing_evidence']
            exact = (company_identity(listing.get('declared_employer') or '') == company_identity(app['company'])
                and role_identity(listing.get('declared_title') or '') == role_identity(app['job_title']))
            context = app.get('employer_context') or {}
            host = source_host(page['url'])
            root = context.get('domain') or ''
            linked = context.get('status') == 'confirmed' and root and (host == root or host.endswith('.'+root))
            recognized_posting = platform(data.url)[1] == 'job_board' and listing.get('route', {}).get('kind') == 'specific'
            observation['employer_supported'] = bool((exact and (data.url == app['job_url'] or recognized_posting)) or linked)
            observation['application_links'] = application_routes(researcher.web, data.url)
            observation['report'] = derived_report(page, data.url)
            await PageReports(self.engine).page(app['id'], data.url,
                {k: app[k] for k in ('company', 'job_title', 'job_url', 'location')},
                lambda: asyncio.sleep(0, result=page), refresh_after=utc_now())
        except Exception as exc:
            observation['report'] = {'outcome': 'access_or_extraction_failure', 'error_type': type(exc).__name__}
        finally:
            await researcher.close()
        return await asyncio.to_thread(self._save, data, owner, observation)

    async def search(self, data, owner):
        observation, app = self._reserve(data, owner, 'search')
        # Callers choose the purpose, not a free-form query. No mailbox text,
        # user address or private message identifiers can enter public search.
        company = app['company']
        if normalized(company) in ('employer not disclosed', 'alternance', ''):
            observation['report'] = {'outcome': 'employer_identity_missing', 'results': []}
            return self._save(data, owner, observation)
        query = {'exact_vacancy': f"{company} {app['job_title']} {app['location'] or ''}",
            'employer_careers': f'{company} official careers recruitment',
            'recruiting_contact': f'{company} recrutement candidature contact'}[data.purpose]
        researcher = self.researcher_factory()
        try:
            result = await asyncio.wait_for(researcher.web.search(query[:300], limit=8, max_tokens=8000), timeout=22)
            observation['report'] = {'outcome': result.get('outcome', 'unknown'),
                'results': [{k: hit.get(k) for k in ('url', 'title', 'snippet')} for hit in result.get('results', []) if usable_url(hit.get('url', ''))][:8]}
        except Exception as exc:
            observation['report'] = {'outcome': 'provider_failure', 'error_type': type(exc).__name__}
        finally:
            await researcher.close()
        return await asyncio.to_thread(self._save, data, owner, observation)

    def mailbox(self, data, owner):
        from app.recipient_mail import ApplicationMailResearch
        from app.mailbox_evidence import read_evidence
        from app.mailbox_evidence import months_before
        from datetime import datetime, timezone
        observation, app = self._reserve(data, owner, 'mailbox')
        messages = []
        provider = self.provider

        class Capture:
            def can_read_messages(self):
                return bool(provider and hasattr(provider, 'can_read_messages') and provider.can_read_messages())
            def application_message_metadata(self, message_id):
                return provider.application_message_metadata(message_id)
            def application_message(self, message_id):
                message = provider.application_message(message_id)
                evidence = read_evidence(message)
                if (message.get('id') == message_id and int(message.get('internal_date') or 0)/1000 >=
                        months_before(datetime.now(timezone.utc).timestamp(), 3, 'Europe/Paris')):
                    messages.append({'id': message_id, 'headers': {k: v for k, v in evidence.headers.items()
                        if k in ('from', 'reply-to', 'subject', 'date', 'auto-submitted')},
                        'current_text': evidence.current_text[:6000], 'untrusted_evidence': True})
                return message

        result = ApplicationMailResearch(Capture()).discover(app)
        observation['url'] = next((c['source_url'] for c in result['candidates']), '')
        observation['report'] = {'outcome': 'results' if result['candidates'] else 'unavailable_or_no_verified_reply',
            'candidates': result['candidates'], 'attempts': result['attempts'], 'trail': result.get('trail')}
        observation['employer_supported'] = bool(result['candidates'])
        value = self._save(data, owner, observation)
        # Persist only derived evidence. The provider's mailbox bodies never
        # become search terms, page reports or public tool arguments.
        return {**value, 'scoped_messages': messages}  # Transient private response only.


class InvestigationWorker:
    """Owns reconciliation and an optional executor, without simulating agents.

    An installed host may inject an executor with async investigate(packet,
    tools, claim). Otherwise connected REST/MCP agents claim the persistent
    queue; it stays WAITING_AGENT until an actual consumer claims it.
    """
    def __init__(self, engine, settings, provider=None, executor=None, *, application_ids=None):
        self.engine, self.provider, self.executor = engine, provider, executor
        self.application_ids = application_ids
        self.tools = InvestigationTools(engine, settings, provider)
        self.stop = asyncio.Event()
        self.tasks = []
        self.backfill_done = False
        self.consumer_id = str(uuid4())

    def start(self):
        self.tasks = [asyncio.create_task(self.run())]
        if self.executor:
            self.tasks += [asyncio.create_task(self.consume(i)) for i in range(queue.LIMIT)]

    def reconcile(self):
        try:
            ready = bool(self.provider and hasattr(self.provider, 'can_read_messages') and self.provider.can_read_messages())
        except Exception:
            ready = False
        with Session(self.engine) as session:
            session.execute(text('BEGIN IMMEDIATE'))
            if not self.backfill_done:
                queue.backfill(session, self.application_ids)
            queue.reconcile(session, ready, self.application_ids)
            session.commit()
            self.backfill_done = True

    async def run(self):
        while not self.stop.is_set():
            await durable_call(self.reconcile)
            if self.executor and hasattr(self.executor, 'ensure_ready'):
                await self.executor.ensure_ready()
            try:
                await asyncio.wait_for(self.stop.wait(), 5)
            except TimeoutError:
                pass

    async def consume(self, index):
        owner = f'configured-worker:{self.consumer_id}:{index}'
        while not self.stop.is_set():
            if hasattr(self.executor, 'available') and not self.executor.available:
                try: await asyncio.wait_for(self.stop.wait(), 2)
                except TimeoutError: pass
                continue  # Never consume attempts because configuration alone exists.
            with Session(self.engine) as session:
                claim = queue.claim(session, owner, application_ids=self.application_ids)
            if not claim:
                try:
                    await asyncio.wait_for(self.stop.wait(), 2)
                except TimeoutError:
                    pass
                continue
            try:
                with Session(self.engine) as session:
                    packet = queue.packet(session, claim['id'])
                claim['consumer_id'] = owner
                research = asyncio.create_task(self.executor.investigate(packet, self.tools, claim))
                monitor = asyncio.create_task(self.watch_lease(claim, owner, research))
                try:
                    result = await asyncio.wait_for(research, 150)
                finally:
                    monitor.cancel()
                    await asyncio.gather(monitor, return_exceptions=True)
                data = queue.Resolution.model_validate({**result, 'task_id': claim['id'], 'lease_id': claim['lease_id']})
                with Session(self.engine) as session:
                    queue.resolve(session, data, owner)
            except asyncio.CancelledError:
                with Session(self.engine) as session:
                    row = session.get(RecipientInvestigation, claim['id'])
                    if row and row.lease_id == claim['lease_id']:
                        if row.lease_until and row.lease_until <= utc_now() and not self.stop.is_set():
                            queue.retry(row, 'Agent lease expired before completion.')
                        else:
                            queue.release(row, 'WAITING_AGENT', 'Worker stopped; evidence retained.')
                        session.commit()
                if self.stop.is_set() or asyncio.current_task().cancelling(): raise
            except Exception as exc:
                with Session(self.engine) as session:
                    row = session.get(RecipientInvestigation, claim['id'])
                    if row and row.lease_id == claim['lease_id']:
                        queue.retry(row, f'Investigation executor failed ({type(exc).__name__}).')
                        session.commit()

    async def watch_lease(self, claim, owner, research):
        while not research.done():
            await asyncio.sleep(1)
            def current():
                with Session(self.engine) as session:
                    try: queue.owned(session, claim['id'], claim['lease_id'], owner)
                    except (ValueError, ApplicationNotFound): return False
                    return True
            if not await asyncio.to_thread(current):
                research.cancel()
                return

    async def close(self):
        self.stop.set()
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        if self.executor and hasattr(self.executor, 'close'):
            await self.executor.close()
