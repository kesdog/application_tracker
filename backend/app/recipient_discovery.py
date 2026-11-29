"""Tracker-owned persistent jobs with a global five-job lease limit."""
import asyncio
import hashlib
from datetime import timedelta, timezone
from uuid import uuid4

from fastapi.encoders import jsonable_encoder
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app import invalidation, work, recipient_investigations
from app.applications import ApplicationNotFound, InvalidApplication, get_application
from app.followup_templates import RevisionConflict
from app.recipient_reports import PageReports, research_settings
from app.models import Application, ApplicationStatus, ContactType, FollowUp, FollowUpChannel, FollowUpStatus, RecipientCandidate, RecipientDiscovery, RecipientInvestigation, RecipientQueueControl, utc_now
from app.work_schemas import FollowUpUpdate

LIMIT=5
ACTIVE=('QUEUED','RUNNING')


def context(application):
    return {'company':application.company,'job_title':application.job_title,'job_url':application.job_url,'location':application.location,
        'mail_evidence_version': hashlib.sha256((application.email_reference or '').encode()).hexdigest()}


def eligible(application):
    return application and not application.deleted_at and application.status != ApplicationStatus.CLOSED and application.outcome is None


def missing_query():
    return select(FollowUp).join(Application).where(Application.deleted_at.is_(None),Application.status != ApplicationStatus.CLOSED,
        Application.outcome.is_(None),FollowUp.status != FollowUpStatus.SENT,FollowUp.archived_at.is_(None),
        FollowUp.channel != FollowUpChannel.PHONE,func.length(func.trim(func.coalesce(FollowUp.recipient_email,''))) == 0)


def queue_locked(session,application,refresh_pages=False):
    job=session.scalar(select(RecipientDiscovery).where(RecipientDiscovery.application_id == application.id))
    investigation = session.scalar(select(RecipientInvestigation).where(RecipientInvestigation.application_id == application.id))
    if investigation and investigation.state == 'PAUSED':
        recipient_investigations.release(investigation, 'WAITING_AGENT')
        investigation.available_at = utc_now()
    if job and job.state in ACTIVE:
        # Automatic preparation may have queued this job before the user chose
        # a limit or requested fresh pages. Update waiting work without creating
        # a duplicate; an in-flight run keeps its original inputs.
        if job.state == 'QUEUED':
            job.context = context(application)
            job.page_limit = application.recipient_page_limit or research_settings(session)['recipient_page_limit']
            if refresh_pages:
                job.refresh_pages = True
                job.requested_at = utc_now()
        return job,False
    if job is None:
        job=RecipientDiscovery(application_id=application.id)
        session.add(job)
    job.state='QUEUED'
    job.context=context(application)
    job.requested_at=utc_now()
    job.started_at=job.completed_at=job.lease_until=job.lease_id=job.error=None
    job.warnings=[]
    job.page_limit=application.recipient_page_limit or research_settings(session)['recipient_page_limit']
    job.refresh_pages=refresh_pages
    job.page_counts={}
    return job,True


def enqueue_new_application(session, application):
    """Schedule missing email research atomically with local creation/import."""
    if not eligible(application):
        return
    # A missing posting is researched even when a recipient is already known.
    if (application.job_url and (application.contact_type == ContactType.PHONE
            or (application.contact_email or '').strip())):
        return
    # Respect existing work, including manually paused or failed searches.
    if session.scalar(select(RecipientDiscovery.id).where(RecipientDiscovery.application_id == application.id)) is None:
        queue_locked(session, application)


def enqueue_prepared(session, application, item):
    """Queue once, in the transaction that finishes preparing the local message."""
    from app.sync.domain import imported_record
    if (not eligible(application) or item.channel == FollowUpChannel.PHONE or item.archived_at
            or item.status == FollowUpStatus.SENT or (item.recipient_email or '').strip()
            or not item.prepared_at or not (item.subject or '').strip() or not (item.body or '').strip()
            or imported_record(session, 'application', application.id)
            or imported_record(session, 'followup', item.id)):
        return
    # Existing candidates and failed searches remain available for an explicit
    # retry; preparing another message must not repeatedly crawl the employer.
    existing = session.scalar(select(RecipientDiscovery.id).where(RecipientDiscovery.application_id == application.id))
    if existing is None:
        queue_locked(session, application)


def is_paused(session):
    control = session.get(RecipientQueueControl, 1)
    return bool(control and control.paused)


def release(job, state):
    # Revoke the lease before interrupting I/O. Late results from that run can
    # no longer replace candidates or overwrite a newly prioritized run.
    job.state = state
    job.lease_id = job.lease_until = None
    job.completed_at = utc_now() if state == 'PAUSED' else None


def set_paused(session, paused):
    session.execute(text('BEGIN IMMEDIATE'))
    control = session.get(RecipientQueueControl, 1)
    if control is None:
        control = RecipientQueueControl(id=1)
        session.add(control)
    control.paused, control.updated_at = paused, utc_now()
    if paused:
        for job in session.scalars(select(RecipientDiscovery).where(RecipientDiscovery.state == 'RUNNING')):
            release(job, 'QUEUED')
        for investigation in session.scalars(select(RecipientInvestigation).where(RecipientInvestigation.state == 'RUNNING')):
            recipient_investigations.release(investigation, 'WAITING_AGENT', 'Recipient research paused.')
    session.commit()
    return queue_state(session)


def pause_application(session, application_id):
    session.execute(text('BEGIN IMMEDIATE'))
    get_application(session, application_id)
    job = session.scalar(select(RecipientDiscovery).where(RecipientDiscovery.application_id == application_id))
    if job is None:
        raise ApplicationNotFound('Recipient search not found')
    investigation = session.scalar(select(RecipientInvestigation).where(RecipientInvestigation.application_id == application_id))
    if investigation and investigation.state in (*recipient_investigations.ACTIVE, 'AUTH_REQUIRED'):
        recipient_investigations.release(investigation, 'PAUSED', 'Recipient research paused for this application.')
        release(job, 'PAUSED')
    elif job.state in ACTIVE:
        release(job, 'PAUSED')
    session.commit()
    invalidation.publish(session, 'recipient.updated', application_id)
    return job_read(job)


def prioritize(session, application_id):
    session.execute(text('BEGIN IMMEDIATE'))
    application = get_application(session, application_id)
    if not eligible(application):
        raise InvalidApplication('Recipient searches require an open application')
    investigation = session.scalar(select(RecipientInvestigation).where(RecipientInvestigation.application_id == application_id))
    job = session.scalar(select(RecipientDiscovery).where(RecipientDiscovery.application_id == application_id))
    if not job or not investigation or investigation.state not in (*recipient_investigations.ACTIVE, 'PAUSED'):
        job, _ = queue_locked(session, application)
    elif investigation.state == 'PAUSED':
        recipient_investigations.release(investigation, 'WAITING_AGENT')
        investigation.available_at = utc_now()
        job.state = 'COMPLETED'  # Resume the retained evidence, without recrawling.
    job.priority = (session.scalar(select(func.max(RecipientDiscovery.priority))) or 0) + 1
    running = session.scalar(select(func.count()).select_from(RecipientDiscovery).where(RecipientDiscovery.state == 'RUNNING')) or 0
    if job.state == 'QUEUED' and not is_paused(session) and running >= LIMIT:
        victim = session.scalar(select(RecipientDiscovery).where(RecipientDiscovery.state == 'RUNNING',
            RecipientDiscovery.id != job.id).order_by(RecipientDiscovery.priority, RecipientDiscovery.started_at).limit(1))
        if victim:
            release(victim, 'QUEUED')
    session.commit()
    invalidation.publish(session, 'recipient.updated', application_id)
    return job_read(job)


def enqueue(session,application_id,refresh_pages=False):
    session.execute(text('BEGIN IMMEDIATE'))
    application=get_application(session,application_id)
    if not eligible(application):
        raise InvalidApplication('Recipient searches require an open application')
    restart_investigation(session, application_id)
    job,_=queue_locked(session,application,refresh_pages)
    session.commit()
    return job_read(job)


def restart_investigation(session, application_id):
    """An explicit retry can recover a terminal failure without editing the job."""
    investigation = session.scalar(select(RecipientInvestigation).where(RecipientInvestigation.application_id == application_id))
    if investigation and investigation.state in ('NO_EMAIL', 'PORTAL_ONLY', 'UNRESOLVED', 'BLOCKED_PROVIDER', 'AUTH_REQUIRED'):
        recipient_investigations.release(investigation, 'CANCELLED', 'Explicit retry requested; rebuilding crawler evidence.')


def enqueue_missing(session):
    session.execute(text('BEGIN IMMEDIATE'))
    ids=session.scalars(missing_query().with_only_columns(FollowUp.application_id).distinct()).all()
    count=0
    for application_id in ids:
        restart_investigation(session, application_id)
        _,created=queue_locked(session,session.get(Application,application_id))
        count+=int(created)
    session.commit()
    return {'queued':count,'applications':len(ids),'concurrency_limit':LIMIT}


def job_read(job):
    if not job:
        return None
    return {'id':job.id,'state':job.state,'requested_at':job.requested_at.replace(tzinfo=timezone.utc),
        'started_at':job.started_at.replace(tzinfo=timezone.utc) if job.started_at else None,
        'completed_at':job.completed_at.replace(tzinfo=timezone.utc) if job.completed_at else None,
        'attempts':job.attempts,'error':job.error,'warnings':job.warnings,
        'page_limit':job.page_limit,'refresh_pages':job.refresh_pages,'page_counts':job.page_counts,'priority':job.priority}


def application_state(session,application_id):
    app=get_application(session,application_id)
    investigation = session.scalar(select(RecipientInvestigation).where(RecipientInvestigation.application_id == application_id))
    candidates=list(session.scalars(select(RecipientCandidate).where(RecipientCandidate.application_id == application_id)))
    candidates.sort(key=lambda c: (-c.value.get('contact_priority',{}).get('score',0),
        not bool(c.value.get('email')), c.value.get('name') or c.value.get('email') or '', c.id))
    followups=session.scalars(select(FollowUp).where(FollowUp.application_id == application_id,FollowUp.channel != FollowUpChannel.PHONE,
        FollowUp.status != FollowUpStatus.SENT,FollowUp.archived_at.is_(None)).order_by(FollowUp.sequence_number))
    return {'job':job_read(session.scalar(select(RecipientDiscovery).where(RecipientDiscovery.application_id == application_id))),
        'investigation': recipient_investigations.read(investigation),
        'queue_paused':is_paused(session),
        'page_limit': app.recipient_page_limit or research_settings(session)['recipient_page_limit'],
        'page_limit_override': app.recipient_page_limit,
        'application_revision': app.revision,
        'default_page_limit': research_settings(session)['recipient_page_limit'],
        'followups':[{'id':f.id,'sequence_number':f.sequence_number,'revision':f.revision,'recipient_email':f.recipient_email,'recipient_name':f.recipient_name} for f in followups],
        'candidates':[{'id':c.id,**c.value,'context_current':c.context == context(app) and
            (not c.value.get('investigation_id') or bool(investigation and investigation.state == 'VERIFIED'
                and investigation.context == recipient_investigations.context(session, app)))} for c in candidates],
        'missing_followups':session.scalar(select(func.count()).select_from(missing_query().where(FollowUp.application_id == application_id).subquery())) or 0}


def queue_state(session):
    eligible_rows = (Application.deleted_at.is_(None), Application.status != ApplicationStatus.CLOSED, Application.outcome.is_(None))
    counts=dict(session.execute(select(RecipientDiscovery.state,func.count()).join(Application)
                               .where(*eligible_rows).group_by(RecipientDiscovery.state)).all())
    jobs = session.execute(select(RecipientDiscovery, Application).join(Application).where(
        *eligible_rows, RecipientDiscovery.state.in_((*ACTIVE, 'PAUSED')))
        .order_by(RecipientDiscovery.priority.desc(), Application.date_applied.desc(),
                  RecipientDiscovery.requested_at.desc(), RecipientDiscovery.id).limit(20)).all()
    return {'queued':counts.get('QUEUED',0),'running':counts.get('RUNNING',0),'failed':counts.get('FAILED',0),
        'paused':is_paused(session),'paused_jobs':counts.get('PAUSED',0),
        'jobs':[{**job_read(job),'application_id':app.id,'company':app.company,'job_title':app.job_title,
                 'date_applied':app.date_applied} for job,app in jobs],
        'missing_followups':session.scalar(select(func.count()).select_from(missing_query().subquery())) or 0,'concurrency_limit':LIMIT}


def claim(engine,stopping=None,application_ids=None):
    with Session(engine) as session:
        session.execute(text('BEGIN IMMEDIATE'))
        if (stopping is not None and stopping.is_set()) or is_paused(session):
            session.rollback()
            return None
        now=utc_now()
        scope = [] if application_ids is None else [RecipientDiscovery.application_id.in_(application_ids)]
        for expired in session.scalars(select(RecipientDiscovery).where(*scope,RecipientDiscovery.state=='RUNNING',RecipientDiscovery.lease_until <= now)):
            expired.state='QUEUED'
            expired.lease_id=expired.lease_until=None
        session.flush()
        running=session.scalar(select(func.count()).select_from(RecipientDiscovery).where(RecipientDiscovery.state=='RUNNING')) or 0
        if running >= LIMIT:
            session.commit()
            return None
        for job in session.scalars(select(RecipientDiscovery).join(Application).where(*scope,RecipientDiscovery.state=='QUEUED')
                .order_by(RecipientDiscovery.priority.desc(), Application.date_applied.desc(),
                          RecipientDiscovery.requested_at.desc(), RecipientDiscovery.id)):
            app=session.get(Application,job.application_id)
            if app and 'mail_evidence_version' not in job.context:
                # Upgrade an otherwise-current queued search from the earlier
                # public-only context format instead of cancelling it on startup.
                current = context(app)
                if job.context == {k: v for k, v in current.items() if k != 'mail_evidence_version'}:
                    job.context = current
            if not eligible(app) or context(app) != job.context:
                job.state='CANCELLED'
                job.error='Application closed or changed; request a new search if needed.'
                job.completed_at=now
                continue
            job.state='RUNNING'
            job.lease_id=str(uuid4())
            job.lease_until=now+timedelta(seconds=180)
            job.started_at=now
            job.attempts+=1
            job.page_limit=app.recipient_page_limit or research_settings(session)['recipient_page_limit']
            result={'id':job.id,'lease_id':job.lease_id,'application_id':job.application_id,'context':dict(job.context),
                'source':app.source, 'contract_type':app.contract_type,
                'email_reference':app.email_reference,
                'page_limit':job.page_limit,'refresh_after':job.requested_at.isoformat() if job.refresh_pages else None}
            session.commit()
            invalidation.publish(session,'recipient.updated',job.application_id)
            return result
        session.commit()
        return None


def owns_lease(engine, claimed):
    with Session(engine) as session:
        job = session.get(RecipientDiscovery, claimed['id'])
        if not job or job.state != 'RUNNING' or job.lease_id != claimed['lease_id']:
            return False
        app = session.get(Application, job.application_id)
        return (eligible(app) and context(app) == job.context
            and app.email_reference == claimed.get('email_reference')
            and app.source == claimed.get('source') and app.contract_type == claimed.get('contract_type'))


def complete(engine,claimed,result=None,error=None,requeue=False):
    with Session(engine) as session:
        session.execute(text('BEGIN IMMEDIATE'))
        job=session.get(RecipientDiscovery,claimed['id'])
        if not job or job.state != 'RUNNING' or job.lease_id != claimed['lease_id']:
            return False
        app=session.get(Application,job.application_id)
        if (not eligible(app) or context(app) != job.context
                or app.email_reference != claimed.get('email_reference')
                or app.source != claimed.get('source') or app.contract_type != claimed.get('contract_type')):
            job.state='CANCELLED'
            job.error='Application changed; old discovery results were discarded.'
        elif requeue:
            job.state='QUEUED'
        elif error:
            job.state='FAILED'
            job.error=error[:500]
            from app.recipient_investigations import enqueue as escalate
            escalate(session, app, {'outcome': 'FAILED', 'warnings': [job.error], 'diagnostics': {'failure_stage': 'crawler'}})
        else:
            job.state=result.get('outcome','COMPLETED')
            job.error=result.get('error')
            job.warnings=result.get('warnings',[])[:20]
            job.page_counts={k:result.get('diagnostics',{}).get(k,0) for k in ('fetched_pages','reused_pages')}
            if result.get('posting_search'):
                job.page_counts['posting_search'] = result['posting_search']
            job.page_counts['research'] = {k: result.get('diagnostics', {}).get(k) for k in
                ('source_provenance', 'mailbox', 'stages', 'completion', 'search_attempts', 'pages') if k in result.get('diagnostics', {})}
            from app.recipient_investigations import enqueue as escalate, verified
            investigation = session.scalar(select(RecipientInvestigation).where(RecipientInvestigation.application_id == app.id))
            retained = [c.value for c in session.scalars(select(RecipientCandidate).where(
                RecipientCandidate.application_id == job.application_id))
                if c.context == job.context and c.value.get('investigation_id') and verified(c.value)
                and investigation and investigation.state == 'VERIFIED'
                and investigation.context == recipient_investigations.context(session, app)]
            session.execute(delete(RecipientCandidate).where(RecipientCandidate.application_id == job.application_id))
            values = list({v.get('email') or v.get('name'): v for v in result.get('candidates', [])+retained}.values())
            for value in values[:30]:
                session.add(RecipientCandidate(application_id=job.application_id,context=dict(job.context),value=value))
            escalate(session, app, {**result, 'candidates': values})
        job.lease_id=job.lease_until=None
        job.completed_at=None if job.state == 'QUEUED' else utc_now()
        session.commit()
        invalidation.publish(session,'recipient.updated',job.application_id)
        return True


def choose(session,application_id,followup_id,candidate_id,revision,settings):
    session.execute(text('BEGIN IMMEDIATE'))
    candidate=session.get(RecipientCandidate,candidate_id)
    app=get_application(session,application_id)
    if not candidate or candidate.application_id != application_id:
        raise ApplicationNotFound('Recipient candidate not found for this application')
    if candidate.context != context(app):
        raise RevisionConflict('The job changed since discovery. Fetch recipients again.')
    if candidate.value.get('investigation_id'):
        investigation = session.get(RecipientInvestigation, candidate.value['investigation_id'])
        if (not investigation or investigation.state != 'VERIFIED'
                or investigation.context != recipient_investigations.context(session, app)):
            raise RevisionConflict('The application changed since the agent investigation. Review a current finding.')
    if candidate.value.get('excluded'):
        raise InvalidApplication('This contact has conflicting or unsuitable evidence. Choose another recipient.')
    if (candidate.value.get('contact_priority', {}).get('outreach_eligible') is not True
            or candidate.value.get('company_match') != 'confirmed'):
        raise InvalidApplication('Verify the hiring employer and recruitment purpose, then enter a confirmed recipient manually.')
    if candidate.value.get('requires_review') or candidate.value.get('stale') or any(
            candidate.value.get('fit',{}).get(d,{}).get('state') == 'mismatch' for d in ('region','sector')):
        raise InvalidApplication('Refresh stale evidence or verify region/team fit and enter a confirmed recipient manually.')
    if not candidate.value.get('email'):
        raise InvalidApplication('No published email was found for this person. Enter a confirmed address manually.')
    if not eligible(app):
        raise InvalidApplication('Reopen the application before choosing a recipient')
    item=work.update_followup(session,application_id,followup_id,
        FollowUpUpdate(recipient_email=candidate.value['email'],recipient_name=candidate.value.get('name'),
                       recipient_source_url=candidate.value['source_url'],expected_revision=revision),settings=settings,commit=False)
    return work.finish(session,item)


class RecipientScheduler:
    def __init__(self,engine,settings,researcher=None,mail_provider=None,*,application_ids=None):
        self.engine=engine
        self.application_ids=application_ids
        self.stop=asyncio.Event()
        self.tasks=[]
        self.researcher=researcher
        self.available=True
        if researcher is None:
            try:
                from app.recipient_research import PublicRecipientResearch
                from app.recipient_mail import ApplicationMailResearch
                reports=PageReports(engine)
                reports.import_legacy(settings.app_data_dir/'recipient-web-cache.sqlite3')
                self.researcher=PublicRecipientResearch(settings.app_data_dir/'recipient-search-cache.sqlite3', reports,
                    ApplicationMailResearch(mail_provider))
            except ImportError:
                self.available=False

    def start(self):
        if self.available:
            self.tasks=[asyncio.create_task(self.worker()) for _ in range(LIMIT)]

    async def close(self):
        self.stop.set()
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks,return_exceptions=True)
        if self.researcher and hasattr(self.researcher,'close'):
            await self.researcher.close()

    async def watch_lease(self, claimed, research):
        while not research.done():
            await asyncio.sleep(.5)
            if not await asyncio.to_thread(owns_lease, self.engine, claimed):
                research.cancel()
                return

    async def worker(self):
        while not self.stop.is_set():
            claim_task=asyncio.create_task(asyncio.to_thread(claim,self.engine,self.stop,self.application_ids))
            try:
                claimed=await asyncio.shield(claim_task)
            except asyncio.CancelledError:
                # Cancelling an asyncio future cannot stop the SQLite thread.
                # Wait for its claim and release that lease before closing.
                claimed=await claim_task
                if claimed:
                    await asyncio.to_thread(complete,self.engine,claimed,requeue=True)
                raise
            if not claimed:
                try:
                    await asyncio.wait_for(self.stop.wait(),timeout=1)
                except TimeoutError:
                    pass
                continue
            monitor = None
            try:
                research_context={**claimed['context'],'application_id':claimed['application_id'],
                    'source':claimed.get('source'), 'contract_type':claimed.get('contract_type'),
                    'email_reference':claimed.get('email_reference'),
                    'page_limit':claimed['page_limit'],'refresh_after':claimed['refresh_after']}
                research = asyncio.create_task(self.researcher.discover(research_context))
                monitor = asyncio.create_task(self.watch_lease(claimed, research))
                result=await asyncio.wait_for(research,timeout=120)
                await asyncio.to_thread(complete,self.engine,claimed,result)
            except asyncio.CancelledError:
                await asyncio.to_thread(complete,self.engine,claimed,requeue=True)
                # A revoked job stops only its research, not its worker. Actual
                # application shutdown still releases the lease and exits.
                if self.stop.is_set() or asyncio.current_task().cancelling():
                    raise
            except Exception as exc:
                await asyncio.to_thread(complete,self.engine,claimed,error=f'Discovery failed ({type(exc).__name__}). Retry or enter a recipient manually.')
            finally:
                if monitor:
                    monitor.cancel()
                    await asyncio.gather(monitor, return_exceptions=True)
