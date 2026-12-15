"""Linked email processing is atomic, source-bound and safe to retry offline."""
from datetime import datetime, timedelta
from html import escape
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import linked_mail
from app.mail_interviews import schedule
from app.mailbox_evidence import read_evidence
from app.models import Application, Interview, LinkedEmailScan, TimelineEvent, utc_now

MID = 'abcdef1234567890'
EMAIL = 'owner@example.test'
REFERENCE = f'https://mail.google.com/mail/?authuser={EMAIL}#all/{MID}'
INVITE = ('Nous avons le plaisir de vous confirmer un entretien le mercredi 2 décembre à 17h, '
          'dans nos locaux :\nEntreprise Exemple\n18 rue Exemple\n94000 Créteil\nAu plaisir de vous rencontrer mercredi.')


def message(body=INVITE, **extra):
    return {'id': MID, 'thread_id': 'thread-example', 'content': '<pre>' + escape(body) + '</pre>',
            'headers': [{'name': 'From', 'value': 'Hiring <hiring@example.test>'},
                        {'name': 'Date', 'value': 'Sun, 29 Nov 2026 15:30:08 +0000'},
                        {'name': 'Subject', 'value': 'Votre candidature — Engineer'}], **extra}


def create(client, reference=REFERENCE):
    response = client.post('/api/applications', json={'company': 'Example', 'job_title': 'Engineer',
        'date_applied': '2026-09-03', 'email_reference': reference, 'followup_paused': True})
    assert response.status_code == 201, response.text
    return response.json()['id']


def worker(client, mail=None, ai=None, email=EMAIL):
    return linked_mail.LinkedMailWorker(client.app.state.engine, client.app.state.settings,
        SimpleNamespace(status=lambda: {'email': email, 'capabilities': {'gmail_read': True}}),
        mail or SimpleNamespace(application_message=lambda mid: message()),
        ai or SimpleNamespace(classify_application_email=lambda evidence: None))


def job(client, app_id):
    return client.get(f'/api/applications/{app_id}/linked-emails').json()[0]


def due(client, app_id):
    with Session(client.app.state.engine) as session:
        row = session.scalar(select(LinkedEmailScan).where(LinkedEmailScan.application_id == app_id))
        row.next_attempt_at = utc_now() - timedelta(seconds=1)
        session.commit()


def test_french_appointment_infers_year_from_message_and_converts_to_utc():
    parsed = schedule(read_evidence(message()))
    assert parsed.scheduled_at == datetime(2026, 12, 2, 16)
    assert parsed.type == 'ONSITE'
    assert parsed.location == 'Entreprise Exemple, 18 rue Exemple, 94000 Créteil'
    assert parsed.duration is None and parsed.interviewer is None


@pytest.mark.parametrize('body', [
    'Si vous êtes sélectionné, nous vous invitons à un entretien le 2 décembre à 17h. Adresse : Paris',
    'Entretien le 2 décembre. Adresse : Paris',
    'Entretien le 2 décembre à 17h ou à 18h. Adresse : Paris',
    'Entretien le 2 décembre à 17h.',
    'Entretien le jeudi 2 décembre à 17h. Adresse : Paris',
    'Entretien le 2026-03-29 à 02:30. Adresse : Paris',
    'Entretien le 2026-10-25 à 02:30. Adresse : Paris',
    'Interview on 03/04/2027 at 5pm. Location: London',
    'Interview December 2 2026 at 5pm EST. Location: New York',
])
def test_ambiguous_or_incomplete_schedule_needs_review(body):
    assert schedule(read_evidence(message(body))) is None


def test_english_schedule_and_html_meeting_link():
    raw = message('Interview December 2 2026 at 5:30pm UTC+02:00.')
    raw['content'] += '<a href="https://meet.google.com/abc-defg-hij">Join interview</a>'
    parsed = schedule(read_evidence(raw))
    assert parsed.scheduled_at == datetime(2026, 12, 2, 15, 30)
    assert parsed.meeting_url == 'https://meet.google.com/abc-defg-hij'


def test_manual_link_creates_interview_once_and_preserves_human_edits(client):
    app_id = create(client)
    runner = worker(client)
    assert job(client, app_id)['state'] == 'PENDING'
    runner.process_one()
    assert job(client, app_id)['state'] == 'DONE', job(client, app_id)
    app = client.get(f'/api/applications/{app_id}').json()
    assert app['status'] == 'INTERVIEW' and app['followup_paused'] is True
    rows = client.get(f'/api/applications/{app_id}/interviews').json()
    assert len(rows) == 1 and rows[0]['scheduled_at'] == '2026-12-02T16:00:00Z'
    edited = client.patch(f"/api/applications/{app_id}/interviews/{rows[0]['id']}", json={
        'location': 'Confirmed by phone', 'email_reference': 'Confirmed by the recruiter',
        'scheduled_at': '2026-12-03T17:00:00+01:00'})
    assert edited.status_code == 200
    assert client.post(f'/api/applications/{app_id}/linked-emails/scan').status_code == 200
    runner.process_one()
    rows = client.get(f'/api/applications/{app_id}/interviews').json()
    assert len(rows) == 1 and rows[0]['location'] == 'Confirmed by phone'
    assert rows[0]['scheduled_at'] == '2026-12-03T16:00:00Z'
    with Session(client.app.state.engine) as session:
        assert len(list(session.scalars(select(TimelineEvent).where(
            TimelineEvent.application_id == app_id, TimelineEvent.event_type == 'INTERVIEW_CREATED')))) == 1


def test_rejection_closes_application_without_an_interview(client):
    app_id = create(client)
    worker(client, SimpleNamespace(application_message=lambda mid: message('Your application was unsuccessful.'))).process_one()
    assert job(client, app_id)['state'] == 'DONE'
    app = client.get(f'/api/applications/{app_id}').json()
    assert (app['status'], app['outcome']) == ('CLOSED', 'UNSUCCESSFUL')
    assert client.get(f'/api/applications/{app_id}/interviews').json() == []


@pytest.mark.parametrize('quote, expected', [('We chose another candidate.', 'DONE'), ('An invented rejection.', 'REVIEW')])
def test_unclear_text_goes_to_ai_and_requires_a_real_source_quote(client, quote, expected):
    app_id = create(client)
    captured = []
    def classify(evidence):
        captured.append(evidence)
        return {'kind': 'REJECTION', 'confidence': .98, 'evidence_quote': quote,
                'explanation': 'The employer selected another candidate.'}
    raw = message('We chose another candidate.')
    raw['content'] += '<blockquote>Your interview is December 2 at 5pm.</blockquote>'
    runner = worker(client, SimpleNamespace(application_message=lambda mid: raw), SimpleNamespace(classify_application_email=classify))
    runner.process_one()
    assert job(client, app_id)['state'] == 'AI_PENDING'
    due(client, app_id)
    runner.process_one()
    assert len(captured) == 1 and 'Your interview' not in captured[0]['email_text']
    assert job(client, app_id)['state'] == expected, job(client, app_id)
    app = client.get(f'/api/applications/{app_id}').json()
    assert app['status'] == ('CLOSED' if expected == 'DONE' else 'SUBMITTED')


def test_unavailable_ai_remains_queued_and_agent_can_resolve_with_revision_guard(client):
    app_id = create(client)
    runner = worker(client, SimpleNamespace(application_message=lambda mid: message('Thank you for the update.')))
    runner.process_one()
    due(client, app_id)
    runner.process_one()
    assert job(client, app_id)['state'] == 'AI_PENDING'
    with Session(client.app.state.engine) as session:
        row = session.get(LinkedEmailScan, job(client, app_id)['id'])
        result = linked_mail.resolve(session, client.app.state.settings, row.id, row.application_revision,
            {'kind': 'OTHER', 'confidence': .95, 'evidence_quote': 'Thank you for the update.', 'explanation': 'Acknowledgment only.'})
        assert result['state'] == 'DONE'
    assert client.get(f'/api/applications/{app_id}').json()['status'] == 'SUBMITTED'


def test_a_human_edit_during_fetch_prevents_the_write(client):
    app_id = create(client)
    def fetch(mid):
        client.patch(f'/api/applications/{app_id}', json={'company': 'Edited by user'})
        return message()
    worker(client, SimpleNamespace(application_message=fetch)).process_one()
    assert job(client, app_id)['state'] == 'REVIEW'
    assert client.get(f'/api/applications/{app_id}/interviews').json() == []


def test_unlinking_during_fetch_cancels_the_job(client):
    app_id = create(client)
    def fetch(mid):
        client.patch(f'/api/applications/{app_id}', json={'email_reference': 'Other source'})
        return message()
    worker(client, SimpleNamespace(application_message=fetch)).process_one()
    assert job(client, app_id)['state'] == 'CANCELLED'
    assert client.get(f'/api/applications/{app_id}/interviews').json() == []


def test_mailbox_mismatch_does_not_read_other_accounts_mail(client):
    app_id = create(client)
    def forbidden(mid):
        pytest.fail('A different mailbox must never be read')
    worker(client, SimpleNamespace(application_message=forbidden), email='someone@example.test').process_one()
    assert job(client, app_id)['state'] == 'REVIEW'


def test_new_email_on_update_is_queued_but_unchanged_reference_is_not_restarted(client):
    app_id = create(client, 'Original source')
    assert client.get(f'/api/applications/{app_id}/linked-emails').json() == []
    client.patch(f'/api/applications/{app_id}', json={'email_reference': REFERENCE})
    first = job(client, app_id)
    worker(client).process_one()
    client.patch(f'/api/applications/{app_id}', json={'company': 'Example updated'})
    assert job(client, app_id)['id'] == first['id'] and job(client, app_id)['state'] == 'DONE'


def test_closed_application_is_not_reopened_by_invitation(client):
    app_id = create(client)
    client.patch(f'/api/applications/{app_id}', json={'status': 'CLOSED', 'outcome': 'WITHDRAWN'})
    worker(client).process_one()
    assert job(client, app_id)['state'] == 'REVIEW'
    assert client.get(f'/api/applications/{app_id}').json()['outcome'] == 'WITHDRAWN'
    assert client.get(f'/api/applications/{app_id}/interviews').json() == []


def test_native_sync_creates_the_same_interview_atomically(client):
    from app.mailbox_evidence import account_key
    from app.mailbox_import import reconcile_evidence
    app_id = create(client)
    result = reconcile_evidence(client.app.state.engine, client.app.state.settings,
        account_key(EMAIL), read_evidence(message()), mailbox_email=EMAIL)
    assert result.application_id == app_id
    assert len(client.get(f'/api/applications/{app_id}/interviews').json()) == 1
    worker(client).process_one()
    assert len(client.get(f'/api/applications/{app_id}/interviews').json()) == 1


def test_review_link_queues_analysis_even_for_an_already_saved_reference(client):
    from app.mail_reviews import decide, ReviewDecision
    from app.mailbox_evidence import account_key
    from app.models import MailImportReceipt
    app_id = create(client)
    with Session(client.app.state.engine) as session:
        session.add(MailImportReceipt(account=account_key(EMAIL), message_id=MID,
            thread_id='example-thread', sender='hiring@example.test',
            subject='Employer reply', state='REVIEW', reason='Needs linking'))
        row = session.scalar(select(LinkedEmailScan).where(LinkedEmailScan.application_id == app_id))
        row.state = 'DONE'
        session.commit()
        revision = session.get(Application, app_id).revision
        session.rollback()
        decide(session, SimpleNamespace(status=lambda: {'email': EMAIL}), client.app.state.settings, MID,
               ReviewDecision(action='link', application_id=app_id, expected_revision=revision))
    assert job(client, app_id)['state'] == 'PENDING'
    worker(client).process_one()
    assert job(client, app_id)['state'] == 'DONE'


def test_agent_classification_requires_edit_and_interview_permissions(client):
    app_id = create(client)
    raw = message('We would like to meet you to discuss your experience.')
    worker(client, SimpleNamespace(application_message=lambda mid: raw)).process_one()
    assert job(client, app_id)['state'] == 'AI_PENDING'
    token = client.post('/api/settings/agent/token').json()['token']
    headers = {'Authorization': f'Bearer {token}'}
    client.put('/api/settings/agent/permissions', json={'read': True, 'edit': True, 'interviews': False})
    def call(operation, payload):
        return client.post(f'/api/agent/tools/{operation}', json=payload, headers=headers)
    review = call('get_linked_email_review', {'job_id': job(client, app_id)['id']})
    assert review.status_code == 200, review.text
    payload = {'job_id': review.json()['id'], 'expected_revision': review.json()['expected_revision'],
        'classification': {'kind': 'INTERVIEW', 'confidence': .95,
            'evidence_quote': 'We would like to meet you', 'explanation': 'Invitation without a fixed schedule.'}}
    assert call('report_linked_email_review', payload).status_code == 403
    client.put('/api/settings/agent/permissions', json={'read': True, 'edit': True, 'interviews': True})
    stale = call('report_linked_email_review', {**payload, 'expected_revision': 999})
    assert stale.status_code == 409, stale.text
    response = call('report_linked_email_review', payload)
    assert response.status_code == 200, response.text
    assert response.json()['state'] == 'REVIEW'


def test_ai_can_select_a_confirmed_schedule_from_a_message_with_an_unrelated_date(client):
    app_id = create(client)
    raw = message('Your CV arrived on November 27 2026.\n' + INVITE)
    classification = {'kind': 'INTERVIEW', 'confidence': .98,
        'evidence_quote': 'vous confirmer un entretien', 'scheduling_quote': INVITE,
        'explanation': 'The employer confirms one appointment after acknowledging the CV.'}
    runner = worker(client, SimpleNamespace(application_message=lambda mid: raw),
        SimpleNamespace(classify_application_email=lambda evidence: classification))
    runner.process_one()
    assert job(client, app_id)['state'] == 'AI_PENDING'
    due(client, app_id)
    runner.process_one()
    assert job(client, app_id)['state'] == 'DONE', job(client, app_id)
    rows = client.get(f'/api/applications/{app_id}/interviews').json()
    assert len(rows) == 1 and rows[0]['scheduled_at'] == '2026-12-02T16:00:00Z'


def test_invalid_ai_result_is_reviewable_instead_of_repeatedly_retried(client):
    app_id = create(client)
    runner = worker(client, SimpleNamespace(application_message=lambda mid: message('Unrecognized reply.')),
        SimpleNamespace(classify_application_email=lambda evidence: {'kind': 'INVENTED'}))
    runner.process_one()
    due(client, app_id)
    runner.process_one()
    assert job(client, app_id)['state'] == 'REVIEW'


def test_reference_parser_retains_legacy_gmail_ids_and_rejects_foreign_urls():
    assert linked_mail.references('[Gmail: abc123]')['abc123'][1] is None
    assert linked_mail.references('https://evil.test/#all/abcdef123456') == {}
    assert linked_mail.references('https://mail.google.com/#search/interviews') == {}
