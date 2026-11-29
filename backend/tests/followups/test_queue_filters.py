"""Queue filters narrow the same workspace, including archived message history."""
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Application, ApplicationStatus, FollowUp, FollowUpStatus, utc_now
from tests.support import create_application


@pytest.fixture
def queue_records(client):
    records = {}
    for archived in (False, True):
        for closed in (False, True):
            for status in (FollowUpStatus.PREPARED, FollowUpStatus.READY, FollowUpStatus.SENT):
                name = f"{'archived-' if archived else ''}{'closed' if closed else 'open'}-{status.value.lower()}"
                application = create_application(client, company=name)
                with Session(client.app.state.engine) as session:
                    parent = session.get(Application, application['id'])
                    parent.status = ApplicationStatus.CLOSED if closed else ApplicationStatus.SUBMITTED
                    item = session.scalar(select(FollowUp).where(FollowUp.application_id == parent.id))
                    item.status = status
                    item.sent_at = utc_now() if status == FollowUpStatus.SENT else None
                    item.approved_revision = item.revision if status == FollowUpStatus.READY else None
                    item.archived_at = utc_now() if archived else None
                    item.due_at = utc_now() + timedelta(days=10) if status == FollowUpStatus.READY else utc_now() - timedelta(days=10)
                    item.recipient_email = 'hiring@example.com' if status == FollowUpStatus.READY else None
                    parent.followup_paused = status == FollowUpStatus.READY
                    records[name] = item.id
                    session.commit()
    return records


@pytest.mark.parametrize(('status', 'archived', 'names'), [
    ('', False, {'open-prepared', 'open-ready'}),
    ('PREPARED', False, {'open-prepared'}),
    ('READY', False, {'open-ready'}),
    ('SENT', False, {'open-sent', 'closed-sent'}),
    ('NOT_READY', False, {'open-prepared'}),
    ('', True, {'archived-open-prepared', 'archived-closed-prepared', 'archived-open-ready', 'archived-closed-ready'}),
    ('PREPARED', True, {'archived-open-prepared', 'archived-closed-prepared'}),
    ('READY', True, {'archived-open-ready', 'archived-closed-ready'}),
    ('SENT', True, {'archived-open-sent', 'archived-closed-sent'}),
    ('NOT_READY', True, {'archived-open-prepared', 'archived-closed-prepared'}),
])
def test_state_and_archive_filters_keep_consistent_application_scope(client, queue_records, status, archived, names):
    response = client.get('/api/followups', params={'status': status, 'archived': archived})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['total'] == len(names)
    assert {row['id'] for row in result['items']} == {queue_records[name] for name in names}


def test_state_combines_with_due_recipient_job_pause_search_and_pagination(client, queue_records):
    filters = {'status': 'READY', 'archived': True, 'due': 'upcoming', 'recipient': 'assigned', 'paused': True,
               'q': 'ready', 'page_size': 1}
    first = client.get('/api/followups', params=filters).json()
    second = client.get('/api/followups', params={**filters, 'page': 2}).json()
    assert first['total'] == second['total'] == 2
    assert len(first['items']) == len(second['items']) == 1
    assert {first['items'][0]['id'], second['items'][0]['id']} == {
        queue_records['archived-open-ready'], queue_records['archived-closed-ready'],
    }
    for changes in ({'due': 'overdue'}, {'recipient': 'missing'}, {'paused': False}, {'q': 'prepared'}):
        result = client.get('/api/followups', params={**filters, **changes}).json()
        assert result['total'] == 0
        assert result['items'] == []


def test_not_ready_checks_recipient_presence_independently_of_approval_and_channel(client, queue_records):
    with Session(client.app.state.engine) as session:
        # An approved message with only whitespace is still missing a recipient.
        ready = session.get(FollowUp, queue_records['open-ready'])
        ready.recipient_email = '   '
        prepared = session.get(FollowUp, queue_records['open-prepared'])
        prepared.channel = 'PHONE'
        session.commit()
    result = client.get('/api/followups', params={'status': 'NOT_READY'}).json()
    assert result['total'] == 1
    assert result['items'][0]['id'] == queue_records['open-ready']
    assert result['items'][0]['status'] == 'READY'
    with Session(client.app.state.engine) as session:
        session.get(FollowUp, queue_records['open-prepared']).channel = 'BOTH'
        session.get(FollowUp, queue_records['open-ready']).recipient_email = 'hiring@example.com'
        session.commit()
    result = client.get('/api/followups', params={'status': 'NOT_READY'}).json()
    assert {row['id'] for row in result['items']} == {queue_records['open-prepared']}
    assert client.get('/api/followups', params={'status': 'NOT_READY', 'recipient': 'assigned'}).json()['total'] == 0


def test_followup_search_handles_unicode_case_and_literal_wildcards(client):
    record = create_application(client, company='ÉCOLE Straße 100%', job_title='DÉVELOPPEUR_A')
    create_application(client, company='Other', job_title='DEVELOPPEURXA')
    for term in ('école', 'STRASSE', 'développeur', '100%', '_A'):
        result = client.get('/api/followups', params={'status': 'NOT_READY', 'q': term}).json()
        assert result['total'] == 1, term
        assert result['items'][0]['application']['id'] == record['id']
