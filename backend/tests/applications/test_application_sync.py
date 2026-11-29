from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from threading import Event
import time
from types import SimpleNamespace

import pytest
import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import mailbox_import
from app.google_connection import GoogleConnectionError, GoogleMailProvider
from app.mail_filters import sender_address
from app.models import Application, FollowUp, MailImportReceipt, MailSenderFilter, MailSyncBoundary, MailSyncScope, TimelineEvent


@pytest.fixture(autouse=True)
def same_origin(client):
    client.base_url = 'http://127.0.0.1:8000'
    client.headers['Origin'] = 'http://127.0.0.1:8000'


def mail(message_id, body, *, thread='aa', day=1, subject='Application Engineer at Example', sender=''):
    return {'id':message_id, 'thread_id':thread, 'headers':[{'name':'Subject','value':subject},
        {'name':'Date','value':f'{day:02d} Oct 2026 12:00:00 +0200'}, {'name':'From','value':sender}], 'content':body}


class FakeMail:
    def __init__(self, pages):
        self.pages = pages
        self.messages = {item['id']:item for page in pages for item in page}
        self.reads = []
        self.searches = []
        self.search_modes = []
        self.sender_reads = []
    @staticmethod
    def sender(item):
        return next((sender_address(header['value']) for header in item['headers'] if header['name'] == 'From'), '')
    def application_messages(self, token, *, after=None, before=None, include_senders=(), exclude_senders=(), publicity=False):
        self.searches.append((token, after, before))
        self.search_modes.append((include_senders, exclude_senders, publicity))
        page = int(token or 0)
        items = [item for item in self.pages[page] if 'internal_date' not in item or (
            (after is None or int(item['internal_date']) > after * 1000)
            and (before is None or int(item['internal_date']) < before * 1000))]
        items = [item for item in items if self.sender(item) not in exclude_senders and (
            self.sender(item) in include_senders if include_senders else item.get('keyword_match', True))]
        return {'messages':[{'id':item['id']} for item in items], **({'nextPageToken':str(page+1)} if page+1<len(self.pages) else {})}
    def application_sender(self, message_id):
        self.sender_reads.append(message_id)
        return self.sender(self.messages[message_id])
    def application_message(self, message_id):
        self.reads.append(message_id)
        value = self.messages[message_id]
        if isinstance(value, Exception): raise value
        return deepcopy(value)


class FakeDrive:
    def __init__(self, initialized=True):
        self.calls = 0
        self.initialized = initialized
    def status(self): return {'initialized':self.initialized, 'running':False, 'conflicts':0}
    def run(self, **_):
        self.calls += 1
        return self.status()


def setup(client, messages):
    service = client.app.state.application_sync
    service.google = SimpleNamespace(status=lambda: {'email':'person@example.com','capabilities':{'gmail_read':True}})
    service.mail, service.drive = FakeMail(messages), FakeDrive()
    return service


def finish(client):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        value = client.get('/api/applications/sync/status').json()
        if value['state'] != 'RUNNING': return value
        time.sleep(.01)
    raise AssertionError('Sync did not finish')


def seed(client):
    return client.post('/api/applications',json={'company':'Example','job_title':'Engineer','date_applied':'2026-10-01','email_reference':'Original reference'}).json()


def save_mail_limit(client, limit):
    settings = client.get('/api/settings/general').json()
    revision = settings.pop('revision')
    return client.put('/api/settings/general', json={**settings, 'mail_sync_max_messages': limit, 'expected_revision': revision})


def test_sender_priority_catches_up_and_publicity_is_only_searched_on_request(client):
    service = setup(client, [[]])
    service.clock = lambda: datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp()
    client.app.state.google = service.google
    client.post('/api/applications/sync')
    assert finish(client)['gmail'] == 'COMPLETED'

    account = hashlib.sha256(b'person@example.com').hexdigest()
    preferred, publicity = 'notify@hiring.example', 'donotreply@match.indeed.com'
    with Session(service.engine) as session:
        session.add(MailSenderFilter(account=account, sender=preferred, kind='priority'))
        session.add(MailImportReceipt(account=account, message_id='ca15', thread_id='legacy', state='REVIEW',
            subject='Legacy digest', reason='Review', message_at=datetime(2026, 10, 23)))
        session.commit()

    previous_delivery = str(int(datetime(2026, 10, 20, tzinfo=timezone.utc).timestamp()) * 1000)
    service.clock = lambda: datetime(2026, 11, 5, tzinfo=timezone.utc).timestamp()
    service.mail = FakeMail([[
        mail('ca13', 'Thank you for applying for Engineer at Example.', sender=publicity),
        mail('ca14', 'Thank you for applying for Developer at Example.', sender='notifications@indeed.com'),
        {**mail('ca12', 'We received your details.', sender='Recruiting <NOTIFY@hiring.example>'),
         'internal_date': previous_delivery, 'keyword_match': False},
    ]])
    service.mail.messages['ca15'] = mail('ca15', 'Job digest', sender=publicity)
    save_mail_limit(client, 1)
    client.post('/api/applications/sync')
    first = finish(client)
    assert first['limit_reached'] and service.mail.reads == ['ca12']
    assert service.mail.search_modes == [((preferred,), (publicity,), False), ((), (publicity,), False)]

    save_mail_limit(client, 10)
    client.post('/api/applications/sync')
    standard = finish(client)
    assert standard['created'] == 1 and standard['review_count'] == standard['publicity_count'] == 1
    assert service.mail.reads == ['ca12', 'ca14'] and service.mail.sender_reads == ['ca15']
    assert service.mail.search_modes[-2:] == [((preferred,), (publicity,), False), ((), (publicity,), False)]

    client.post('/api/applications/sync', json={'include_publicity': True})
    fallback = finish(client)
    assert fallback['created'] == 0 and fallback['publicity_count'] == 2
    assert service.mail.search_modes[-3:] == [((preferred,), (publicity,), False), ((), (publicity,), False), ((publicity,), (), True)]
    assert service.mail.reads == ['ca12', 'ca14', 'ca13']
    assert [row['message_id'] for row in client.get('/api/workspace/mail-reviews').json()['items']] == ['ca12']
    assert {row['message_id'] for row in client.get('/api/workspace/mail-reviews?publicity=true').json()['items']} == {'ca13', 'ca15'}


@pytest.mark.parametrize('limit', [0, 1001, 1.5, True, None])
def test_mail_limit_rejects_invalid_values_without_changing_saved_settings(client, limit):
    assert client.get('/api/settings/general').json()['mail_sync_max_messages'] == 100
    assert save_mail_limit(client, limit).status_code == 422
    assert client.get('/api/settings/general').json()['mail_sync_max_messages'] == 100


def test_mail_limit_persists_and_new_runs_continue_without_skipping_mail_or_rereading_receipts(client):
    from app.application_sync import ApplicationSync
    service = setup(client, [[mail('ca01', 'Unclear message')],
                             [mail('ca02', 'Unclear message', thread='bb'),
                              mail('ca03', 'Thank you for applying for Engineer at Example.', thread='cc')]])
    service.clock = lambda: 1800000000
    assert save_mail_limit(client, 2).status_code == 200
    client.post('/api/applications/sync'); first = finish(client)
    assert first['gmail'] == 'LIMIT_REACHED' and first['state'] == 'PARTIAL'
    assert first['checked'] == first['mail_limit'] == 2 and first['limit_reached']
    assert first['gmail_checked_through'] is None and first['review_count'] == 2
    assert service.mail.reads == ['ca01', 'ca02'] and first['drive'] == 'COMPLETED'
    restarted = ApplicationSync(service.engine, service.settings, service.google, service.mail, service.drive,
                                clock=lambda: 1800000100)
    client.app.state.application_sync = restarted
    try:
        client.post('/api/applications/sync'); second = finish(client)
        assert second['gmail'] == 'COMPLETED' and not second['limit_reached']
        assert second['mail_limit'] == 2 and second['checked'] == second['created'] == 1
        assert second['gmail_checked_through'] is not None
        assert service.mail.reads == ['ca01', 'ca02', 'ca03']
        assert len(client.get('/api/applications').json()) == 1
    finally:
        restarted.close()
        client.app.state.application_sync = service


def test_exact_mail_limit_completes_and_existing_boundary_is_not_advanced_by_a_later_capped_run(client):
    service = setup(client, [[mail('ca04', 'Unclear message')]])
    service.clock = lambda: 1800000000
    save_mail_limit(client, 1)
    client.post('/api/applications/sync'); first = finish(client)
    assert first['gmail'] == 'COMPLETED' and first['checked'] == 1
    assert not first['limit_reached']
    service.clock = lambda: 1800000100
    service.mail = FakeMail([[mail('ca04', 'Unclear message'), mail('ca05', 'Unclear message'),
                              mail('ca06', 'Unclear message')]])
    client.post('/api/applications/sync'); capped = finish(client)
    assert capped['gmail'] == 'LIMIT_REACHED' and capped['checked'] == 1
    assert capped['gmail_checked_through'] == first['gmail_checked_through']
    assert service.mail.reads == ['ca05']
    client.post('/api/applications/sync'); final = finish(client)
    assert final['gmail'] == 'COMPLETED' and final['checked'] == 1
    assert final['gmail_checked_through'] != first['gmail_checked_through']
    assert service.mail.reads == ['ca05', 'ca06']


def test_settings_changes_during_a_running_sync_apply_only_to_the_next_run(client):
    service = setup(client, [[mail('ca07', 'Unclear message'), mail('ca08', 'Unclear message')]])
    save_mail_limit(client, 1)
    gate, started = Event(), Event()
    original = service.mail.application_messages
    def blocked(token, **bounds):
        started.set(); gate.wait(3); return original(token, **bounds)
    service.mail.application_messages = blocked
    try:
        client.post('/api/applications/sync')
        assert started.wait(2)
        assert save_mail_limit(client, 5).status_code == 200
    finally:
        gate.set()
    first = finish(client)
    assert first['checked'] == first['mail_limit'] == 1 and first['limit_reached']
    client.post('/api/applications/sync'); second = finish(client)
    assert second['mail_limit'] == 5 and second['checked'] == 1 and second['gmail'] == 'COMPLETED'


def test_capped_batch_applies_clear_updates_but_keeps_unmatched_older_evidence_for_review(client):
    app = seed(client)
    service = setup(client, [[mail('ca09', 'Engineer at Example. Votre candidature n’a pas été retenue.'),
                             mail('ca10', 'We invite you to an interview.', thread='missing', subject='Interview with Another'),
                             mail('ca11', 'Thank you for applying for Developer at Another.', thread='missing', subject='Application Developer at Another')]])
    save_mail_limit(client, 2)
    client.post('/api/applications/sync'); first = finish(client)
    assert first['checked'] == 2 and first['updated'] == 1 and first['limit_reached']
    assert client.get('/api/applications/' + app['id']).json()['outcome'] == 'UNSUCCESSFUL'
    client.post('/api/applications/sync'); second = finish(client)
    assert second['checked'] == second['created'] == 1 and second['gmail'] == 'COMPLETED'
    assert second['review_count'] == 1 and second['reviews'][0]['message_id'] == 'ca10'
    assert service.mail.reads == ['ca09', 'ca10', 'ca11']


def test_sync_paginates_new_and_existing_mail_then_drive_and_retries_without_duplicates(client):
    confirmation=mail('abc1','Thank you for applying for Engineer at Example.',day=1)
    rejection=mail('abc2',"Votre candidature n’a pas été retenue.",day=8)
    service=setup(client,[[rejection],[confirmation]])
    assert client.post('/api/applications/sync').status_code == 200
    result=finish(client)
    assert result['state']=='COMPLETED' and result['gmail']==result['drive']=='COMPLETED'
    assert result['created']==1 and result['updated']==0 and result['checked']==2 and result['review_count']==0
    apps=client.get('/api/applications').json()
    assert len(apps)==1 and apps[0]['company']=='Example' and apps[0]['date_applied']=='2026-10-01'
    assert apps[0]['status']=='CLOSED' and apps[0]['outcome']=='UNSUCCESSFUL'
    assert 'abc1' in apps[0]['email_reference'] and 'abc2' in apps[0]['email_reference']
    assert service.drive.calls==2
    assert sorted(service.mail.reads) == ['abc1', 'abc2']  # the matching pass reuses its payloads
    old_reads=len(service.mail.reads)
    client.post('/api/applications/sync'); repeated=finish(client)
    assert repeated['created']==repeated['updated']==0 and len(service.mail.reads)==old_reads
    assert len(client.get('/api/applications').json())==1
    assert client.get('/api/applications/sync/status',headers={'Authorization':'Bearer agent'}).status_code==403


def test_confirmation_with_company_in_subject_uses_the_email_calendar_date(client):
    confirmation = mail('ca16', 'We have received your application for the position of Engineer.',
                        subject='Thank you for your application at Example.')
    confirmation['headers'][1]['value'] = '01 Oct 2026 23:30:00 -0400'
    setup(client, [[confirmation]])
    client.post('/api/applications/sync')
    result = finish(client)
    assert result['created'] == 1 and result['review_count'] == 0
    assert client.get('/api/applications').json()[0]['date_applied'] == '2026-10-01'


def test_latest_explicit_update_wins_without_overwriting_original_fields_or_quoted_history(client):
    app=seed(client)
    service=setup(client,[[mail('abc3','Engineer at Example. We invite you to an interview.',day=9),
        mail('abc4',"Engineer at Example. Votre candidature n’a pas été retenue.",day=8),
        mail('abc5','Engineer at Example. Thanks for your reply.<blockquote>Votre candidature n’a pas été retenue.</blockquote>',day=10)]])
    client.post('/api/applications/sync'); result=finish(client)
    saved=client.get('/api/applications/'+app['id']).json()
    assert saved['status']=='INTERVIEW' and saved['date_applied']==app['date_applied']
    assert saved['job_title']=='Engineer' and saved['email_reference'].startswith('Original reference')
    assert result['updated']==1 and result['review_count']==3
    assert {row['message_id'] for row in result['reviews']}=={'abc3','abc4','abc5'}


def test_ambiguous_or_unsupported_messages_stay_for_review_and_closed_records_are_not_reopened(client):
    first=seed(client); seed(client)
    service=setup(client,[[mail('abc6','Thank you for applying for Engineer at Example.'), mail('abc7','New job advertisements for you.',subject='Job digest',thread='bb')]])
    client.post('/api/applications/sync'); result=finish(client)
    assert result['created']==0 and result['review_count']==2
    assert len(client.get('/api/applications').json())==2
    client.patch('/api/applications/'+first['id'],json={'status':'CLOSED','outcome':'WITHDRAWN'})
    ref=mail('abc8','We invite you to an interview.',thread='cc')
    client.patch('/api/applications/'+first['id'],json={'email_reference':'[Gmail:abc8]'})
    service.mail=FakeMail([[ref]])
    client.post('/api/applications/sync'); finish(client)
    assert client.get('/api/applications/'+first['id']).json()['outcome']=='WITHDRAWN'


def test_partial_mail_failure_preserves_committed_records_and_still_runs_drive(client):
    service=setup(client,[[mail('abc9','Thank you for applying for Engineer at Example.'),mail('abca','Unused',thread='bb')]])
    service.mail.messages['abca']=GoogleConnectionError('Reconnect Gmail.')
    client.post('/api/applications/sync'); result=finish(client)
    assert result['state']=='PARTIAL' and result['created']==1 and result['drive']=='COMPLETED'
    assert service.drive.calls==2 and len(client.get('/api/applications').json())==1
    assert 'Reconnect Gmail.' in result['warnings']


def test_duplicate_presses_join_running_job_and_missing_connections_are_actionable(client):
    service=setup(client,[[mail('abcb','New jobs')]])
    gate, started=Event(),Event()
    original=service.mail.application_messages
    def blocked(token, **bounds):
        started.set(); gate.wait(3); return original(token, **bounds)
    service.mail.application_messages=blocked
    try:
        first=client.post('/api/applications/sync').json()
        assert started.wait(2)
        second=client.post('/api/applications/sync').json()
        assert first['id']==second['id']
    finally: gate.set()
    finish(client)
    service.google=SimpleNamespace(status=lambda:{'email':None,'capabilities':{'gmail_read':False}})
    service.drive=FakeDrive(False)
    client.post('/api/applications/sync'); result=finish(client)
    assert result['gmail']==result['drive']=='SETUP_REQUIRED' and result['state']=='PARTIAL'


def test_disabled_gmail_api_reports_setup_without_claiming_expired_consent(client):
    service = setup(client, [[]])
    def disabled(_token, **_bounds):
        raise GoogleConnectionError('Enable the Gmail API in your Google Cloud project, then retry.', kind='setup_required')
    service.mail.application_messages = disabled
    client.post('/api/applications/sync')
    result = finish(client)
    assert result['gmail'] == 'SETUP_REQUIRED' and result['state'] == 'PARTIAL'
    assert result['checked'] == result['created'] == result['updated'] == 0
    assert result['drive'] == 'COMPLETED'
    assert 'Enable the Gmail API' in result['warnings'][0]
    assert result['gmail_ready'] and 'Enable the Gmail API' in result['gmail_message']


def test_expired_connection_reports_actionable_gmail_readiness_before_a_run(client):
    service = setup(client, [[]])
    service.google = SimpleNamespace(status=lambda: {'status':'RECONNECT_REQUIRED','email':'person@example.com',
        'capabilities':{'gmail_read':False},'message':'Google authorization expired. Reconnect Google.'})
    status = client.get('/api/applications/sync/status').json()
    assert status['state'] == 'IDLE' and status['gmail_ready'] is False
    assert status['gmail_message'] == 'Google authorization expired. Reconnect Google.'
    client.post('/api/applications/sync')
    result = finish(client)
    assert result['gmail'] == 'SETUP_REQUIRED' and result['checked'] == 0
    assert result['gmail_message'] == status['gmail_message']
    assert result['drive'] == 'COMPLETED'  # device sync remains independent of mailbox consent
    assert not service.mail.reads


@pytest.mark.parametrize('operation', ['application_messages', 'application_message'])
def test_transient_gmail_read_limit_retries_without_restarting_saved_imports(client, monkeypatch, operation):
    service = setup(client, [[mail('abcf', 'Thank you for applying for Engineer at Example.')]])
    original = getattr(service.mail, operation)
    attempts, waits = [], []
    def limited(*args, **kwargs):
        attempts.append(args)
        if len(attempts) == 1:
            raise GoogleConnectionError('Limited', kind='rate_limit', retry_after=17)
        return original(*args, **kwargs)
    setattr(service.mail, operation, limited)
    monkeypatch.setattr(service.closed, 'wait', lambda delay: waits.append(delay) or False)
    client.post('/api/applications/sync')
    result = finish(client)
    assert result['gmail'] == 'COMPLETED' and result['created'] == result['checked'] == 1
    assert len(attempts) == 2 and waits == [17]
    assert len(client.get('/api/applications').json()) == 1


@pytest.mark.parametrize(('retry_after', 'waits'), [(None, [5, 10, 20]), (120, [])])
def test_persistent_gmail_limit_has_bounded_retries_and_honors_long_retry_after(client, monkeypatch, retry_after, waits):
    service = setup(client, [[]])
    delays, attempts = [], []
    def limited(_token, **_bounds):
        attempts.append(1)
        raise GoogleConnectionError('Provider rate limit reached.', kind='rate_limit', retry_after=retry_after)
    service.mail.application_messages = limited
    monkeypatch.setattr(service.closed, 'wait', lambda delay: delays.append(delay) or False)
    client.post('/api/applications/sync')
    result = finish(client)
    assert result['gmail'] == 'FAILED' and result['drive'] == 'COMPLETED'
    assert delays == waits and len(attempts) == len(waits) + 1


def test_gmail_retry_rechecks_the_account_after_waiting(client, monkeypatch):
    service = setup(client, [[]])
    attempts = []
    def limited(_token, **_bounds):
        attempts.append(1)
        raise GoogleConnectionError('Limited', kind='rate_limit')
    def switch_account(_delay):
        service.google = SimpleNamespace(status=lambda: {'email': 'other@example.com', 'capabilities': {'gmail_read': True}})
        return False
    service.mail.application_messages = limited
    monkeypatch.setattr(service.closed, 'wait', switch_account)
    client.post('/api/applications/sync')
    result = finish(client)
    assert result['gmail'] == 'FAILED' and len(attempts) == 1
    assert not client.get('/api/applications').json()


def test_receipt_and_application_writes_are_atomic_and_dates_are_not_invented(client,monkeypatch):
    message=mail('abcc','Thank you for applying for Engineer at Example.')
    def fail(*_args,**_kwargs): raise RuntimeError('Simulated event failure')
    monkeypatch.setattr(mailbox_import,'record_event',fail)
    with pytest.raises(RuntimeError):
        mailbox_import.reconcile(client.app.state.engine,client.app.state.settings,'account',message)
    with Session(client.app.state.engine) as session:
        assert session.scalar(select(func.count()).select_from(Application))==0
        assert session.scalar(select(func.count()).select_from(MailImportReceipt))==0
    monkeypatch.undo()
    message['headers']=[{'name':'Subject','value':'Application'}]
    mailbox_import.reconcile(client.app.state.engine,client.app.state.settings,'account',message)
    assert not client.get('/api/applications').json()


def test_changed_google_identity_cannot_apply_mail_read_from_another_account(client):
    service=setup(client,[[mail('abcd','Thank you for applying for Engineer at Example.')]])
    original=service.mail.application_message
    def switch(message_id):
        value=original(message_id)
        service.google=SimpleNamespace(status=lambda:{'email':'other@example.com','capabilities':{'gmail_read':True}})
        return value
    service.mail.application_message=switch
    client.post('/api/applications/sync'); result=finish(client)
    assert result['state']=='PARTIAL' and not client.get('/api/applications').json()


def test_completed_boundary_survives_service_restart_and_only_reads_new_mail(client):
    from app.application_sync import ApplicationSync
    start = 1800000000
    old = {**mail('ab10', 'Unknown message'), 'internal_date': str((start - 10) * 1000)}
    edge = {**mail('ab11', 'Another unknown message', thread='bb'), 'internal_date': str(start * 1000)}
    service = setup(client, [[old, edge]])
    service.clock = lambda: start
    client.post('/api/applications/sync'); first = finish(client)
    assert first['checked'] == first['review_count'] == 1
    assert service.mail.reads == ['ab10']  # current-second arrival is left for the next window
    restarted = ApplicationSync(service.engine, service.settings, service.google, service.mail, service.drive,
                                clock=lambda: start + 10)
    client.app.state.application_sync = restarted
    try:
        assert restarted.status()['gmail_checked_through'] == first['gmail_checked_through']
        client.post('/api/applications/sync'); second = finish(client)
        assert second['checked'] == 1 and second['review_count'] == 2
        assert service.mail.reads == ['ab10', 'ab11']
        assert service.mail.searches[-1][1:] == (start - 300, start + 10)
        restarted.clock = lambda: start + 5  # a backwards clock must not move the checkpoint back
        client.post('/api/applications/sync'); repeated = finish(client)
        assert repeated['checked'] == 0 and repeated['review_count'] == 2
        assert repeated['gmail_checked_through'] == second['gmail_checked_through']
        assert service.mail.reads == ['ab10', 'ab11']
    finally:
        restarted.close()
        client.app.state.application_sync = service


def test_failed_scan_keeps_boundary_and_retry_skips_already_read_reviews(client):
    start = 1800000000
    old = mail('ab12', 'Needs review')
    pending = mail('ab13', 'Thank you for applying for Engineer at Example.', thread='bb')
    service = setup(client, [[old, pending]])
    service.clock = lambda: start
    service.mail.messages['ab13'] = GoogleConnectionError('Read unavailable', kind='unavailable')
    client.post('/api/applications/sync'); failed = finish(client)
    assert failed['gmail'] == 'FAILED' and failed['gmail_checked_through'] is None
    assert failed['checked'] == failed['review_count'] == 1
    service.mail.messages['ab13'] = pending
    service.mail.reads.clear()
    client.post('/api/applications/sync'); resumed = finish(client)
    assert resumed['gmail'] == 'COMPLETED' and resumed['checked'] == resumed['created'] == 1
    assert service.mail.reads == ['ab13'] and resumed['review_count'] == 1
    boundary = resumed['gmail_checked_through']
    service.clock = lambda: start + 100
    service.mail.application_messages = lambda *args, **kwargs: (_ for _ in ()).throw(GoogleConnectionError('Unavailable'))
    client.post('/api/applications/sync'); failed_again = finish(client)
    assert failed_again['gmail_checked_through'] == boundary


def test_boundary_uses_scan_start_not_finish_or_sender_date_and_is_per_account(client):
    start = 1800000000
    old = mail('ab14', 'Unknown message')
    old['headers'][1]['value'] = '01 Oct 2099 12:00:00 +0200'
    during = {**mail('ab15', 'Newly arrived unknown message', thread='bb'), 'internal_date': str((start + 1) * 1000)}
    service = setup(client, [[old]])
    service.clock = lambda: start
    original = service.mail.application_message
    def receive_during_scan(message_id):
        result = original(message_id)
        service.clock = lambda: start + 100
        service.mail.pages[0].append(during)
        service.mail.messages[during['id']] = during
        return result
    service.mail.application_message = receive_during_scan
    client.post('/api/applications/sync'); first = finish(client)
    account = hashlib.sha256(b'person@example.com').hexdigest()
    with Session(service.engine) as session:
        assert session.get(MailSyncBoundary, account).checked_through == start
    service.mail.application_message = original
    client.post('/api/applications/sync'); second = finish(client)
    assert second['checked'] == 1 and service.mail.reads == ['ab14', 'ab15']
    service.google = SimpleNamespace(status=lambda: {'email': 'other@example.com', 'capabilities': {'gmail_read': True}})
    assert service.status()['gmail_checked_through'] is None
    service.mail = FakeMail([[mail('ab14', 'Unknown message')]])
    client.post('/api/applications/sync'); other = finish(client)
    assert other['checked'] == 1 and isinstance(service.mail.searches[-1][1], int)
    assert other['gmail_scan_from'] is not None


def test_boundary_overlap_picks_up_late_visibility_without_rereading_known_mail(client):
    start = 1800000000
    known = {**mail('ab16', 'Unknown message'), 'internal_date': str((start - 10) * 1000)}
    late = {**mail('ab17', 'Later visible message', thread='bb'), 'internal_date': str((start - 120) * 1000)}
    service = setup(client, [[known]])
    service.clock = lambda: start
    client.post('/api/applications/sync'); finish(client)
    service.mail.pages[0].append(late)
    service.mail.messages[late['id']] = late
    service.clock = lambda: start + 10
    client.post('/api/applications/sync'); result = finish(client)
    assert result['checked'] == 1 and result['review_count'] == 2
    assert service.mail.reads == ['ab16', 'ab17']


def test_gmail_sync_adapter_reads_paginated_html_without_attachments_or_mailbox_writes():
    import base64
    calls=[]
    def api(capability,method,path,**kwargs):
        calls.append((capability,method,path,kwargs))
        value={'messages':[{'id':'abcd'}],'nextPageToken':'next'} if path.endswith('/messages') else {
            'id':'abcd','threadId':'aa','internalDate':'1790850000000','payload':{'parts':[
                {'mimeType':'text/html','body':{'data':base64.urlsafe_b64encode(b'<p>Confirmation</p>').decode()}},
                {'mimeType':'text/plain','filename':'private.txt','body':{'data':base64.urlsafe_b64encode(b'attachment').decode()}}],
                'headers': [{'name': 'From', 'value': 'Recruiting <HR@employer.example>'}]}}
        return httpx.Response(200, json=value)
    provider=GoogleMailProvider(SimpleNamespace(api=api))
    assert provider.application_messages('previous', after=1790000000, before=1791000000)['nextPageToken']=='next'
    message=provider.application_message('abcd')
    assert '<p>Confirmation</p>' in message['content'] and 'attachment' not in message['content']
    assert calls[0][3]['params']['pageToken']=='previous'
    assert calls[0][3]['params']['q'].endswith(' after:1790000000 before:1791000000')
    assert {'application', 'apply', 'applying', 'postuler', 'Bewerbung', 'postulación', 'candidarsi', 'solliciteren'} <= {
        term.strip('{}') for term in calls[0][3]['params']['q'].split()}
    provider.application_messages(include_senders=('hr@employer.example',), exclude_senders=('donotreply@match.indeed.com',))
    assert calls[-1][3]['params']['q'] == '-in:spam -in:trash -in:drafts -from:donotreply@match.indeed.com {from:hr@employer.example}'
    provider.application_messages(include_senders=('donotreply@match.indeed.com',), publicity=True)
    assert '{from:donotreply@match.indeed.com} {"your application"' in calls[-1][3]['params']['q']
    assert provider.application_sender('abcd') == 'hr@employer.example'
    assert calls[-1][3]['params']['metadataHeaders'] == 'From' and calls[-1][3]['params']['format'] == 'metadata'
    assert all(call[:2]==('gmail_read','GET') for call in calls)


def test_empty_gmail_projection_is_no_new_mail_and_malformed_results_are_not_success():
    params = []
    def empty(*args, **kwargs):
        params.append(kwargs['params'])
        return httpx.Response(204)
    provider = GoogleMailProvider(SimpleNamespace(api=empty))
    assert provider.application_messages(after=1790000000, before=1791000000) == {}
    assert 'resultSizeEstimate' in params[0]['fields']
    for response in (httpx.Response(200, content=b''), httpx.Response(200, json=None)):
        provider = GoogleMailProvider(SimpleNamespace(api=lambda *args, **kwargs: response))
        with pytest.raises(GoogleConnectionError, match='unreadable search result'):
            provider.application_messages()


@pytest.mark.parametrize('label,created',[('Alternance Engineer',True),("Voir l’offre d’emploi",False)])
def test_iscod_import_uses_a_named_role_never_a_generic_link_label(client,label,created):
    body=f"<p>Votre CV a été envoyé à l’entreprise Example - IT qui recherche un alternant ! Équipe ISCOD.</p><a href='https://www.iscod.fr/offres-emploi-en-alternance/engineer-123'>{label}</a>"
    message=mail('abce',body)
    message['headers'][1]['value']='01 Oct 2026 23:30:00 -0400'
    account=hashlib.sha256(b'person@example.com').hexdigest()
    first=mailbox_import.reconcile(client.app.state.engine,client.app.state.settings,account,message)
    assert first[1] is created
    records=client.get('/api/applications').json()
    if created:
        assert records[0]['job_title']==label and records[0]['date_applied']=='2026-10-01'
        assert records[0]['status']=='SUBMITTED'
    else:
        assert not records


@pytest.mark.parametrize('months', [0, 121, 1.5, True, None])
def test_initial_scan_months_are_validated_before_any_work_is_started(client, months):
    service = setup(client, [[]])
    response = client.post('/api/applications/sync', json={'lookback_months': months})
    assert response.status_code == 422
    assert service.mail.searches == []
    with Session(service.engine) as session:
        assert session.scalar(select(func.count()).select_from(MailSyncScope)) == 0


def test_first_scan_defaults_to_three_calendar_months_and_excludes_older_mail(client):
    from app.application_sync import months_before
    start = int(datetime(2026, 10, 28, 12, tzinfo=timezone.utc).timestamp())
    floor = months_before(start, 3, 'Europe/Paris')
    older = {**mail('fa01', 'Too old'), 'internal_date': str((floor - 1) * 1000)}
    recent = {**mail('fa02', 'Recent unknown message'), 'internal_date': str((floor + 1) * 1000)}
    service = setup(client, [[recent, older]])
    service.clock = lambda: start
    assert service.status()['initial_scan_required']
    client.post('/api/applications/sync'); value = finish(client)
    assert value['checked'] == 1 and service.mail.reads == ['fa02']
    assert service.mail.searches[0][1:] == (floor, start)
    assert value['lookback_months'] == 3 and not value['initial_scan_required']
    assert datetime.fromisoformat(value['gmail_scan_from'].replace('Z', '+00:00')).timestamp() == floor


def test_first_scan_choice_survives_caps_restart_and_a_later_different_option(client):
    from app.application_sync import ApplicationSync, months_before
    start = int(datetime(2026, 10, 28, 12, tzinfo=timezone.utc).timestamp())
    service = setup(client, [[mail('fa03', 'Unknown message'), mail('fa04', 'Another message')]])
    service.clock = lambda: start
    save_mail_limit(client, 1)
    client.post('/api/applications/sync', json={'lookback_months': 1}); first = finish(client)
    assert first['limit_reached'] and first['gmail_checked_through'] is None
    assert not first['initial_scan_required'] and first['lookback_months'] == 1
    restarted = ApplicationSync(service.engine, service.settings, service.google, service.mail, service.drive,
                                clock=lambda: start + 86400 * 30)
    client.app.state.application_sync = restarted
    try:
        assert restarted.status()['gmail_scan_from'] == first['gmail_scan_from']
        client.post('/api/applications/sync', json={'lookback_months': 12}); second = finish(client)
        assert second['gmail'] == 'COMPLETED' and second['lookback_months'] == 1
        assert service.mail.searches[-1][1] == months_before(start, 1, 'Europe/Paris')
        assert service.mail.reads == ['fa03', 'fa04']
    finally:
        restarted.close()
        client.app.state.application_sync = service


def test_existing_completed_accounts_do_not_need_a_new_first_scan_choice(client):
    from app.mailbox_evidence import months_before

    service = setup(client, [[]])
    account = hashlib.sha256(b'person@example.com').hexdigest()
    with Session(service.engine) as session:
        session.add(MailSyncBoundary(account=account, checked_through=1800000000)); session.commit()
    service.clock = lambda: 1800000100
    assert not service.status()['initial_scan_required']
    client.post('/api/applications/sync', json={'lookback_months': 1}); finish(client)
    assert service.mail.searches[0][1:] == (months_before(1800000100, 3, 'Europe/Paris') - 1, 1800000100)
    with Session(service.engine) as session:
        assert session.get(MailSyncScope, account) is None
    service.clock = lambda: 1800000200
    client.post('/api/applications/sync'); finish(client)
    assert service.mail.searches[-1][1:] == (1800000100 - 300, 1800000200)


@pytest.mark.parametrize(('start', 'months', 'expected'), [
    ('2026-05-31T10:00:00+02:00', 3, '2026-02-28T10:00:00+01:00'),
    ('2024-03-31T10:00:00+02:00', 1, '2024-02-29T10:00:00+01:00'),
    ('2026-01-15T10:00:00+01:00', 3, '2025-10-15T10:00:00+02:00'),
])
def test_month_lookback_uses_calendar_months_and_workspace_timezone(start, months, expected):
    from app.application_sync import months_before
    assert months_before(datetime.fromisoformat(start).timestamp(), months, 'Europe/Paris') == datetime.fromisoformat(expected).timestamp()


def test_different_provider_confirmations_sharing_a_gmail_thread_remain_distinct(client):
    first = mail('fa05', 'Application submitted Engineer Acme - Paris The following items were sent to Acme. Good luck!', thread='shared')
    second = mail('fa06', 'Application submitted Developer Other - Lyon The following items were sent to Other. Good luck!', thread='shared')
    service = setup(client, [[first, second]])
    client.post('/api/applications/sync'); value = finish(client)
    records = client.get('/api/applications').json()
    assert value['created'] == 2 and {r['company'] for r in records} == {'Acme', 'Other'}
    with Session(service.engine) as session:
        events = list(session.scalars(select(TimelineEvent).where(TimelineEvent.actor_reference == 'gmail-sync', TimelineEvent.event_type == 'MANUAL')))
        assert len(events) == 2 and all(e.event_metadata['mail_scanner'] == 'indeed' for e in events)
    client.post('/api/applications/sync'); repeated = finish(client)
    assert repeated['created'] == repeated['updated'] == repeated['checked'] == 0


def test_first_scan_lower_bound_survives_a_failed_read(client):
    start = int(datetime(2026, 10, 28, 12, tzinfo=timezone.utc).timestamp())
    message = mail('fa07', 'Unrecognized template')
    service = setup(client, [[message]])
    service.clock = lambda: start
    service.mail.messages['fa07'] = GoogleConnectionError('Temporary outage', kind='unavailable')
    client.post('/api/applications/sync', json={'lookback_months': 2}); failed = finish(client)
    assert failed['gmail'] == 'FAILED' and failed['gmail_checked_through'] is None
    assert not failed['initial_scan_required'] and failed['lookback_months'] == 2
    service.mail.messages['fa07'] = message
    service.clock = lambda: start + 86400 * 31
    client.post('/api/applications/sync', json={'lookback_months': 12}); finished = finish(client)
    assert finished['gmail'] == 'COMPLETED' and finished['gmail_scan_from'] == failed['gmail_scan_from']
    assert service.mail.searches[0][1] == service.mail.searches[-1][1]


def test_account_change_during_preflight_never_applies_the_first_account_scope_to_the_new_one(client):
    service = setup(client, [[mail('fa08', 'Unrecognized template')]])
    def switch_account(**_):
        service.google = SimpleNamespace(status=lambda: {'email': 'other@example.com', 'capabilities': {'gmail_read': True}})
        return {'running': False, 'conflicts': 0}
    service.drive.run = switch_account
    client.post('/api/applications/sync', json={'lookback_months': 6}); value = finish(client)
    assert value['gmail'] == 'FAILED' and service.mail.searches == service.mail.reads == []
    assert value['initial_scan_required'] and value['gmail_scan_from'] is None
    with Session(service.engine) as session:
        assert session.get(MailSyncScope, hashlib.sha256(b'person@example.com').hexdigest()).lookback_months == 6
        assert session.get(MailSyncScope, hashlib.sha256(b'other@example.com').hexdigest()) is None


def test_french_freework_confirmation_and_reply_share_reconciliation_and_audit_language(client):
    confirmation = mail('fa09', 'Votre candidature au poste Engineer chez Acme a bien été envoyée.')
    rejection = mail('fa10', 'Votre candidature n’a pas été retenue.', day=2)
    for message in (confirmation, rejection):
        message['headers'].append({'name': 'From', 'value': 'contact@free-work.com'})
    service = setup(client, [[confirmation, rejection]])
    client.post('/api/applications/sync'); value = finish(client)
    assert value['created'] == 1 and value['review_count'] == 0
    record = client.get('/api/applications').json()[0]
    assert (record['company'], record['job_title'], record['status'], record['outcome']) == ('Acme', 'Engineer', 'CLOSED', 'UNSUCCESSFUL')
    with Session(service.engine) as session:
        events = list(session.scalars(select(TimelineEvent).where(TimelineEvent.actor_reference == 'gmail-sync', TimelineEvent.event_type == 'MANUAL')))
        assert len(events) == 2
        assert all(event.event_metadata['mail_scanner'] == 'freework' and event.event_metadata['mail_language'] == 'fr' for event in events)


def test_cached_matching_reuses_one_scan_per_message_without_extra_reads(client, monkeypatch):
    from app import mailbox_evidence
    scans = []
    original = mailbox_evidence.scan_email
    def counted_scan(*args, **kwargs):
        scans.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(mailbox_evidence, 'scan_email', counted_scan)
    service = setup(client, [[mail('fb01', 'Your application was unsuccessful.', day=2),
                             mail('fb02', 'Thank you for applying for Engineer at Example.')]])
    client.post('/api/applications/sync'); value = finish(client)
    assert value['created'] == 1 and value['review_count'] == 0
    assert service.mail.reads == ['fb01', 'fb02'] and len(scans) == 2
    assert client.get('/api/applications').json()[0]['outcome'] == 'UNSUCCESSFUL'


def test_ambiguous_strong_references_cannot_be_disambiguated_by_a_weaker_role_match(client):
    first = seed(client)
    second = client.post('/api/applications', json={'company': 'Another', 'job_title': 'Developer',
        'date_applied': '2026-10-01', 'email_reference': '[Gmail:fb03]'}).json()
    client.patch('/api/applications/' + first['id'], json={'email_reference': '[Gmail:fb03]'})
    setup(client, [[mail('fb03', 'Thank you for applying for Developer at Another.')]])
    client.post('/api/applications/sync'); value = finish(client)
    assert value['created'] == value['updated'] == 0 and value['review_count'] == 1
    assert 'Several applications' in value['reviews'][0]['reason']
    assert {record['id'] for record in client.get('/api/applications').json()} == {first['id'], second['id']}


def test_recent_review_is_rechecked_once_and_matches_employer_and_role(client):
    def apply(company, role):
        return client.post('/api/applications', json={
            'company': company, 'job_title': role, 'date_applied': '2026-10-01', 'email_reference': 'Original reference'
        }).json()

    target = apply('Nordwind GmbH', 'Entwickler Fullstack (m/w/d)')
    same_company = apply('Nordwind GmbH', 'Designer')
    same_role = apply('Anders', 'Entwickler Fullstack (m/w/d)')
    reply = mail('fb04', 'Wir können Ihre Bewerbung leider nicht weiter berücksichtigen.',
                 subject='Ihre Bewerbung als Entwickler Full-Stack', sender='HR <jobs@nordwind.example>', day=9)
    alert = mail('fb05', 'Votre alerte : 20 nouvelles offres correspondent à votre profil. '
                 'Nordwind GmbH sucht Entwickler Full-Stack.', subject='Entwickler Full-Stack',
                 sender='alerts@notification.bebee.com', day=10, thread='other')
    service = setup(client, [[reply, alert]])
    service.clock = lambda: datetime(2026, 10, 15, tzinfo=timezone.utc).timestamp()
    account = hashlib.sha256(b'person@example.com').hexdigest()
    with Session(service.engine) as session:
        session.add(MailImportReceipt(account=account, message_id='fb04', thread_id='aa', state='REVIEW',
                                      subject='Pending review', reason='Old scanner', sender='jobs@nordwind.example',
                                      message_at=datetime(2026, 10, 9, 10)))
        session.commit()

    client.post('/api/applications/sync')
    result = finish(client)
    assert (result['checked'], result['created'], result['updated'], result['review_count']) == (2, 0, 1, 0)
    assert client.get('/api/applications/' + target['id']).json()['outcome'] == 'UNSUCCESSFUL'
    for other in (same_company, same_role):
        assert client.get('/api/applications/' + other['id']).json()['status'] == 'SUBMITTED'
    with Session(service.engine) as session:
        ignored = session.get(MailImportReceipt, (account, 'fb05'))
        assert ignored.state == 'IGNORED' and ignored.application_id is None
    client.post('/api/applications/sync')
    assert finish(client)['checked'] == 0
    assert service.mail.reads == ['fb05', 'fb04']


@pytest.mark.parametrize('contact_in_followup', [False, True])
@pytest.mark.parametrize('application_date', ['2026-06-30', '2026-10-01'])
def test_sync_creates_confirmations_and_retries_missed_closures_using_hiring_contact(client, contact_in_followup, application_date):
    from app.mailbox_evidence import MAIL_CLASSIFIER_VERSION

    general = client.get('/api/settings/general').json()
    revision = general.pop('revision')
    assert client.put('/api/settings/general', json={**general, 'mail_sync_not_before': '2026-07-01',
                     'expected_revision': revision}).status_code == 200

    def apply(company, role, **extra):
        response = client.post('/api/applications', json={
            'company': company, 'job_title': role, 'date_applied': application_date,
            'email_reference': 'Original reference', **extra,
        })
        assert response.status_code == 201, response.text
        return response.json()

    target = apply('Acme France', 'Engineer (F/H)',
                   **({} if contact_in_followup else {'contact_email': 'jobs@acme.com'}))
    other_role = apply('Acme France', 'Designer', contact_email='jobs@acme.com')
    other_company = apply('Other Employer', 'Engineer (F/H)', contact_email='jobs@other.com')
    closure = mail('fc10', 'Bonjour, le poste a été pourvu.', day=9,
                   sender='Human Resources <person@acme.com>', subject='RE: Suivi de ma candidature — Engineer (F/H)')
    confirmation = mail('fc11', 'Thank you for applying for Tester at New Employer.', day=12, thread='new')
    service = setup(client, [[closure, confirmation]])
    service.clock = lambda: datetime(2026, 10, 15, tzinfo=timezone.utc).timestamp()
    account = hashlib.sha256(b'person@example.com').hexdigest()
    with Session(service.engine) as session:
        if contact_in_followup:
            followup = session.scalar(select(FollowUp).where(FollowUp.application_id == target['id']))
            followup.recipient_email = 'jobs@acme.com'
        session.add(MailImportReceipt(account=account, message_id='fc10', thread_id='aa', state='REVIEW',
                    subject=closure['headers'][0]['value'], sender='person@acme.com', reason='Old scanner',
                    message_at=datetime(2026, 10, 9, 10), scanner_version=1))
        session.add(MailSyncBoundary(account=account, checked_through=int(datetime(2026, 10, 10, tzinfo=timezone.utc).timestamp()),
                                     query_version=2))
        session.commit()

    client.post('/api/applications/sync'); result = finish(client)
    assert (result['created'], result['updated'], result['checked'], result['review_count']) == (1, 1, 2, 0)
    saved = client.get('/api/applications/' + target['id']).json()
    assert (saved['status'], saved['outcome'], saved['date_applied']) == ('CLOSED', 'UNSUCCESSFUL', application_date)
    assert saved['email_reference'].startswith('Original reference') and 'fc10' in saved['email_reference']
    for other in (other_role, other_company):
        assert client.get('/api/applications/' + other['id']).json()['status'] == 'SUBMITTED'
    with Session(service.engine) as session:
        receipt = session.get(MailImportReceipt, (account, 'fc10'))
        assert (receipt.state, receipt.application_id, receipt.scanner_version) == ('APPLIED', target['id'], MAIL_CLASSIFIER_VERSION)
    assert len(client.get('/api/applications').json()) == 4
    client.post('/api/applications/sync'); repeated = finish(client)
    assert (repeated['checked'], repeated['created'], repeated['updated']) == (0, 0, 0)
    assert len(client.get('/api/applications').json()) == 4


@pytest.mark.parametrize('shared_domain', ['employer.com', 'gmail.com'])
def test_closure_cannot_choose_between_vacancies_or_infer_an_employer_from_personal_mail(client, shared_domain):
    companies = ('Employer One',) if shared_domain == 'gmail.com' else ('Employer One', 'Employer Two')
    for company in companies:
        response = client.post('/api/applications', json={'company': company, 'job_title': 'Engineer',
                    'date_applied': '2026-10-01', 'contact_email': 'jobs@' + shared_domain,
                    'email_reference': 'Original reference'})
        assert response.status_code == 201, response.text
    service = setup(client, [[mail('fc12', 'Le poste a été pourvu.', day=9,
                    sender='person@' + shared_domain, subject='RE: Suivi de ma candidature — Engineer')]])
    client.post('/api/applications/sync'); result = finish(client)
    assert result['created'] == 0 and result['review_count'] == 1
    assert all(app['status'] == 'SUBMITTED' for app in client.get('/api/applications').json())
    with Session(service.engine) as session:
        receipt = session.get(MailImportReceipt, (hashlib.sha256(b'person@example.com').hexdigest(), 'fc12'))
        assert not receipt.lifecycle_applied


def test_known_hiring_contact_does_not_override_an_explicitly_different_employer(client):
    target = client.post('/api/applications', json={'company': 'Existing Employer', 'job_title': 'Engineer',
        'date_applied': '2026-10-01', 'contact_email': 'recruiter@agency.com', 'email_reference': 'Original reference'}).json()
    setup(client, [[mail('fc13', 'Thank you for applying for Engineer at New Employer.', day=9,
        sender='recruiter@agency.com')]])
    client.post('/api/applications/sync'); result = finish(client)
    assert (result['created'], result['updated']) == (1, 0)
    assert client.get('/api/applications/' + target['id']).json()['revision'] == target['revision']
    assert {app['company'] for app in client.get('/api/applications').json()} == {'Existing Employer', 'New Employer'}


def test_ignored_address_is_skipped_without_excluding_other_addresses_at_same_employer(client):
    hidden = 'alerts@example.test'
    visible = 'hiring@example.test'
    service = setup(client, [[
        mail('fb06', 'Thank you for applying for Designer at Example.', sender=hidden),
        mail('fb07', 'Thank you for applying for Engineer at Example.', sender=visible),
    ]])
    client.app.state.google = service.google
    assert client.post('/api/workspace/mail-filters/ignore', json={'sender': hidden}).status_code == 200
    client.post('/api/applications/sync', json={'include_publicity': True})
    result = finish(client)
    assert (result['checked'], result['created'], result['review_count']) == (1, 1, 0)
    assert service.mail.reads == ['fb07']
    assert all(hidden in excluded for _, excluded, _ in service.mail.search_modes)


def test_recent_mail_cannot_import_an_application_dated_before_2026(client):
    old_application = mail('fc01', 'Your application was sent to Acme Engineer Acme · Paris Applied on May 1, 2022')
    service = setup(client, [[old_application]])
    client.post('/api/applications/sync'); result = finish(client)
    assert result['checked'] == 1 and result['created'] == result['updated'] == 0
    assert client.get('/api/applications').json() == []
    with Session(service.engine) as session:
        receipt = session.get(MailImportReceipt, (hashlib.sha256(b'person@example.com').hexdigest(), 'fc01'))
        assert receipt.state == 'IGNORED' and '2026-01-01' in receipt.reason


def test_legacy_completed_account_search_always_has_the_absolute_mail_boundary(client):
    from app.mailbox_evidence import mail_boundary_timestamp
    service = setup(client, [[]])
    account = hashlib.sha256(b'person@example.com').hexdigest()
    with Session(service.engine) as session:
        session.add(MailSyncBoundary(account=account, checked_through=1600000000)); session.commit()
    client.post('/api/applications/sync'); finish(client)
    floor = mail_boundary_timestamp(client.get('/api/settings/general').json())
    assert service.mail.searches[0][1] == floor - 1


@pytest.mark.parametrize('boundary', ['2025-12-31', '2026-02-30', 'bad', None])
def test_invalid_or_pre2026_mail_boundaries_are_rejected(client, boundary):
    general = client.get('/api/settings/general').json()
    revision = general.pop('revision')
    response = client.put('/api/settings/general', json={**general, 'mail_sync_not_before': boundary, 'expected_revision': revision})
    assert response.status_code == 422
    assert client.get('/api/settings/general').json()['mail_sync_not_before'] == '2026-01-01'


def test_an_older_trashed_vacancy_does_not_block_a_new_2026_application(client):
    previous = client.post('/api/applications', json={'company':'Example', 'job_title':'Engineer',
        'date_applied':'2022-01-01', 'email_reference':'Old application'}).json()
    client.delete('/api/applications/' + previous['id'])
    setup(client, [[mail('fc02', 'Thank you for applying for Engineer at Example.')]])
    client.post('/api/applications/sync'); value = finish(client)
    assert value['created'] == 1
    current = client.get('/api/applications').json()
    assert len(current) == 1 and current[0]['id'] != previous['id'] and current[0]['date_applied'] == '2026-10-01'
