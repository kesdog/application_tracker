import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
import time

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.main import create_app
from app import recipient_discovery as discovery
from app.models import FollowUp, RecipientCandidate, RecipientDiscovery, utc_now


def application(client,**changes):
    response=client.post('/api/applications',json={'company':'Example','job_title':'Engineer','date_applied':'2026-10-01','email_reference':'message-123',**changes})
    assert response.status_code == 201,response.text
    return response.json()


def followup(client,app):
    return client.get(f"/api/applications/{app['id']}/work").json()['followups'][0]


def pause(client):
    client.portal.call(client.app.state.recipient_jobs.close)


def test_missing_filter_inheritance_manual_choice_and_draft_guard(client):
    app=application(client)
    item=followup(client,app)
    url=f"/api/applications/{app['id']}/followups/{item['id']}"
    assert client.get('/api/followups?recipient=missing').json()['total'] == 1
    assert client.get('/api/recipients/queue').json()['missing_followups'] == 1
    client.patch(url,json={'body':'Hello','status':'READY'})
    changed=client.patch(url,json={'recipient_email':'recruiter@example.com','recipient_name':'Recruiter','expected_revision':2})
    assert changed.status_code == 200,changed.text
    assert changed.json()['status'] == 'PREPARED' and changed.json()['approved_revision'] is None
    assert client.get('/api/followups?recipient=missing').json()['total'] == 0
    assert client.get('/api/followups?recipient=assigned').json()['total'] == 1
    inherited=client.post(f"/api/applications/{app['id']}/followups",json={}).json()
    assert inherited['recipient_email'] == 'recruiter@example.com'
    assert client.patch(url,json={'recipient_email':'not-an-email'}).status_code == 422
    assert client.get('/api/followups?recipient=bad').status_code == 422
    assert client.get(url+'/ai-request').json()['recipient']['email'] == 'recruiter@example.com'


def test_bulk_queue_deduplicates_by_job_and_excludes_phone_closed_sent_and_archived(client):
    pause(client)
    app=application(client)
    client.post(f"/api/applications/{app['id']}/followups",json={})
    application(client,contact_email='known@example.com')
    phone=application(client,phone_number='+33612345678',contact_type='PHONE')
    closed=application(client)
    client.patch(f"/api/applications/{closed['id']}",json={'status':'CLOSED','outcome':'UNSUCCESSFUL'})
    archived=application(client)
    record=followup(client,archived)
    client.patch(f"/api/applications/{archived['id']}/followups/{record['id']}",json={'archived':True})
    result=client.post('/api/recipients/queue-missing').json()
    assert result == {'queued':0,'applications':1,'concurrency_limit':5}  # Already queued when its message was prepared.
    assert client.post('/api/recipients/queue-missing').json()['queued'] == 0
    assert client.post(f"/api/applications/{closed['id']}/recipients/fetch").status_code == 422
    assert client.get('/api/recipients/queue').json()['missing_followups'] == 2


def test_claims_are_globally_limited_and_expired_work_recovers(client):
    pause(client)
    for _ in range(9): application(client)
    client.post('/api/recipients/queue-missing')
    engine=client.app.state.engine
    with ThreadPoolExecutor(max_workers=10) as pool:
        claimed=list(pool.map(lambda _:discovery.claim(engine),range(10)))
    assert sum(c is not None for c in claimed) == 5
    assert client.get('/api/recipients/queue').json()['running'] == 5
    assert client.get('/api/recipients/queue').json()['queued'] == 4
    old=next(c for c in claimed if c)
    with Session(engine) as session:
        session.get(RecipientDiscovery,old['id']).lease_until=utc_now()-timedelta(seconds=1)
        session.commit()
    recovered=discovery.claim(engine)
    assert recovered
    assert not discovery.complete(engine,old,{'candidates':[],'outcome':'COMPLETED'})
    assert client.get('/api/recipients/queue').json()['running'] == 5


def test_creation_queues_after_message_preparation_and_known_recipients_skip_discovery(client):
    pause(client)
    app = application(client)
    state = client.get(f"/api/applications/{app['id']}/recipients").json()
    item = followup(client, app)
    assert item['subject'] and item['body'] and item['prepared_at']
    assert state['job']['state'] == 'QUEUED'
    known = application(client, contact_email='known@example.com', job_url='https://example.com/jobs/known')
    assert client.get(f"/api/applications/{known['id']}/recipients").json()['job'] is None

    missing_posting = application(client, contact_email='known@example.com', max_followup_suggestions=0)
    assert client.get(f"/api/applications/{missing_posting['id']}/recipients").json()['job']['state'] == 'QUEUED'


def test_creation_queues_even_when_followups_are_disabled(client):
    pause(client)
    app = application(client, max_followup_suggestions=0)
    assert client.get(f"/api/applications/{app['id']}/work").json()['followups'] == []
    assert client.get(f"/api/applications/{app['id']}/recipients").json()['job']['state'] == 'QUEUED'


def test_pause_persists_and_prioritization_revokes_old_leases_without_accepting_late_results(client):
    pause(client)
    oldest = application(client, date_applied='2026-01-02')
    newest = application(client, date_applied='2026-10-27')
    engine = client.app.state.engine
    running = discovery.claim(engine)
    assert running['application_id'] == newest['id']
    assert client.post('/api/recipients/pause').json()['paused']
    assert discovery.claim(engine) is None
    assert not discovery.complete(engine, running, {'outcome':'COMPLETED','candidates':[{'email':'late@example.com'}]})
    client.post(f"/api/applications/{oldest['id']}/recipients/prioritize")
    assert client.get('/api/recipients/queue').json()['paused']
    client.post('/api/recipients/resume')
    prioritized = discovery.claim(engine)
    assert prioritized['application_id'] == oldest['id']
    client.post(f"/api/applications/{oldest['id']}/recipients/pause")
    assert not discovery.complete(engine, prioritized, {'outcome':'COMPLETED','candidates':[]})
    assert client.get(f"/api/applications/{oldest['id']}/recipients").json()['job']['state'] == 'PAUSED'
    assert discovery.claim(engine)['application_id'] == newest['id']


def test_run_next_interrupts_one_running_search_and_claims_the_selected_application(client):
    pause(client)
    apps = [application(client, company=f'Company {n}') for n in range(6)]
    engine = client.app.state.engine
    running = [discovery.claim(engine) for _ in range(5)]
    waiting = next(app for app in apps if app['id'] not in {job['application_id'] for job in running})
    client.post(f"/api/applications/{waiting['id']}/recipients/prioritize")
    assert sum(discovery.owns_lease(engine, job) for job in running) == 4
    assert discovery.claim(engine)['application_id'] == waiting['id']


def test_followup_pages_show_newest_application_first_with_stable_pagination(client):
    old = application(client, date_applied='2026-01-02')
    new = application(client, date_applied='2026-10-27')
    latest = client.get('/api/followups?page_size=1').json()
    assert latest['items'][0]['application']['id'] == new['id']
    assert client.get('/api/followups?page_size=1&page=2').json()['items'][0]['application']['id'] == old['id']


def test_stale_job_results_are_discarded_and_selection_is_scoped_revision_checked(client):
    pause(client)
    app=application(client)
    item=followup(client,app)
    url=f"/api/applications/{app['id']}/followups/{item['id']}"
    client.post(f"/api/applications/{app['id']}/recipients/fetch")
    claimed=discovery.claim(client.app.state.engine)
    client.patch(f"/api/applications/{app['id']}",json={'company':'Changed'})
    assert discovery.complete(client.app.state.engine,claimed,{'candidates':[{'email':'old@example.com'}],'outcome':'COMPLETED'})
    assert client.get(f"/api/applications/{app['id']}/recipients").json()['candidates'] == []
    client.post(f"/api/applications/{app['id']}/recipients/fetch")
    claimed=discovery.claim(client.app.state.engine)
    discovery.complete(client.app.state.engine,claimed,{'candidates':[{'email':'hr@example.com','name':'HR','source_url':'https://example.com/careers','company_match':'confirmed','contact_priority':{'outreach_eligible':True}}],'outcome':'COMPLETED'})
    candidate=client.get(f"/api/applications/{app['id']}/recipients").json()['candidates'][0]
    other=application(client)
    other_item=followup(client,other)
    assert client.post(f"/api/applications/{other['id']}/followups/{other_item['id']}/recipient",json={'candidate_id':candidate['id'],'expected_revision':1}).status_code == 404
    assert client.post(url+'/recipient',json={'candidate_id':candidate['id'],'expected_revision':99}).status_code == 409
    selected=client.post(url+'/recipient',json={'candidate_id':candidate['id'],'expected_revision':1})
    assert selected.status_code == 200,selected.text
    assert selected.json()['recipient_email'] == 'hr@example.com'
    assert selected.json()['recipient_source_url'] == 'https://example.com/careers'
    manual=client.patch(url,json={'recipient_email':'manual@example.com','expected_revision':2}).json()
    assert manual['recipient_source_url'] is None


class GateResearch:
    def __init__(self):
        self.gate=asyncio.Event()
        self.five_started=Event()
        self.active=0
        self.peak=0

    async def discover(self,context):
        self.active+=1
        self.peak=max(self.peak,self.active)
        if self.active == 5:self.five_started.set()
        try:
            await self.gate.wait()
            return {'candidates':[],'warnings':[],'outcome':'NO_RESULTS'}
        finally:
            self.active-=1


def test_application_mail_search_through_worker_and_selection_routes(tmp_path):
    from datetime import datetime, timezone
    from app.recipient_mail import ApplicationMailResearch
    from app.recipient_research import PublicRecipientResearch

    class Mail:
        def can_read_messages(self):
            return True

        def application_message_metadata(self, message_id):
            return {'id': message_id, 'internal_date': str(int(datetime.now(timezone.utc).timestamp()*1000))}

        def application_message(self, message_id):
            return {**self.application_message_metadata(message_id), 'headers': [
                {'name': 'From', 'value': 'Hiring <jobs@example.com>'},
                {'name': 'Reply-To', 'value': 'Hiring <jobs@example.com>'},
                {'name': 'Subject', 'value': 'Example Engineer application received'}],
                'content': '<p>Thank you for your Engineer application at Example.</p>'}

    class NoPublicRequests:
        async def close(self, **kwargs):
            pass

        def __getattr__(self, name):
            raise AssertionError('A verified linked reply should avoid public research')

    research = PublicRecipientResearch.__new__(PublicRecipientResearch)
    research.web = NoPublicRequests()
    research.mail_research = ApplicationMailResearch(Mail())
    with TestClient(create_app(Settings(app_data_dir=tmp_path, _env_file=None), recipient_researcher=research)) as client:
        app = application(client, email_reference='[Gmail: abc123]')
        until = time.monotonic()+4
        while time.monotonic() < until:
            state = client.get(f"/api/applications/{app['id']}/recipients").json()
            if state['job']['state'] == 'COMPLETED':
                break
            time.sleep(.02)
        candidate = state['candidates'][0]
        item = followup(client, app)
        assert not item['recipient_email']  # Research only prepares a suggestion.
        assert candidate['source_url'].endswith('#all/abc123') and candidate['company_match'] == 'confirmed'
        selected = client.post(f"/api/applications/{app['id']}/followups/{item['id']}/recipient", json={
            'candidate_id': candidate['id'], 'expected_revision': item['revision']})
        assert selected.status_code == 200, selected.text
        assert selected.json()['recipient_email'] == 'jobs@example.com'
        assert selected.json()['status'] == 'PREPARED' and not selected.json()['sent_at']


def test_live_pause_interrupts_research_without_killing_workers_and_resume_retries(tmp_path):
    researcher = GateResearch()
    with TestClient(create_app(Settings(app_data_dir=tmp_path, _env_file=None), recipient_researcher=researcher)) as client:
        app = application(client)
        deadline = time.monotonic() + 4
        while researcher.active != 1 and time.monotonic() < deadline:
            time.sleep(.02)
        assert researcher.active == 1
        assert client.post('/api/recipients/pause').json()['paused']
        deadline = time.monotonic() + 4
        while researcher.active and time.monotonic() < deadline:
            time.sleep(.02)
        assert researcher.active == 0
        assert client.get('/api/recipients/queue').json()['running'] == 0
        client.post('/api/recipients/resume')
        deadline = time.monotonic() + 4
        while researcher.active != 1 and time.monotonic() < deadline:
            time.sleep(.02)
        assert researcher.active == 1
        client.portal.call(researcher.gate.set)
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            state = client.get(f"/api/applications/{app['id']}/recipients").json()
            if state['job']['state'] == 'NO_RESULTS':
                break
            time.sleep(.02)
        assert state['job']['state'] == 'NO_RESULTS' and state['job']['attempts'] == 2


def test_background_workers_process_five_at_a_time_and_drain_queue(tmp_path):
    researcher=GateResearch()
    with TestClient(create_app(Settings(app_data_dir=tmp_path,_env_file=None),recipient_researcher=researcher)) as client:
        for _ in range(8):application(client)
        assert client.post('/api/recipients/queue-missing').json()['queued'] == 0
        assert researcher.five_started.wait(4)
        queue=client.get('/api/recipients/queue').json()
        assert queue['running'] == 5 and queue['queued'] == 3
        assert researcher.peak == 5
        client.portal.call(researcher.gate.set)
        until=time.monotonic()+5
        while time.monotonic() < until:
            queue=client.get('/api/recipients/queue').json()
            if queue['running'] == queue['queued'] == 0:break
            time.sleep(.02)
        assert queue['running'] == queue['queued'] == 0
        assert researcher.peak == 5


def test_shutdown_requeues_inflight_work_and_restart_finishes_it(tmp_path):
    gate=GateResearch()
    settings=Settings(app_data_dir=tmp_path,_env_file=None)
    with TestClient(create_app(settings,recipient_researcher=gate)) as client:
        app=application(client)
        client.post(f"/api/applications/{app['id']}/recipients/fetch")
        until=time.monotonic()+4
        while gate.active == 0 and time.monotonic() < until:time.sleep(.02)
        assert gate.active == 1
    class InstantResearch:
        async def discover(self,context):return {'candidates':[],'warnings':[],'outcome':'NO_RESULTS'}
    with TestClient(create_app(settings,recipient_researcher=InstantResearch())) as client:
        until=time.monotonic()+4
        while time.monotonic() < until:
            state=client.get(f"/api/applications/{app['id']}/recipients").json()
            if state['job']['state'] == 'NO_RESULTS':break
            time.sleep(.02)
        assert state['job']['state'] == 'NO_RESULTS'
        assert state['job']['attempts'] == 2


def test_queued_closed_job_never_runs_and_missing_recipient_blocks_mailbox_work(client):
    from tests.support import activate_agent as activate
    pause(client)
    app=application(client)
    item=followup(client,app)
    url=f"/api/applications/{app['id']}/followups/{item['id']}"
    activate(client)
    client.patch(url,json={'body':'Hello'})
    assert client.post(url+'/draft-task',json={'expected_revision':2}).status_code == 422
    client.post(f"/api/applications/{app['id']}/recipients/fetch")
    client.patch(f"/api/applications/{app['id']}",json={'status':'CLOSED','outcome':'UNSUCCESSFUL'})
    assert discovery.claim(client.app.state.engine) is None
    assert client.get(f"/api/applications/{app['id']}/recipients").json()['job']['state'] == 'CANCELLED'


def test_vacancy_url_changes_invalidate_research_and_failed_diagnostics_are_visible(client):
    pause(client)
    app=application(client,job_url='https://example.com/jobs/1')
    client.post(f"/api/applications/{app['id']}/recipients/fetch")
    claimed=discovery.claim(client.app.state.engine)
    assert claimed['context']['job_url'] == 'https://example.com/jobs/1'
    client.patch(f"/api/applications/{app['id']}",json={'job_url':'https://example.com/jobs/2'})
    discovery.complete(client.app.state.engine,claimed,{'candidates':[],'outcome':'NO_RESULTS'})
    assert client.get(f"/api/applications/{app['id']}/recipients").json()['job']['state'] == 'CANCELLED'
    client.post(f"/api/applications/{app['id']}/recipients/fetch")
    claimed=discovery.claim(client.app.state.engine)
    discovery.complete(client.app.state.engine,claimed,{'candidates':[],'outcome':'FAILED',
        'error':'Research incomplete. Retry.', 'warnings':['Provider rate_limited']})
    job=client.get(f"/api/applications/{app['id']}/recipients").json()['job']
    assert job['state'] == 'FAILED' and job['error'] == 'Research incomplete. Retry.'
    assert job['warnings'] == ['Provider rate_limited']


def test_saved_candidates_are_presented_in_toolbox_priority_order(client):
    pause(client)
    app=application(client)
    client.post(f"/api/applications/{app['id']}/recipients/fetch")
    claimed=discovery.claim(client.app.state.engine)
    candidates=[{'email':'general@example.com','contact_priority':{'score':120}},
        {'email':'jobs@example.com','contact_priority':{'score':300}},
        {'name':'Named Recruiter','email':None,'contact_priority':{'score':400}}]
    discovery.complete(client.app.state.engine,claimed,{'candidates':candidates,'outcome':'COMPLETED'})
    saved=client.get(f"/api/applications/{app['id']}/recipients").json()['candidates']
    assert [c['contact_priority']['score'] for c in saved] == [400,300,120]


def test_mail_link_changes_invalidate_leases_and_legacy_queued_context_is_upgraded(client):
    pause(client)
    app = application(client)
    engine = client.app.state.engine
    with Session(engine) as session:
        job = session.scalar(select(RecipientDiscovery).where(RecipientDiscovery.application_id == app['id']))
        job.context = {k: v for k, v in job.context.items() if k != 'mail_evidence_version'}
        session.commit()
    claimed = discovery.claim(engine)
    assert claimed and 'mail_evidence_version' in claimed['context']
    client.patch(f"/api/applications/{app['id']}", json={'email_reference': '[Gmail: abc123]'})
    assert not discovery.owns_lease(engine, claimed)
    discovery.complete(engine, claimed, {'outcome': 'COMPLETED', 'candidates': [{'email': 'old@example.com'}]})
    state = client.get(f"/api/applications/{app['id']}/recipients").json()
    assert state['job']['state'] == 'CANCELLED' and state['candidates'] == []


def test_unverified_employer_or_mailbox_purpose_cannot_replace_manual_selection(client):
    pause(client)
    app = application(client)
    item = followup(client, app)
    url = f"/api/applications/{app['id']}/followups/{item['id']}"
    manual = client.patch(url, json={'recipient_email': 'manual@example.com', 'expected_revision': item['revision']}).json()
    claimed = discovery.claim(client.app.state.engine)
    diagnostics = {'mailbox': [{'outcome': 'mailbox_unavailable'}], 'stages': {'contact_purpose': {'verified': 0, 'unverified': 4}}}
    discovery.complete(client.app.state.engine, claimed, {'outcome': 'COMPLETED', 'diagnostics': diagnostics, 'candidates': [
        {'email': 'jobs@lookalike.test', 'company_match': 'unknown', 'source_url': 'https://lookalike.test'},
        {'email': 'contact@example.com', 'company_match': 'confirmed', 'contact_priority': {'outreach_eligible': False}, 'source_url': 'https://example.com'},
        {'email': 'missing-purpose@example.com', 'company_match': 'confirmed', 'source_url': 'https://example.com'},
        {'email': 'missing-employer@example.com', 'contact_priority': {'outreach_eligible': True}, 'source_url': 'https://example.com'},
    ]})
    state = client.get(f"/api/applications/{app['id']}/recipients").json()
    assert state['job']['page_counts']['research'] == diagnostics
    assert state['followups'][0]['recipient_email'] == 'manual@example.com'
    for candidate in state['candidates']:
        response = client.post(url+'/recipient', json={'candidate_id': candidate['id'], 'expected_revision': manual['revision']})
        assert response.status_code == 422
    assert followup(client, app)['recipient_email'] == 'manual@example.com'


def test_conflicting_region_or_stale_evidence_cannot_be_selected_and_location_edits_invalidate(client):
    pause(client)
    app=application(client,location='France')
    item=followup(client,app)
    client.post(f"/api/applications/{app['id']}/recipients/fetch")
    claimed=discovery.claim(client.app.state.engine)
    assert claimed['context']['location'] == 'France'
    discovery.complete(client.app.state.engine,claimed,{'outcome':'COMPLETED','candidates':[
        {'email':'old@employer.test','stale':True,'source_url':'https://example.com'},
        {'email':'other@employer.test','fit':{'region':{'state':'mismatch'}},'source_url':'https://example.com'}]})
    state=client.get(f"/api/applications/{app['id']}/recipients").json()
    for candidate in state['candidates']:
        response=client.post(f"/api/applications/{app['id']}/followups/{item['id']}/recipient",
            json={'candidate_id':candidate['id'],'expected_revision':item['revision']})
        assert response.status_code == 422
    client.patch(f"/api/applications/{app['id']}",json={'location':'USA'})
    assert not any(c['context_current'] for c in client.get(f"/api/applications/{app['id']}/recipients").json()['candidates'])
