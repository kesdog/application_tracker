from copy import deepcopy
from datetime import date, datetime, timezone
from threading import Event

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.google_connection import GoogleConnectionError, GoogleMailProvider
from app.mailbox_evidence import account_key
from app.mailbox_scan import GmailScan
from app.mailbox_search import QUERY_BYTES, related_queries
from app.models import Application, FollowUp, MailImportReceipt, MailSyncBoundary, TimelineEvent
from tests.support import create_application

EMAIL = 'owner@example.org'
NOW = datetime(2026, 11, 27, tzinfo=timezone.utc).timestamp()


def message(identity, body, subject, *, sent=False, thread=None):
    return {'id': identity, 'thread_id': thread or identity, 'labels': ['SENT'] if sent else ['INBOX'],
            'headers': [{'name': 'From', 'value': EMAIL if sent else 'hiring@acme.com'},
                        {'name': 'To', 'value': 'hiring@acme.com' if sent else EMAIL},
                        {'name': 'Subject', 'value': subject}, {'name': 'Date', 'value': '7 Nov 2026 12:00:00 +0100'}],
            'content': body}


class RelatedMail:
    def __init__(self, messages):
        self.messages = {item['id']: item for item in messages}
        self.reads, self.searches = [], []

    def application_messages(self, *args, **kwargs):
        return {}  # These messages do not match the former job-keyword query.

    def related_messages(self, query, token, **kwargs):
        self.searches.append((query, kwargs))
        identities = list(self.messages)
        page = identities[:2] if token is None else identities[2:]
        return {'messages': [{'id': key} for key in page],
                **({'nextPageToken': 'next'} if token is None and len(identities) > 2 else {})}

    def application_message(self, identity):
        self.reads.append(identity)
        return deepcopy(self.messages[identity])


def scanner(client, mail, limit=150):
    return GmailScan(engine=client.app.state.engine, settings=Settings(_env_file=None), mail=mail,
                     connection_status=lambda: {'email': EMAIL, 'capabilities': {'gmail_read': True}}, email=EMAIL,
                     mail_limit=limit, closed=Event(), clock=lambda: NOW, progress=lambda **changes: None)


def test_company_and_title_queries_are_bounded_literal_phrases_without_losing_names(client):
    with Session(client.app.state.engine) as session:
        for number in range(60):
            session.add(Application(company=f'Société {number:03d}', job_title=f'Ingénieur spécialité {number:03d} ' + 'é' * 80,
                                    date_applied=date(2026, 10, 1), email_reference='source'))
        session.add(Application(company='Acme"} from:someone OR {"Other', job_title='Engineer',
                                date_applied=date(2026, 10, 1), email_reference='source'))
        session.commit()
        queries = list(related_queries(session))
    assert len(queries) > 1 and all(len(query.encode('utf-8')) <= QUERY_BYTES for query in queries)
    joined = ' '.join(queries)
    assert all(f'"Société {number:03d}"' in joined for number in range(60))
    assert '"Acme } from:someone OR { Other"' in joined
    assert '"following up"' in joined and '"Engineer"' in joined


def test_related_search_includes_sent_without_requiring_application_keywords():
    calls = []
    class Connection:
        def api(self, *args, **kwargs):
            calls.append((args, kwargs))
            return httpx.Response(200, json={})
    GoogleMailProvider(Connection()).related_messages('{"Acme" "Engineer"}', 'page2',
        after=100, before=200, exclude_senders=('alerts@acme.com',))
    args, kwargs = calls[0]
    assert args[:2] == ('gmail_read', 'GET')
    assert kwargs['params']['q'] == '-in:spam -in:trash -in:drafts -from:alerts@acme.com {"Acme" "Engineer"} after:100 before:200'
    assert kwargs['params']['pageToken'] == 'page2'


def test_broad_sync_links_received_and_sent_history_and_confirms_body_only_followups_once(client):
    app = create_application(client, company='Acme', job_title='Engineer', date_applied='2026-06-30')
    mail = RelatedMail([
        message('ab101', 'I am following up about my application at Acme.', 'RE: Engineer', sent=True),
        message('ab102', 'The technical exercise for Acme is attached.', 'Technical exercise'),
        message('ab103', 'My Acme preparation notes: your application was unsuccessful.', 'Acme Engineer notes', sent=True),
    ])
    with Session(client.app.state.engine) as session:
        session.add(MailSyncBoundary(account=account_key(EMAIL), checked_through=int(NOW)-10, query_version=2))
        session.commit()
    first = scanner(client, mail, limit=2)
    first.run()
    assert first.checked == 2
    with Session(client.app.state.engine) as session:
        assert session.get(MailSyncBoundary, account_key(EMAIL)).query_version == 2  # cap cannot skip the last page
    second = scanner(client, mail, limit=2)
    second.run()
    assert second.checked == 1
    repeated = scanner(client, mail)
    repeated.run()
    assert repeated.checked == 0 and mail.reads == ['ab101', 'ab102', 'ab103']
    with Session(client.app.state.engine) as session:
        assert session.get(Application, app['id']).status.value == 'SUBMITTED'
        assert session.get(Application, app['id']).date_applied == date(2026, 6, 30)
        assert session.scalar(select(func.count()).select_from(FollowUp).where(FollowUp.status == 'SENT')) == 1
        receipts = [session.get(MailImportReceipt, (account_key(EMAIL), key)) for key in mail.messages]
        assert [item.state for item in receipts] == ['FOLLOWUP_SENT', 'REVIEW', 'SENT_LINKED']
        assert all(item.application_id == app['id'] for item in receipts)
        events = list(session.scalars(select(TimelineEvent).where(TimelineEvent.application_id == app['id'])))
        assert sum(event.event_metadata.get('gmail_message_id') == 'ab103' for event in events) == 1
    assert any('"Acme"' in query and '"Engineer"' in query for query, _ in mail.searches)


def test_role_only_outcome_stays_reviewable_without_closing_an_unverified_application(client):
    app = create_application(client, company='Acme', job_title='Engineer')
    mail = RelatedMail([message('ab104', 'The position you applied for has been filled.', 'Engineer', thread='unknown')])
    # Remove employer support; the name-only association is history, not a decision.
    mail.messages['ab104']['headers'][0]['value'] = 'stranger@another.com'
    scanner(client, mail).run()
    with Session(client.app.state.engine) as session:
        receipt = session.get(MailImportReceipt, (account_key(EMAIL), 'ab104'))
        assert receipt.state == 'REVIEW' and not receipt.lifecycle_applied
        assert session.get(Application, app['id']).status.value == 'SUBMITTED'


def test_related_query_loop_does_not_advance_the_mail_checkpoint(client):
    mail = RelatedMail([])
    mail.related_messages = lambda *args, **kwargs: {'nextPageToken': 'same'}
    with pytest.raises(GoogleConnectionError, match='pagination did not advance'):
        scanner(client, mail).run()
    with Session(client.app.state.engine) as session:
        assert session.get(MailSyncBoundary, account_key(EMAIL)) is None
