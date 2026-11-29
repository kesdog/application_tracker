import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json

from sqlalchemy import select, func
from sqlalchemy.orm import Session
import pytest
from webtoolbox import merge_and_rank
from webtoolbox.contacts import extract_contacts
from webtoolbox.cache import SQLiteCache
from webtoolbox.core import _key
from webtoolbox.security import normalized_url

from app import recipient_discovery as crawler, recipient_investigations as queue, recipient_agent
from app.models import Application, RecipientDiscovery, RecipientInvestigation, RecipientCandidate, utc_now
from app.recipient_reports import SearchOnlyCache
from app.mcp_server import create_mcp_server


URL = 'https://northstar-demo.com/jobs/engineer'
HTML = '''<title>Northstar Demo careers</title><h1>Engineer</h1>
<script type="application/ld+json">{"@type":"JobPosting","title":"Engineer","hiringOrganization":{"@type":"Organization","name":"Northstar Demo","url":"https://northstar-demo.com"}}</script>
<p>Northstar Demo is hiring. To apply send your CV to <a href="mailto:jobs@northstar-demo.com">jobs@northstar-demo.com</a>.</p>'''


def seed(client, result=None, **changes):
    app = client.post('/api/applications', json={'company': 'Northstar Demo', 'job_title': 'Engineer',
        'date_applied': '2026-11-18', 'job_url': URL, 'email_reference': '[Gmail: abc123]', **changes}).json()
    claim = crawler.claim(client.app.state.engine)
    assert claim and claim['application_id'] == app['id']
    crawler.complete(client.app.state.engine, claim, result or {'outcome': 'COMPLETED',
        'candidates': [{'email': 'info@northstar-demo.com', 'company_match': 'unknown'}],
        'diagnostics': {'pages': [{'url': URL, 'outcome': 'blocked'}]}})
    state = client.get(f"/api/applications/{app['id']}/recipients").json()
    return app, state


@pytest.fixture
def workspace(client, monkeypatch, tmp_path):
    client.portal.call(client.app.state.recipient_jobs.close)

    class Web:
        def __init__(self):
            self.cache = SearchOnlyCache(SQLiteCache(tmp_path/'fixture-search.sqlite3'))

        async def crawl(self, url, **kwargs):
            self.cache.set(_key('page', normalized_url(url), 'auto'), {'html': HTML, 'final_url': url}, 60)
            return {'url': url, 'outcome': 'results', 'title': 'Northstar Demo careers', 'text': 'Northstar Demo Engineer application instructions',
                'candidates': merge_and_rank(extract_contacts(HTML, url))}

        async def search(self, query, **kwargs):
            assert 'abc123' not in query and '@' not in query
            return {'outcome': 'results', 'results': [{'url': URL, 'title': 'Northstar Demo Engineer'}]}

    class Research:
        def __init__(self, *args, **kwargs): self.web = Web()
        async def close(self): pass

    monkeypatch.setattr(recipient_agent, 'PublicRecipientResearch', Research)
    return client


def token(client):
    value = client.post('/api/settings/agent/token').json()['token']
    client.put('/api/settings/agent/permissions', json={'read': True, 'edit': True, 'draft': False})
    return value


def call(client, credential, operation, **args):
    return client.post('/api/agent/tools/'+operation, json=args, headers={'Authorization': 'Bearer '+credential})


def test_lead_only_success_and_failures_escalate_once_and_preserve_evidence(workspace):
    client = workspace
    app, state = seed(client)
    task = state['investigation']
    assert task['state'] == 'WAITING_AGENT' and task['attempts'] == 0
    with Session(client.app.state.engine) as session:
        packet = queue.packet(session, task['id'])
        assert packet['crawler_evidence']['diagnostics']['pages'][0]['outcome'] == 'blocked'
        assert packet['application']['email_reference'] == '[Gmail: abc123]'
        original = session.get(RecipientInvestigation, task['id'])
        queue.enqueue(session, session.get(Application, app['id']), {'outcome': 'FAILED'})
        session.commit()
        assert session.scalar(select(func.count()).select_from(RecipientInvestigation)) == 1
        assert original.evidence['crawler_outcome'] == 'COMPLETED'
    assert state['followups'][0]['recipient_email'] is None
    status = client.get('/api/recipients/queue').json()['investigations']
    assert status['executor']['state'] == 'waiting_for_agent'
    assert not status['mailbox']['available']


def test_startup_handoff_recovers_historical_lead_only_results_once(workspace):
    client = workspace
    app, state = seed(client)
    with Session(client.app.state.engine) as session:
        session.delete(session.get(RecipientInvestigation, state['investigation']['id']))
        session.commit()
        queue.backfill(session)
        session.commit()
        task = session.scalar(select(RecipientInvestigation).where(RecipientInvestigation.application_id == app['id']))
        assert task and task.state == 'WAITING_AGENT'
        assert task.evidence['diagnostics']['pages'][0]['outcome'] == 'blocked'
        queue.backfill(session)
        session.commit()
        assert session.scalar(select(func.count()).select_from(RecipientInvestigation)) == 1


def test_agent_only_backfill_skips_stale_worker_context_without_starting_a_sweep(workspace):
    client = workspace
    app, state = seed(client)
    with Session(client.app.state.engine) as session:
        session.delete(session.get(RecipientInvestigation, state['investigation']['id']))
        job = session.scalar(select(RecipientDiscovery).where(RecipientDiscovery.application_id == app['id']))
        job.context = {**job.context, 'mail_evidence_version': 'older-message-context'}
        session.commit()
        queue.backfill(session)
        queue.reconcile(session)
        session.commit()
        assert session.scalar(select(func.count()).select_from(RecipientInvestigation)) == 0
        assert job.state == 'COMPLETED'  # No refresh or general crawler scheduling.


@pytest.mark.parametrize('worker_state', ['QUEUED', 'RUNNING', 'PAUSED'])
def test_agent_never_claims_pending_active_or_paused_worker_work(workspace, worker_state):
    client = workspace
    app, state = seed(client)
    with Session(client.app.state.engine) as session:
        job = session.scalar(select(RecipientDiscovery).where(RecipientDiscovery.application_id == app['id']))
        job.state = worker_state
        session.commit()
        assert queue.claim(session, 'test-agent', state['investigation']['id']) is None
        assert session.get(RecipientInvestigation, state['investigation']['id']).state == 'CANCELLED'


def test_resolved_worker_is_excluded_and_worker_resolution_rejects_late_agent_output(workspace):
    client = workspace
    contact = {'email': 'jobs@northstar-demo.com', 'company_match': 'confirmed',
        'contact_priority': {'outreach_eligible': True}, 'requires_review': False}
    resolved, state = seed(client, {'outcome': 'COMPLETED', 'candidates': [contact]})
    assert state['investigation'] is None
    app, state = seed(client)
    with Session(client.app.state.engine) as session:
        claim = queue.claim(session, 'test-agent', state['investigation']['id'])
        session.add(RecipientCandidate(application_id=app['id'], context=crawler.context(session.get(Application, app['id'])), value=contact))
        session.commit()
        with pytest.raises(ValueError, match='context changed'):
            queue.resolve(session, queue.Resolution(task_id=claim['id'], lease_id=claim['lease_id'],
                outcome='unresolved', summary='This late agent result must be ignored.'), 'test-agent')
        assert session.get(RecipientInvestigation, claim['id']).state == 'CANCELLED'
        assert session.scalar(select(func.count()).select_from(RecipientCandidate).where(
            RecipientCandidate.application_id == app['id'], RecipientCandidate.value['email'].as_string() == contact['email'])) == 1


def test_scoped_consumer_cannot_claim_or_mutate_outside_its_allowlist(workspace):
    client = workspace
    first, one = seed(client)
    second, two = seed(client)
    engine = client.app.state.engine
    with Session(engine) as session:
        claim = queue.claim(session, 'scoped-agent', application_ids=[second['id']])
        assert claim['application_id'] == second['id']
        assert queue.claim(session, 'scoped-agent', application_ids=[]) is None
        untouched = session.get(RecipientInvestigation, one['investigation']['id'])
        assert untouched.state == 'WAITING_AGENT' and untouched.attempts == 0
    with Session(engine) as session:
        crawler.enqueue(session, first['id'])
    with Session(engine) as session:
        crawler.enqueue(session, second['id'])
    claim = crawler.claim(engine, application_ids=[second['id']])
    assert claim['application_id'] == second['id']
    with Session(engine) as session:
        other = session.scalar(select(RecipientDiscovery).where(RecipientDiscovery.application_id == first['id']))
        assert other.state == 'QUEUED'


def test_bounded_runner_validates_all_targets_before_requeueing_any(workspace):
    from app.recipient_consumer import prepare
    client = workspace
    first, _ = seed(client)
    second, _ = seed(client, {'outcome': 'COMPLETED', 'candidates': [{'email': 'jobs@northstar-demo.com',
        'company_match': 'confirmed', 'contact_priority': {'outreach_eligible': True}}]})
    with Session(client.app.state.engine) as session:
        with pytest.raises(ValueError, match='already resolved'):
            prepare(session, [first['id'], second['id']])
        session.rollback()
        assert session.scalar(select(RecipientDiscovery).where(RecipientDiscovery.application_id == first['id'])).state == 'COMPLETED'


def test_rest_mcp_agent_consumes_evidence_and_returns_verified_finding_without_selection(workspace):
    client = workspace
    app, state = seed(client)
    credential = token(client)
    server = create_mcp_server(client.app.state.settings, credential)
    names = {tool.name for tool in asyncio.run(server.list_tools())}
    assert {'claim_recipient_investigation', 'inspect_recipient_source', 'resolve_recipient_investigation'} <= names
    claimed = call(client, credential, 'claim_recipient_investigation').json()
    lease = {'task_id': claimed['id'], 'lease_id': claimed['lease_id']}
    packet = call(client, credential, 'get_recipient_investigation', task_id=claimed['id']).json()
    assert packet['context']['application_revision'] == app['revision']
    observed = call(client, credential, 'inspect_recipient_source', **lease, url=URL)
    assert observed.status_code == 200, observed.text
    observed = observed.json()
    assert observed['employer_supported'] and observed['report']['candidates'][0]['recruitment_instructions_confirmed']
    payload = {**lease, 'outcome': 'verified', 'summary': 'The employer publishes this mailbox for CV applications.',
        'finding': {'email': 'jobs@northstar-demo.com', 'employer_evidence_ids': [observed['id']],
            'recruiting_evidence_id': observed['id'], 'explanation': 'The saved Engineer vacancy names Northstar Demo and explicitly invites CVs to this address.'}}
    response = call(client, credential, 'resolve_recipient_investigation', **payload)
    assert response.status_code == 200, response.text
    assert response.json()['state'] == 'VERIFIED'
    assert call(client, credential, 'resolve_recipient_investigation', **payload).status_code == 200
    refreshed = client.get(f"/api/applications/{app['id']}/recipients").json()
    assert any(c['email'] == 'jobs@northstar-demo.com' and not c['requires_review'] for c in refreshed['candidates'])
    assert refreshed['followups'][0]['recipient_email'] is None
    with Session(client.app.state.engine) as session:
        assert session.scalar(select(func.count()).select_from(RecipientCandidate).where(RecipientCandidate.value['investigation_id'].as_string() == claimed['id'])) == 1
    assert call(client, credential, 'resolve_recipient_investigation', **{**payload, 'summary': 'A conflicting changed result.'}).status_code == 409


def test_claim_limit_backoff_expiry_and_changed_application_reject_late_results(workspace):
    client = workspace
    apps = [seed(client, company=f'Northstar Demo {i}')[0] for i in range(3)]
    engine = client.app.state.engine
    def take(i):
        with Session(engine) as session: return queue.claim(session, f'agent-{i}')
    with ThreadPoolExecutor(max_workers=4) as pool: claims=list(pool.map(take, range(4)))
    assert len([c for c in claims if c]) == queue.LIMIT
    claim = next(c for c in claims if c)
    owner = 'agent-'+str(claims.index(claim))
    with Session(engine) as session:
        row = session.get(RecipientInvestigation, claim['id'])
        row.lease_until = utc_now()-timedelta(seconds=1)
        queue.reconcile(session)
        session.commit()
        assert row.state == 'RETRY' and row.available_at > utc_now()
        row.attempts = 3
        queue.retry(row, 'Provider still unavailable')
        session.commit()
        assert row.state == 'BLOCKED_PROVIDER'
    other = next(c for c in claims if c and c['id'] != claim['id'])
    client.patch(f"/api/applications/{other['application_id']}", json={'job_title': 'Different Engineer'})
    with Session(engine) as session:
        with pytest.raises(ValueError, match='context changed'):
            queue.owned(session, other['id'], other['lease_id'], 'agent-'+str(claims.index(other)))
        assert session.get(RecipientInvestigation, other['id']).state == 'CANCELLED'


def test_existing_pause_and_priority_controls_apply_to_agent_work_without_recrawling(workspace):
    client = workspace
    first, _ = seed(client)
    second, _ = seed(client, company='Northstar Demo Second')
    credential = token(client)
    url = f"/api/applications/{second['id']}/recipients"
    assert client.post(url+'/prioritize').status_code == 200
    claim = call(client, credential, 'claim_recipient_investigation').json()
    assert claim['application_id'] == second['id']
    assert client.get(url).json()['job']['state'] == 'COMPLETED'
    assert client.post(url+'/pause').status_code == 200
    state = client.get(url).json()
    assert state['investigation']['state'] == 'PAUSED'
    assert call(client, credential, 'renew_recipient_investigation',
        task_id=claim['id'], lease_id=claim['lease_id']).status_code == 409
    assert client.post(url+'/prioritize').status_code == 200
    resumed = call(client, credential, 'claim_recipient_investigation').json()
    assert resumed['id'] == claim['id'] and resumed['lease_id'] != claim['lease_id']
    assert client.get(url).json()['job']['state'] == 'COMPLETED'
    assert client.post('/api/recipients/pause').status_code == 200
    assert call(client, credential, 'claim_recipient_investigation').json() == {'available': False}
    assert call(client, credential, 'renew_recipient_investigation',
        task_id=resumed['id'], lease_id=resumed['lease_id']).status_code == 409
    assert client.post('/api/recipients/resume').status_code == 200
    assert call(client, credential, 'claim_recipient_investigation').json()['application_id'] == second['id']


def test_uninspected_or_guessed_contact_and_provider_failure_cannot_be_verified_or_no_email(workspace):
    client = workspace
    _, state = seed(client)
    credential = token(client)
    claim = call(client, credential, 'claim_recipient_investigation').json()
    lease = {'task_id': claim['id'], 'lease_id': claim['lease_id']}
    bad = call(client, credential, 'resolve_recipient_investigation', **lease, outcome='verified',
        summary='A guessed address must not be accepted.', finding={'email': 'guessed@northstar-demo.com',
        'employer_evidence_ids': ['not-inspected'], 'recruiting_evidence_id': 'not-inspected',
        'explanation': 'This fabricated source has never been inspected.'})
    assert bad.status_code == 422
    assert call(client, credential, 'resolve_recipient_investigation', **lease, outcome='no_email',
        summary='No sources have been inspected yet.').status_code == 422
    assert call(client, credential, 'resolve_recipient_investigation', **lease, outcome='retryable_failure',
        summary='The provider returned a temporary access failure.').json()['state'] == 'RETRY'


def test_agent_can_return_inspected_portal_and_cannot_fabricate_employer_identity(workspace):
    client = workspace
    _, state = seed(client)
    credential = token(client)
    claimed = call(client, credential, 'claim_recipient_investigation').json()
    lease = {'task_id': claimed['id'], 'lease_id': claimed['lease_id']}
    observed = call(client, credential, 'inspect_recipient_source', **lease, url=URL).json()
    with Session(client.app.state.engine) as session:
        row = session.get(RecipientInvestigation, claimed['id'])
        evidence = {**observed, 'employer_supported': False,
            'application_links': [{'url': 'https://careers.northstar-demo.com/apply', 'label': 'Apply now'}]}
        row.observations = [evidence]
        session.commit()
    args = {**lease, 'outcome': 'portal_only', 'summary': 'The inspected employer page publishes an application portal.',
        'portal_evidence_id': observed['id']}
    assert call(client, credential, 'resolve_recipient_investigation', **args,
        employer_quote='Invented employer evidence for Northstar Demo').status_code == 422
    result = call(client, credential, 'resolve_recipient_investigation', **args,
        employer_quote='Northstar Demo careers')
    assert result.status_code == 200, result.text
    assert result.json()['state'] == 'PORTAL_ONLY'
    assert result.json()['result']['portal_url'] == 'https://careers.northstar-demo.com/apply'


def test_identity_quotation_requires_current_own_employer_evidence_and_full_listing_name():
    from types import SimpleNamespace
    app = SimpleNamespace(company='VINCI', job_url='https://www.linkedin.com/jobs/view/engineer-at-vinci-energies-123456789/')
    evidence = {'a': {'at': utc_now().isoformat(), 'url': 'https://vinci4d.com/careers',
        'report': {'outcome': 'results', 'title': 'VINCI4D careers and recruitment'}}}
    assert not queue.identity_supported(evidence, app, ['a'], 'VINCI4D careers and recruitment')
    evidence['a']['url'] = 'https://www.vinci-energies.com/careers'
    evidence['a']['report']['title'] = 'VINCI Energies careers and recruitment'
    assert queue.identity_supported(evidence, app, ['a'], 'VINCI Energies careers and recruitment')
    evidence['a']['report']['stale'] = True
    assert not queue.identity_supported(evidence, app, ['a'], 'VINCI Energies careers and recruitment')


def test_manual_choice_cancels_live_task_without_overwrite_and_auth_can_resume(workspace):
    client = workspace
    app, state = seed(client)
    credential = token(client)
    claim = call(client, credential, 'claim_recipient_investigation').json()
    lease = {'task_id': claim['id'], 'lease_id': claim['lease_id']}
    response = call(client, credential, 'resolve_recipient_investigation', **lease,
        outcome='authorization_required', summary='The native mailbox authorization must be renewed.')
    assert response.json()['state'] == 'AUTH_REQUIRED'
    with Session(client.app.state.engine) as session:
        queue.reconcile(session, mailbox_ready=True)
        session.commit()
    claim = call(client, credential, 'claim_recipient_investigation').json()
    item = state['followups'][0]
    saved = client.patch(f"/api/applications/{app['id']}/followups/{item['id']}",
        json={'recipient_email': 'manual@northstar-demo.com', 'expected_revision': item['revision']})
    assert saved.status_code == 200
    response = call(client, credential, 'resolve_recipient_investigation', task_id=claim['id'], lease_id=claim['lease_id'],
        outcome='authorization_required', summary='A late response must not replace the manual recipient.')
    assert response.status_code == 409
    assert client.get(f"/api/applications/{app['id']}/recipients").json()['followups'][0]['recipient_email'] == 'manual@northstar-demo.com'


def test_explicit_fetch_recovers_terminal_block_without_changing_application(workspace):
    client = workspace
    app, state = seed(client)
    with Session(client.app.state.engine) as session:
        row = session.get(RecipientInvestigation, state['investigation']['id'])
        row.attempts = queue.MAX_ATTEMPTS
        queue.retry(row, 'Repeated provider failure exhausted automatic retries.')
        session.commit()
        assert row.state == 'BLOCKED_PROVIDER'
    assert client.post(f"/api/applications/{app['id']}/recipients/fetch").status_code == 200
    claim = crawler.claim(client.app.state.engine)
    assert claim and claim['application_id'] == app['id']
    crawler.complete(client.app.state.engine, claim, {'outcome': 'NO_RESULTS', 'candidates': []})
    with Session(client.app.state.engine) as session:
        row = session.get(RecipientInvestigation, state['investigation']['id'])
        assert row.state == 'WAITING_AGENT' and row.attempts == 0
        assert row.history[-1]['summary'] == 'Repeated provider failure exhausted automatic retries.'


def test_scoped_mail_is_transient_and_old_bodies_are_never_requested(workspace):
    from datetime import datetime, timezone
    client = workspace
    app, state = seed(client)
    credential = token(client)
    claim = call(client, credential, 'claim_recipient_investigation').json()
    lease = {'task_id': claim['id'], 'lease_id': claim['lease_id']}

    class Mail:
        def can_read_messages(self): return True
        def application_message_metadata(self, message_id):
            return {'id': message_id, 'internal_date': str(int(datetime.now(timezone.utc).timestamp()*1000))}
        def application_message(self, message_id):
            return {**self.application_message_metadata(message_id), 'headers': [{'name': 'Subject', 'value': 'Application'}],
                'content': '<p>Private application text must never be persisted or searched publicly.</p>'}
    client.app.state.mail_provider = Mail()
    response = call(client, credential, 'read_recipient_application_mail', **lease)
    assert response.status_code == 200, response.text
    assert 'Private application text' in response.json()['scoped_messages'][0]['current_text']
    with Session(client.app.state.engine) as session:
        assert 'Private application text' not in str(session.get(RecipientInvestigation, claim['id']).observations)


def test_configured_consumer_runs_automatically_and_releases_task_after_completion(tmp_path):
    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.config import Settings
    import time

    class Crawler:
        async def discover(self, context):
            return {'outcome': 'COMPLETED', 'candidates': [{'email': 'info@northstar-demo.com', 'company_match': 'unknown'}]}

    class Executor:
        async def investigate(self, packet, tools, claim):
            assert packet['crawler_evidence']['crawler_outcome'] == 'COMPLETED'
            return {'outcome': 'retryable_failure', 'summary': 'Synthetic provider failure retains a bounded retry.'}

    with TestClient(create_app(Settings(app_data_dir=tmp_path, _env_file=None),
            recipient_researcher=Crawler(), recipient_investigator=Executor())) as client:
        app = client.post('/api/applications', json={'company': 'Northstar Demo', 'job_title': 'Engineer',
            'date_applied': '2026-11-18', 'email_reference': '[Gmail: abc123]'}).json()
        until = time.monotonic()+5
        while time.monotonic() < until:
            state = client.get(f"/api/applications/{app['id']}/recipients").json()
            if (state.get('investigation') or {}).get('state') == 'RETRY':
                break
            time.sleep(.02)
        assert state['investigation']['state'] == 'RETRY' and state['investigation']['attempts'] == 1
        assert not state['followups'][0]['recipient_email']
