import pytest

from app.mail_scanners import scan_email
from app.mail_scanners.languages import applied_date, normalized, search_terms


@pytest.mark.parametrize(('provider', 'sender', 'language', 'body'), [
    ('indeed', 'apply@indeed.com', 'en', 'Application submitted Engineer Acme - Paris The following items were sent to Acme. Good luck!'),
    ('indeed', 'apply@indeed.fr', 'fr', 'Candidature envoyée Engineer Acme - Paris Les éléments suivants ont été envoyés à Acme. Bonne chance !'),
    ('linkedin', 'jobs-noreply@linkedin.com', 'en', 'Your application was sent to Acme Engineer Acme · Paris Applied on September 24, 2026'),
    ('linkedin', 'jobs-noreply@linkedin.com', 'fr', 'Votre candidature a été envoyée à Acme Engineer Acme · Paris Candidature envoyée le 24 septembre 2026'),
    ('freework', 'contact@free-work.com', 'en', 'Your application for Engineer at Acme has been successfully sent.'),
    ('freework', 'contact@free-work.com', 'fr', 'Votre candidature au poste Engineer chez Acme a bien été envoyée.'),
    ('generic', 'ats@unknown.example', 'en', 'Thank you for applying for Engineer at Acme.'),
    ('generic', 'ats@unknown.example', 'fr', 'Merci pour votre candidature pour le poste de Engineer chez Acme.'),
])
def test_provider_and_language_are_independent(provider, sender, language, body):
    result = scan_email(body, headers={'From': sender})
    assert (result.scanner, result.language) == (provider, language)
    assert (result.details.company, result.details.job_title, result.details.kind) == ('Acme', 'Engineer', 'APPLICATION_CONFIRMATION')
    assert result.decision == {}
    if provider == 'linkedin':
        assert result.details.date_applied == '2026-09-24'


@pytest.mark.parametrize('sender', ['jobs@linkedin.com', 'apply@indeed.com', 'contact@free-work.com', 'ats@example.test'])
@pytest.mark.parametrize(('text', 'status'), [
    ('Your application was unsuccessful.', 'CLOSED'),
    ('Votre candidature n’a pas été retenue.', 'CLOSED'),
    ('We invite you to an interview.', 'INTERVIEW'),
    ('Nous vous invitons à un entretien.', 'INTERVIEW'),
])
def test_all_scanners_share_explicit_multilingual_lifecycle_rules(sender, text, status):
    result = scan_email(text, headers={'from': sender})
    assert result.decision['status'] == status


def test_unknown_provider_template_uses_generic_fallback_without_using_sender_as_employer():
    result = scan_email('Thank you for applying for Developer at Example.', headers={'from': 'noreply@indeed.com'})
    assert result.scanner == 'generic' and result.details.company == 'Example'
    spoofed = scan_email('New job offers for you.', headers={'from': 'jobs@linkedin.com.evil.test'})
    assert spoofed.scanner == 'generic' and spoofed.details.kind == 'UNRECOGNIZED'


@pytest.mark.parametrize(('sender', 'subject', 'body', 'language'), [
    ('ats@oraclecloud.com', 'Thank you for your application at Acme.',
     'We have received your application for the position of Engineer.', 'en'),
    ('ats@oraclecloud.com', 'Merci pour votre candidature chez Acme',
     'Nous vous confirmons la bonne réception de votre candidature au poste de Engineer.', 'fr'),
    ('ats@myworkday.com', 'Thank you for applying at Acme',
     'Thank you for taking the time to apply for the Engineer position. We are currently reviewing all applications.', 'en'),
    ('ats@myworkday.com', 'Your application at Acme to Engineer',
     'We acknowledge receipt of your application to the job: Engineer.', 'en'),
    ('"Équipe RH de Acme" <notify@candidates.welcomekit.co>', 'Bonjour, candidature bien reçue pour Engineer',
     'Nous avons bien reçu votre candidature pour le poste de "Engineer".', 'fr'),
    ('ats@digitalrecruiters.com', 'Suite à votre candidature chez Acme',
     "Merci pour votre candidature pour le poste de/d' Engineer. Nous allons étudier votre candidature.", 'fr'),
    ('ats@teamtailor-mail.com', 'Bonjour, we have received your application at Acme 🎯',
     'Thank you so much for applying to our Engineer position at Acme!', 'en'),
])
def test_confirmations_can_name_the_employer_and_role_in_different_fields(sender, subject, body, language):
    result = scan_email(body, headers={'from': sender, 'subject': subject})
    assert (result.details.kind, result.details.company, result.details.job_title, result.language) == (
        'APPLICATION_CONFIRMATION', 'Acme', 'Engineer', language)
    rejection = scan_email(body + ' Your application was unsuccessful.', headers={'from': sender, 'subject': subject})
    assert rejection.details.kind == 'APPLICATION_UPDATE' and rejection.decision['status'] == 'CLOSED'


def test_freework_submission_with_title_in_subject_keeps_its_explicit_date_and_posting():
    link = 'https://www.free-work.com/fr/tech-it/job-mission/engineer/engineer-123'
    result = scan_email(f'<p>Votre candidature a bien été transmise à Acme le 03/11/2026.</p><a href="{link}">Engineer</a>',
                        headers={'from': 'jobs@free-work.com', 'subject': 'Confirmation de votre candidature Engineer'})
    assert (result.details.company, result.details.job_title, result.details.date_applied) == ('Acme', 'Engineer', '2026-11-03')
    assert result.details.posting['job_url'] == link


def test_a_thank_you_with_a_role_is_not_a_confirmation_without_receipt_evidence():
    result = scan_email('Thank you for taking the time to apply for the Engineer position.',
                        headers={'subject': 'Thank you for applying at Acme'})
    assert result.details.kind == 'UNRECOGNIZED'


def test_freework_alerts_and_unknown_languages_do_not_become_applications():
    result = scan_email('<p>Latest Engineer jobs at Acme. Apply now.</p><a href="https://www.free-work.com/fr/tech-it/offre/123">Engineer</a>',
                        headers={'from': 'contact@free-work.com'})
    assert result.scanner == 'freework' and result.details.company is None
    assert result.details.kind == 'UNRECOGNIZED' and not result.decision
    unknown = scan_email('Vielen Dank für Ihre Nachricht.', headers={'from': 'jobs@linkedin.com'})
    assert unknown.details.kind == 'UNRECOGNIZED' and unknown.language is None


def test_freework_requires_a_unique_specific_posting_and_ignores_other_domains():
    body = 'Votre candidature au poste Engineer chez Acme a bien été envoyée.'
    link = 'https://www.free-work.com/fr/tech-it/offre/123'
    result = scan_email(body + f'<a href="{link}">Voir l’offre</a>', headers={'from': 'contact@free-work.com'})
    assert result.details.posting['job_url'] == link and result.details.posting['source'] == 'FREEWORK'
    ambiguous = scan_email(body + f'<a href="{link}">Role</a><a href="{link}4">Other role</a>', headers={'from': 'contact@free-work.com'})
    assert ambiguous.details.posting['job_url'] is None


def test_quoted_decisions_and_conflicting_current_decisions_are_not_applied():
    quoted = scan_email('<p>Thanks for your message.</p><blockquote>Your application was unsuccessful.</blockquote>')
    assert quoted.decision == {}
    mixed = scan_email('Thank you for applying for Engineer at Acme. Your application was unsuccessful. We invite you to an interview.')
    assert mixed.decision == {} and mixed.details.kind == 'APPLICATION_UPDATE'


def test_localized_dates_do_not_depend_on_the_process_locale_or_ui_locale():
    assert applied_date('Applied on February 29, 2024') == '2024-02-29'
    assert applied_date('Candidature envoyée le 29 février 2024') == '2024-02-29'
    assert applied_date('Candidature envoyée le 31 février 2026') is None
    assert {'application', 'interview', 'candidature', 'entretien'} <= set(search_terms())


def test_language_normalization_preserves_non_latin_scripts_for_future_packs():
    assert normalized('CANDIDATURE n’a pas été retenue.') == 'candidature n a pas ete retenue'
    assert normalized('応募ありがとうございます。') == '応募ありがとうございます'


@pytest.mark.parametrize(('language', 'confirmation', 'rejection', 'interview'), [
    ('de', 'Vielen Dank für Ihre Bewerbung als Engineer bei Acme.',
     'Wir können Ihre Bewerbung leider nicht weiter berücksichtigen.', 'Wir möchten Sie zu einem Vorstellungsgespräch einladen.'),
    ('es', 'Hemos recibido tu candidatura para el puesto de Engineer en Acme.',
     'No seguiremos adelante con tu candidatura.', 'Te invitamos a una entrevista.'),
    ('it', 'Abbiamo ricevuto la tua candidatura per la posizione di Engineer presso Acme.',
     'Non proseguiremo con la tua candidatura.', 'Ti invitiamo a un colloquio.'),
    ('pt', 'Recebemos a sua candidatura para a vaga de Engineer na Acme.',
     'A sua candidatura não foi selecionada.', 'Convidamos você para uma entrevista.'),
    ('nl', 'Bedankt voor uw sollicitatie voor de functie van Engineer bij Acme.',
     'Wij gaan niet verder met uw sollicitatie.', 'Wij nodigen u uit voor een sollicitatiegesprek.'),
    ('pl', 'Otrzymaliśmy twoje zgłoszenie na stanowisko Engineer w Acme.',
     'Twoja aplikacja nie została wybrana.', 'Zapraszamy cię na rozmowę kwalifikacyjną.'),
])
def test_european_languages_can_confirm_reject_and_invite(language, confirmation, rejection, interview):
    result = scan_email(confirmation)
    assert (result.language, result.details.kind, result.details.job_title, result.details.company) == (
        language, 'APPLICATION_CONFIRMATION', 'Engineer', 'Acme')
    assert scan_email(rejection).decision == {'status': 'CLOSED', 'outcome': 'UNSUCCESSFUL'}
    assert scan_email(interview).decision == {'status': 'INTERVIEW'}


@pytest.mark.parametrize('body', [
    'We regret to inform you that your application did not meet the requirements on this occasion.',
    'Nous avons décidé de poursuivre le processus de recrutement avec d’autres candidats.',
    'Malgré toutes ses qualités, nous ne pourrons pas donner suite à celle-ci.',
    'Celle-ci ne correspond malheureusement pas au profil recherché pour le poste.',
])
def test_rejection_templates_from_recent_mail(body):
    assert scan_email(body).decision == {'status': 'CLOSED', 'outcome': 'UNSUCCESSFUL'}


@pytest.mark.parametrize('body', [
    'Bonjour, le poste a été pourvu. En espérant que vos recherches aboutissent rapidement.',
    "Le poste a été pourvu et l’offre est désormais close. Je ne peux donc pas donner suite à votre candidature.",
    'Je vous informe que le recrutement pour ce poste est désormais clôturé, celui-ci ayant été pourvu.',
    'Le poste est déjà pourvu.',
    "Ce poste n’est malheureusement plus disponible.",
])
def test_filled_or_closed_vacancy_is_an_explicit_application_outcome(body):
    result = scan_email(body)
    assert result.decision == {'status': 'CLOSED', 'outcome': 'UNSUCCESSFUL'}
    assert result.language == 'fr'


@pytest.mark.parametrize('body', [
    'Le poste n’a pas été pourvu. Votre candidature est en cours d’étude.',
    'Si le poste est pourvu, nous vous informerons.',
    'Le recrutement pour ce poste n’est pas clôturé.',
    'Le poste sera pourvu prochainement.',
])
def test_unfilled_future_and_conditional_vacancies_do_not_close_applications(body):
    assert scan_email(body).decision == {}


def test_conditional_rejection_does_not_override_confirmation():
    result = scan_email('Merci pour votre candidature pour le poste de Engineer chez Acme. '
                        "Cependant, sans nouvelles de notre part, veuillez considérer que votre candidature n'a pas été retenue.")
    assert result.details.kind == 'APPLICATION_CONFIRMATION'
    assert result.decision == {}


def test_workday_confirmation_identifies_brand_and_role():
    result = scan_email('Thank you for taking the time to complete your application for our Engineer role. '
                        'Your application will now be reviewed by our dedicated recruitment team.',
                        headers={'from': 'recruiting@myworkday.com', 'subject': 'Acme - Thank you for applying !'})
    assert (result.details.kind, result.details.company, result.details.job_title) == (
        'APPLICATION_CONFIRMATION', 'Acme', 'Engineer')
