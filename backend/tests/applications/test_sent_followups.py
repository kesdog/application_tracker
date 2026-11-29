from copy import deepcopy
from datetime import date, datetime
from threading import Event

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.mailbox_evidence import account_key
from app.mailbox_scan import GmailScan
from app.mailbox_sent import reconcile_sent
from app.models import Application, FollowUp, FollowUpStatus, MailImportReceipt, TimelineEvent
from tests.support import create_application


EMAIL = 'owner@example.org'


def sent(message_id='ab123', **changes):
    return {'id': message_id, 'thread_id': 'ab12', 'labels': ['SENT'],
            'headers': [{'name': 'From', 'value': EMAIL}, {'name': 'To', 'value': 'hiring@acme.com'},
                        {'name': 'Subject', 'value': 'Suivi de ma candidature - Engineer'},
                        {'name': 'Date', 'value': '7 Nov 2026 12:00:00 +0100'}],
            'content': '<p>Bonjour, je reviens concernant ma candidature chez Acme au poste Engineer.</p>', **changes}


def application(client, **changes):
    return create_application(client, **{'company': 'Acme', 'job_title': 'Engineer', **changes})


def test_recovers_ignored_send_idempotently_preserves_draft_and_closed_outcome(client):
    app = application(client)
    engine = client.app.state.engine
    with Session(engine) as session:
        record = session.get(Application, app['id'])
        record.status = 'CLOSED'
        before = session.scalar(select(FollowUp).where(FollowUp.application_id == app['id']))
        before.subject, before.body = 'Edited draft', 'Keep this text'
        draft_id = before.id
        session.add(MailImportReceipt(account=account_key(EMAIL), message_id='ab123', thread_id='ab12',
                    sender=EMAIL, subject='Suivi', state='IGNORED', reason='Sent from the connected mailbox.'))
        session.commit()
    assert reconcile_sent(engine, account_key(EMAIL), sent(), mailbox_email=EMAIL) == app['id']
    assert reconcile_sent(engine, account_key(EMAIL), sent(), mailbox_email=EMAIL) is None
    with Session(engine) as session:
        assert session.get(Application, app['id']).status.value == 'CLOSED'
        draft = session.get(FollowUp, draft_id)
        assert (draft.status, draft.subject, draft.body) == (FollowUpStatus.PREPARED, 'Edited draft', 'Keep this text')
        item = session.scalar(select(FollowUp).where(FollowUp.status == FollowUpStatus.SENT))
        assert item.sent_at == datetime(2026, 11, 7, 11)
        assert item.recipient_email == 'hiring@acme.com'
        assert session.scalar(select(func.count()).select_from(FollowUp)) == 2
        assert session.scalar(select(func.count()).select_from(TimelineEvent).where(TimelineEvent.event_type == 'FOLLOWUP_SENT')) == 1
        assert session.get(MailImportReceipt, (account_key(EMAIL), 'ab123')).state == 'FOLLOWUP_SENT'
    response = client.get('/api/followups?status=SENT').json()
    assert response['total'] == 1


@pytest.mark.parametrize('change', [
    {'labels': ['DRAFT']}, {'labels': []}, {'labels': ['SENT', 'DRAFT']},
    {'content': '<p>Merci pour votre retour.</p><blockquote>Je reviens concernant ma candidature chez Acme.</blockquote>'},
    {'content': '<p>Comme convenu voici le prototype.</p>'},
    {'headers': [{'name': 'From', 'value': EMAIL}, {'name': 'To', 'value': 'hiring@acme.com'},
                 {'name': 'Subject', 'value': 'Follow-up on my order'},
                 {'name': 'Date', 'value': '7 Nov 2026 12:00:00 +0100'}],
     'content': '<p>I am following up about an order I placed at Acme.</p>'},
    {'headers': [{'name': 'From', 'value': 'stranger@example.org'}]},
])
def test_drafts_and_ordinary_replies_are_not_sent_followups(client, change):
    application(client)
    reconcile_sent(client.app.state.engine, account_key(EMAIL), sent(**change), mailbox_email=EMAIL)
    assert client.get('/api/followups?status=SENT').json()['total'] == 0


def test_shared_employer_inbox_is_not_a_unique_application_match(client):
    application(client, job_title='Backend Developer')
    application(client, job_title='Frontend Developer')
    engine = client.app.state.engine
    assert reconcile_sent(engine, account_key(EMAIL), sent(), mailbox_email=EMAIL) is None
    with Session(engine) as session:
        assert session.get(MailImportReceipt, (account_key(EMAIL), 'ab123')).state == 'REVIEW'


def test_sent_scan_revisits_ignored_receipts_with_recent_bound_and_real_labels(client):
    app = application(client)
    engine = client.app.state.engine
    searches = []
    class Mail:
        def sent_followup_messages(self, token, *, after, before):
            searches.append((after, before))
            return {'messages': [{'id': 'ab123'}]}
        def application_messages(self, *args, **kwargs):
            return {}
        def application_message(self, message_id):
            return deepcopy(sent(message_id))
    with Session(engine) as session:
        session.add(MailImportReceipt(account=account_key(EMAIL), message_id='ab123', thread_id='ab12',
                    sender=EMAIL, subject='Suivi', state='IGNORED', reason='Sent from the connected mailbox.'))
        session.commit()
    scan = GmailScan(engine=engine, settings=Settings(_env_file=None), mail=Mail(),
                     connection_status=lambda: {'email': EMAIL, 'capabilities': {'gmail_read': True}}, email=EMAIL,
                     mail_limit=10, closed=Event(), clock=lambda: datetime(2026, 11, 26).timestamp(), progress=lambda **kw: None)
    scan.run()
    assert searches[0][0] >= int(datetime(2026, 8, 25).timestamp())
    assert scan.updated_ids == {app['id']}
    assert scan.checked == 1


@pytest.mark.parametrize('copy_recipient', [False, True])
def test_reuses_exact_prepared_message_without_creating_another_draft(client, copy_recipient):
    app = application(client)
    engine = client.app.state.engine
    with Session(engine) as session:
        item = session.scalar(select(FollowUp).where(FollowUp.application_id == app['id']))
        item.subject = 'Suivi de ma candidature - Engineer'
        item.body = 'Bonjour, je reviens concernant ma candidature chez Acme au poste Engineer.'
        item.recipient_email = 'hiring@acme.com'
        item_id = item.id
        session.commit()
    message = sent()
    if copy_recipient:
        message['headers'].append({'name': 'Cc', 'value': 'aaa@acme.com'})
    reconcile_sent(engine, account_key(EMAIL), message, mailbox_email=EMAIL)
    with Session(engine) as session:
        assert session.get(FollowUp, item_id).status == FollowUpStatus.SENT
        assert session.scalar(select(func.count()).select_from(FollowUp)) == 1


def test_deleted_application_is_not_revived_by_a_sent_message(client):
    app = application(client)
    engine = client.app.state.engine
    with Session(engine) as session:
        session.get(Application, app['id']).deleted_at = datetime(2026, 11, 10)
        session.commit()
    assert reconcile_sent(engine, account_key(EMAIL), sent(), mailbox_email=EMAIL) is None
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(FollowUp).where(FollowUp.status == FollowUpStatus.SENT)) == 0


def test_sent_recovery_preserves_human_dismissal(client):
    application(client)
    engine = client.app.state.engine
    with Session(engine) as session:
        session.add(MailImportReceipt(account=account_key(EMAIL), message_id='ab123', thread_id='ab12',
                    sender=EMAIL, subject='Suivi', state='IGNORED', reason='Dismissed after human review'))
        session.commit()
    assert reconcile_sent(engine, account_key(EMAIL), sent(), mailbox_email=EMAIL) is None
    assert client.get('/api/followups?status=SENT').json()['total'] == 0


def test_recent_sends_can_update_older_tracked_applications_but_older_mail_stays_out_of_scope(client):
    app = application(client, date_applied='2025-10-01')
    message = sent()
    message['headers'][-1]['value'] = '7 Nov 2025 12:00:00 +0100'
    assert reconcile_sent(client.app.state.engine, account_key(EMAIL), message, mailbox_email=EMAIL,
                          not_before=date(2026, 1, 1)) is None
    assert client.get('/api/followups?status=SENT').json()['total'] == 0
    assert reconcile_sent(client.app.state.engine, account_key(EMAIL), sent(), mailbox_email=EMAIL,
                          not_before=date(2026, 1, 1)) == app['id']
    assert client.get('/api/followups?status=SENT').json()['total'] == 1


@pytest.mark.parametrize('body', [
    'Bonjour, je reviens concernant ma candidature chez Acme au poste Engineer.',
    'Je reviens vers vous au sujet de ma candidature pour le poste Engineer chez Acme.',
    'Je vous relance au sujet de ma candidature chez Acme.',
    'I am checking in on my application for Engineer at Acme.',
])
def test_sent_followup_does_not_need_followup_wording_in_its_subject(client, body):
    app = application(client)
    message = sent()
    message['headers'][2]['value'] = 'RE: Engineer at Acme'
    message['content'] = body
    assert reconcile_sent(client.app.state.engine, account_key(EMAIL), message, mailbox_email=EMAIL) == app['id']
    assert client.get('/api/followups?status=SENT').json()['total'] == 1


def test_sent_bcc_and_missing_recipient_messages_do_not_stall_the_allowance(client):
    app = application(client)
    hidden = sent()
    hidden['headers'][1]['name'] = 'Bcc'
    assert reconcile_sent(client.app.state.engine, account_key(EMAIL), hidden, mailbox_email=EMAIL) == app['id']
    missing = sent('ab129')
    missing['headers'] = [header for header in missing['headers'] if header['name'] != 'To']
    reconcile_sent(client.app.state.engine, account_key(EMAIL), missing, mailbox_email=EMAIL)
    with Session(client.app.state.engine) as session:
        receipt = session.get(MailImportReceipt, (account_key(EMAIL), 'ab129'))
        assert receipt is not None and receipt.state != 'FOLLOWUP_SENT'


def test_distinct_sends_in_one_thread_keep_their_actual_send_times(client):
    application(client)
    engine = client.app.state.engine
    first, second = sent(), sent('ab124')
    second['headers'][-1]['value'] = '8 Nov 2026 12:00:00 +0100'
    reconcile_sent(engine, account_key(EMAIL), first, mailbox_email=EMAIL)
    reconcile_sent(engine, account_key(EMAIL), second, mailbox_email=EMAIL)
    with Session(engine) as session:
        rows = list(session.scalars(select(FollowUp).where(FollowUp.status == FollowUpStatus.SENT).order_by(FollowUp.sent_at)))
        assert [row.sent_at.day for row in rows] == [7, 8]


@pytest.mark.parametrize('existing_source', [False, True])
def test_manual_send_is_reused_despite_body_rendering_differences_without_changing_saved_text(client, existing_source):
    app = application(client)
    engine = client.app.state.engine
    with Session(engine) as session:
        item = session.scalar(select(FollowUp).where(FollowUp.application_id == app['id']))
        item.status, item.sent_at = FollowUpStatus.SENT, datetime(2026, 11, 7, 11)
        item.subject, item.recipient_email = 'Suivi de ma candidature - Engineer', 'hiring@acme.com'
        item.body = 'The original saved sent text, preserved.'
        identity = item.id
        if existing_source:
            session.add(TimelineEvent(application_id=app['id'], event_type='MANUAL', actor_type='SYSTEM',
                actor_reference='gmail-sync', summary='Sent email source',
                event_metadata={'gmail_message_id': 'ab123', 'direction': 'SENT'}))
        session.commit()
    assert reconcile_sent(engine, account_key(EMAIL), sent(), mailbox_email=EMAIL) == app['id']
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(FollowUp)) == 1
        assert session.get(FollowUp, identity).body == 'The original saved sent text, preserved.'
        binding = session.scalar(select(TimelineEvent).where(TimelineEvent.event_metadata['gmail_message_id'].as_string() == 'ab123'))
        assert binding.event_metadata['followup_id'] == identity
        assert session.scalar(select(func.count()).select_from(TimelineEvent).where(
            TimelineEvent.event_metadata['gmail_message_id'].as_string() == 'ab123')) == 1


def test_two_gmail_messages_sent_in_the_same_second_remain_distinct(client):
    application(client)
    engine = client.app.state.engine
    reconcile_sent(engine, account_key(EMAIL), sent('ab123'), mailbox_email=EMAIL)
    reconcile_sent(engine, account_key(EMAIL), sent('ab124'), mailbox_email=EMAIL)
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(FollowUp).where(FollowUp.status == 'SENT')) == 2


def test_provider_queries_sent_window_and_keeps_labels():
    from app.google_connection import GoogleMailProvider
    class Response:
        status_code = 200
        def __init__(self, value): self.value = value
        def json(self): return self.value
    class Connection:
        calls = []
        def api(self, *args, **kwargs):
            self.calls.append((args, kwargs))
            return Response({'id': 'ab123', 'threadId': 'ab12', 'labelIds': ['SENT'], 'payload': {}})
    connection = Connection()
    provider = GoogleMailProvider(connection)
    provider.sent_followup_messages('next', after=100, before=200)
    params = connection.calls[0][1]['params']
    assert 'in:sent' in params['q'] and 'after:100 before:200' in params['q']
    assert params['pageToken'] == 'next'
    assert provider.application_message('ab123')['labels'] == ['SENT']
    assert 'labelIds' in connection.calls[1][1]['params']['fields']


@pytest.mark.parametrize('already_linked', [False, True])
def test_continue_sync_advances_past_an_ordinary_reply_with_one_message_allowance(client, already_linked):
    app = application(client)
    if already_linked:
        with Session(client.app.state.engine) as session:
            session.add(MailImportReceipt(account=account_key(EMAIL), message_id='ab120', thread_id='ab12',
                        application_id=app['id'], sender=EMAIL, subject='Suivi', state='APPLIED', reason=''))
            session.commit()
    class Mail:
        def sent_followup_messages(self, token, **kwargs):
            return {'messages': [{'id': 'ab120'}, {'id': 'ab123'}]}
        def application_messages(self, *args, **kwargs): return {}
        def application_message(self, message_id):
            return sent(message_id, **({'content': '<p>Merci pour votre retour.</p>'} if message_id == 'ab120' else {}))
    def scan():
        return GmailScan(engine=client.app.state.engine, settings=Settings(_env_file=None), mail=Mail(),
                        connection_status=lambda: {'email': EMAIL, 'capabilities': {'gmail_read': True}}, email=EMAIL,
                        mail_limit=1, closed=Event(), clock=lambda: datetime(2026, 11, 26).timestamp(), progress=lambda **kw: None)
    first, second = scan(), scan()
    first.run()
    assert first.checked == 1 and first.updated_ids == {app['id']}
    second.run()
    assert second.checked == 1 and second.updated_ids == {app['id']}
    if already_linked:
        with Session(client.app.state.engine) as session:
            assert session.get(MailImportReceipt, (account_key(EMAIL), 'ab120')).state == 'SENT_LINKED'
