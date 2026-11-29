"""Bounded application-linked mailbox evidence, independent of browser sessions."""
import re
from datetime import datetime, timezone
from email.utils import getaddresses

from app.mailbox_evidence import months_before, read_evidence, mail_reference
from app.mailbox_matching import GMAIL_REFERENCE, company_identity, role_identity
from app.recipient_research import normalized, role_for_email
from app.recipient_sources import source_host, platform


REPLY_INVITATION = re.compile(r'pour r[eé]pondre|r[eé]pondre au.dessus|reply (?:to|above)|you can reply', re.I)
NO_REPLY = re.compile(r'do not reply|don.t reply|ne pas.{0,15}r[eé]pondre|not monitored|undeliverable', re.I)
INTERMEDIARY = re.compile(r'entreprise partenaire|partner company|forwarded your|transmis.{0,25}candidature', re.I)


def message_trail(message, context):
    """Retain a partner's explicit website/vacancy trail, not the school sender."""
    from bs4 import BeautifulSoup
    evidence = read_evidence(message)
    company = company_identity(context['company'])
    declared = company_identity(evidence.details.company or '')
    if evidence.details.kind == 'JOB_ALERT' or not company or declared != company:
        return {}
    trail = {'employer': context['company'], 'source_url': mail_reference(message['id']),
        'vacancy_url': evidence.posting.get('job_url'), 'intermediary': evidence.details.intermediary}
    # This specific template labels the hiring partner's own site separately
    # from the ISCOD posting. Unlabelled links and signature/footer sites do not.
    if evidence.sender.endswith('@iscod.fr') and evidence.details.kind == 'CV_FORWARDED':
        soup = BeautifulSoup(message.get('content', '')[:120000], 'html.parser')
        for quote in soup.select('blockquote,.gmail_quote,.gmail_extra'):
            quote.decompose()
        text = soup.get_text(' ', strip=True)
        found = re.search(r"site internet de l.entreprise.{0,180}?(https?://[^\s<>]+)", text, re.I)
        if found:
            url = found[1].rstrip('.,;)')
            if source_host(url) and platform(url)[1] == 'unconfirmed_site':
                trail['employer_context'] = {'company': context['company'], 'domain': source_host(url),
                    'status': 'confirmed', 'evidence_source': 'application_partner_website',
                    'evidence_url': trail['source_url']}
                trail['employer_url'] = url
    return trail


def message_candidates(message, context):
    evidence = read_evidence(message)
    text = evidence.current_text
    headers = evidence.headers
    combined = normalized(headers.get('subject', '') + ' ' + text)
    company = company_identity(context['company'])
    role = role_identity(context['job_title'])
    if (not company or not role or company in ('employer not disclosed', 'alternance')
            or evidence.details.kind in ('JOB_ALERT', 'CV_FORWARDED') or INTERMEDIARY.search(text)
            or f' {company} ' not in f' {combined} ' or f' {role} ' not in f" {role_identity(headers.get('subject', '') + ' ' + text)} "):
        return [], 'application_or_employer_unconfirmed'
    if evidence.scan.decision:
        return [], 'application_update_requires_review'
    if re.search(r'\b(?:studi|cfa|school|galileo|iscod|eemi)\b', company) and not re.search(
            r'\b(?:our internal team|notre [ée]quipe interne|recrutement interne)\b', text, re.I):
        return [], 'hiring_employer_unconfirmed'
    if NO_REPLY.search(text):
        return [], 'no_reply'
    addresses = getaddresses([headers.get('reply-to') or headers.get('from', '')])
    if len(addresses) != 1:
        return [], 'ambiguous_reply_address'
    name, email = addresses[0]
    email = email.strip().lower()
    if (not re.fullmatch(r'[^\s@]+@[^\s@]+\.[a-z]{2,}', email) or role_for_email(email) is None
            or re.search(r'no.?reply|do.?not.?reply|notification|mailer.daemon', email.split('@')[0], re.I)):
        return [], 'unsuitable_reply_address'
    local, domain = email.rsplit('@', 1)
    if domain in ('iscod.fr', 'indeed.com', 'linkedin.com', 'free-work.com'):
        return [], 'intermediary_reply_address'
    # Employer-specific application relays need affirmative reply instructions.
    relay = domain.endswith('.teamtailor-mail.com') or domain == 'candidates.welcomekit.co'
    invitation = bool(REPLY_INVITATION.search(text))
    employer_domain = company.replace(' ', '') in domain.split('.')[:-1]
    recruitment = bool(re.search(r'recrut|recruit|application|candidature', headers.get('subject', '') + ' ' + text, re.I))
    teamtailor = domain.endswith('.teamtailor-mail.com') and company.replace(' ', '') in domain.split('.')[0].replace('-', '')
    if not (recruitment and ((relay and (invitation or teamtailor)) or (employer_domain and (invitation or headers.get('reply-to'))))):
        return [], 'reply_ownership_or_purpose_unconfirmed'
    source = mail_reference(message['id'])
    excerpt = (headers.get('subject', '') + ' | ' + (headers.get('reply-to') or headers.get('from', '')))[:500]
    return [{
        'name': name or None, 'email': email, 'role': 'Application recruiting team',
        'purpose': 'recruitment', 'source_url': source, 'source_urls': [source],
        'publication': 'application_message', 'deliverability': 'not_checked',
        'personal_ownership': 'unknown', 'vacancy_responsibility': 'published_for_vacancy',
        'employer_match': {'state': 'confirmed', 'reasons': ['linked_message_names_employer_and_role']},
        'contact_priority': {'category': 'vacancy_specific_contact', 'score': 400,
            'score_type': 'heuristic_not_confidence', 'outreach_eligible': True,
            'recommended_action': 'review_application_reply'},
        'field_evidence': {'email': [{'source_url': source, 'excerpt': excerpt}]},
        'evidence_source': 'application_email', 'reply_header': 'Reply-To' if headers.get('reply-to') else 'From',
        'vacancy_evidence': [{'source_url': source, 'excerpt': headers.get('subject', '')[:300]}],
        'cache_stale': False,
    }], 'verified_reply'


class ApplicationMailResearch:
    def __init__(self, provider, timezone_name='Europe/Paris'):
        self.provider = provider
        self.timezone_name = timezone_name

    def discover(self, context):
        ids = list(dict.fromkeys(GMAIL_REFERENCE.findall(context.get('email_reference') or '')))[:3]
        result = {'candidates': [], 'attempts': []}
        if not ids:
            result['attempts'].append({'outcome': 'no_linked_messages'})
            return result
        provider = self.provider
        try:
            readable = bool(provider and hasattr(provider, 'application_message_metadata') and provider.can_read_messages())
        except Exception as exc:
            result['attempts'].append({'outcome': 'mailbox_error', 'error_type': type(exc).__name__})
            return result
        if not readable:
            result['attempts'].append({'outcome': 'mailbox_unavailable'})
            return result
        boundary = months_before(datetime.now(timezone.utc).timestamp(), 3, self.timezone_name)
        for message_id in ids:
            attempt = {'source_url': mail_reference(message_id)}
            try:
                metadata = provider.application_message_metadata(message_id)
                # Internal delivery time is checked before reading any body.
                stamp = int(metadata.get('internal_date') or 0) / 1000
                if metadata.get('id') != message_id:
                    attempt['outcome'] = 'message_identity_unconfirmed'
                elif stamp < boundary:
                    attempt['outcome'] = 'outside_mail_window'
                else:
                    message = provider.application_message(message_id)
                    if message.get('id') != message_id or int(message.get('internal_date') or 0) / 1000 < boundary:
                        attempt['outcome'] = 'message_changed_or_outside_window'
                    else:
                        candidates, attempt['outcome'] = message_candidates(message, context)
                        result['candidates'].extend(candidates)
                        if attempt['outcome'] == 'application_update_requires_review':
                            result['review_required'] = True
                        evidence = read_evidence(message)
                        trail = message_trail(message, context)
                        if trail:
                            result.setdefault('trail', trail)
                            if trail.get('vacancy_url'):
                                result.setdefault('vacancy_url', trail['vacancy_url'])
                        named = normalized(evidence.headers.get('subject', '') + ' ' + evidence.current_text)
                        if (evidence.details.kind != 'JOB_ALERT'
                                and f" {company_identity(context['company'])} " in f' {named} '
                                and f" {role_identity(context['job_title'])} " in f" {role_identity(named)} "
                                and evidence.posting.get('job_url')):
                            result.setdefault('vacancy_url', evidence.posting['job_url'])
            except Exception as exc:
                # Record the stage/type without leaking message bodies or tokens.
                attempt.update(outcome='mailbox_error', error_type=type(exc).__name__)
            result['attempts'].append(attempt)
        # A later linked rejection/status update must not leave an earlier
        # acknowledgement looking like an appropriate follow-up recommendation.
        if result.get('review_required'):
            result['candidates'] = []
        else:
            result['candidates'] = list({c['email']: c for c in result['candidates']}.values())
        return result
