from datetime import datetime, timezone

import pytest

from app.recipient_mail import ApplicationMailResearch, message_candidates


CONTEXT = {'company': 'Acme', 'job_title': 'Software Engineer',
           'email_reference': 'https://mail.google.com/mail/u/0/#all/abc123'}


def message(sender='Acme Recruiting <team@acme.teamtailor-mail.com>', reply=None, text=None):
    headers = [{'name': 'From', 'value': sender},
               {'name': 'Subject', 'value': 'Acme - Software Engineer application received'}]
    if reply:
        headers.append({'name': 'Reply-To', 'value': reply})
    return {'id': 'abc123', 'headers': headers,
            'internal_date': str(int(datetime.now(timezone.utc).timestamp() * 1000)),
            'content': text or '<p>Thank you for your application for Software Engineer at Acme.</p>'}


def test_authoritative_reply_to_wins_and_sender_alone_does_not_establish_a_reply_channel():
    accepted, outcome = message_candidates(message(reply='hiring@acme.com'), CONTEXT)
    assert outcome == 'verified_reply'
    assert accepted[0]['email'] == 'hiring@acme.com'
    assert accepted[0]['reply_header'] == 'Reply-To'
    assert accepted[0]['employer_match']['state'] == 'confirmed'
    assert not message_candidates(message(sender='Acme Recruiting <notification@ats.test>'), CONTEXT)[0]
    assert not message_candidates(message(reply='no_reply@acme.com'), CONTEXT)[0]
    assert not message_candidates(message(reply='support@acme.com'), CONTEXT)[0]


def test_welcomekit_relay_requires_employer_role_and_explicit_reply_instructions():
    sender='Acme <acme-abc@candidates.welcomekit.co>'
    assert not message_candidates(message(sender), CONTEXT)[0]
    value=message(sender, text='<p>Software Engineer at Acme. Pour répondre, envoyez un email à cette adresse.</p>')
    assert message_candidates(value, CONTEXT)[0][0]['email'] == 'acme-abc@candidates.welcomekit.co'
    assert not message_candidates(value, {**CONTEXT, 'company': 'Other'})[0]
    assert not message_candidates(value, {**CONTEXT, 'job_title': 'Data Engineer'})[0]


@pytest.mark.parametrize('extra', [
    'Please do not reply to this email.',
    'Votre CV a été envoyé à notre entreprise partenaire.',
])
def test_no_reply_and_intermediary_content_cannot_become_verified(extra):
    assert not message_candidates(message(text=f'<p>Acme Software Engineer application. {extra}</p>'), CONTEXT)[0]


def test_school_relay_requires_evidence_of_its_own_hiring():
    context={**CONTEXT, 'company': 'Studi CFA'}
    value=message('Studi CFA <person@studicfa.teamtailor-mail.com>', text='<p>Studi CFA Software Engineer application.</p>')
    value['headers'][1]['value']='Studi CFA Software Engineer application'
    assert not message_candidates(value, context)[0]
    value['content']='<p>Studi CFA Software Engineer application pour notre équipe interne.</p>'
    assert message_candidates(value, context)[0]


def test_mail_window_is_enforced_before_body_read_and_errors_are_reported():
    class Provider:
        def can_read_messages(self):
            return True

        def application_message_metadata(self, message_id):
            return {'id': message_id, 'internal_date': '1'}

        def application_message(self, message_id):
            raise AssertionError('Old message body must never be read')

    result=ApplicationMailResearch(Provider()).discover(CONTEXT)
    assert result['attempts'][0]['outcome'] == 'outside_mail_window'
    assert not result['candidates']

    class Broken(Provider):
        def application_message_metadata(self, message_id):
            raise RuntimeError('private credential detail')

    result=ApplicationMailResearch(Broken()).discover(CONTEXT)
    assert result['attempts'][0]['error_type'] == 'RuntimeError'
    assert 'private' not in str(result)


def test_recent_linked_message_is_read_once_with_bounded_deduplicated_ids():
    class Provider:
        def __init__(self):
            self.reads=[]

        def can_read_messages(self):
            return True

        def application_message_metadata(self, message_id):
            return message()

        def application_message(self, message_id):
            self.reads.append(message_id)
            return message()

    provider=Provider()
    result=ApplicationMailResearch(provider).discover({**CONTEXT, 'email_reference': CONTEXT['email_reference']+'\n'+CONTEXT['email_reference']})
    assert provider.reads == ['abc123']
    assert result['candidates'][0]['source_url'].endswith('#all/abc123')


def test_linked_status_update_suppresses_an_earlier_reply_and_mismatched_metadata_is_not_read():
    class Provider:
        def can_read_messages(self):
            return True

        def application_message_metadata(self, message_id):
            return {**message(), 'id': message_id}

        def application_message(self, message_id):
            value = message(reply='hiring@acme.com')
            value['id'] = message_id
            if message_id == 'def456':
                value['content'] = '<p>Acme Software Engineer application. After careful consideration, we regret to inform you that your application has been unsuccessful.</p>'
            return value

    context = {**CONTEXT, 'email_reference': CONTEXT['email_reference']+'\n[Gmail: def456]'}
    result = ApplicationMailResearch(Provider()).discover(context)
    assert result['review_required'] and not result['candidates']
    assert result['attempts'][-1]['outcome'] == 'application_update_requires_review'

    class Changed(Provider):
        def application_message_metadata(self, message_id):
            return {**message(), 'id': 'different'}

        def application_message(self, message_id):
            raise AssertionError('Unexpected message identity must not be read')

    result = ApplicationMailResearch(Changed()).discover(CONTEXT)
    assert result['attempts'][0]['outcome'] == 'message_identity_unconfirmed'


def test_partner_confirmation_retains_the_actual_employer_site_but_rejects_school_recipient():
    from app.recipient_mail import message_trail
    value = message('Alexis <admissions@iscod.fr>', text='''<p>Bonjour, votre CV a été envoyé à l’entreprise ACME qui recherche un alternant !</p>
    <p>Le descriptif de l’offre : https://www.iscod.fr/offres-emploi-en-alternance/alternance-software-engineer-paris-f-h-123456</p>
    <p>Le lien vers le site internet de l’entreprise pour vous familiariser avec son secteur : https://acme.com/</p>''')
    value['headers'][1]['value'] = "Votre CV a été envoyé à l'une de nos entreprises partenaires !"
    trail = message_trail(value, CONTEXT)
    assert trail['employer_context']['domain'] == 'acme.com'
    assert trail['employer_context']['evidence_source'] == 'application_partner_website'
    assert not message_candidates(value, CONTEXT)[0]
    assert not message_trail(value, {**CONTEXT, 'company': 'Unrelated'})
