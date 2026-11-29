"""Match mailbox evidence from strongest identity to weakest textual evidence."""
import re
from email.utils import parseaddr
from typing import NamedTuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.mailbox_evidence import MailEvidence
from app.mail_scanners.languages import normalized
from app.models import Application, FollowUp, MailImportReceipt

GMAIL_REFERENCE = re.compile(r'(?:\[?Gmail:\s*|/#all/|#all/)([a-f0-9]+)', re.I)
REQUISITION = re.compile(r'(?<![a-z0-9])(?:JR\d{5,}|A\d{5,}|20\d{2}-\d{4,})(?![a-z0-9])', re.I)
ROLE_QUALIFIER = re.compile(r'(?<!\w)(?:[fh]\s*/\s*[fh]|m\s*/\s*[wf]\s*/\s*d|[fm]\s*/\s*[fm])\b', re.I)
PERSONAL_MAIL_DOMAINS = frozenset({'gmail.com', 'googlemail.com', 'outlook.com', 'hotmail.com', 'hotmail.fr',
                                'live.com', 'live.fr', 'yahoo.com', 'yahoo.fr', 'icloud.com', 'proton.me', 'protonmail.com'})


class ApplicationMatch(NamedTuple):
    application: Application | None
    ambiguous: bool = False


def company_identity(value):
    return re.sub(r' (?:sarl|sas|sasu|ltd|limited|inc|llc|gmbh|bv|sro)$', '', normalized(value))


def role_identity(value):
    value = REQUISITION.sub(' ', ROLE_QUALIFIER.sub(' ', value or ''))
    return re.sub(r'\bfullstack\b', 'full stack', normalized(value))


def contains(text, name):
    return bool(name) and f' {name} ' in text


def canonical(value):
    parsed = urlsplit(value or '')
    query = [(key, value) for key, value in parse_qsl(parsed.query)
             if not key.lower().startswith('utm_') and key.lower() not in ('trk', 'trackingid')]
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip('/'), urlencode(sorted(query)), ''))


def _has_reference(app: Application, evidence: MailEvidence) -> bool:
    reference = app.email_reference or ''
    gmail_ids = [value.lower() for value in GMAIL_REFERENCE.findall(reference)]
    internet_id = evidence.headers.get('message-id', '')
    return evidence.message_id.lower() in gmail_ids or bool(internet_id and internet_id in reference.splitlines())


def _compatible_vacancy(app: Application, evidence: MailEvidence) -> bool:
    # Recruitment boards can group unrelated vacancies into one Gmail thread.
    return (not evidence.details.company or company_identity(app.company) == company_identity(evidence.details.company)) and (
        not evidence.details.job_title or role_identity(app.job_title) == role_identity(evidence.details.job_title))


def _employer_and_vacancy(records, evidence):
    subject = evidence.headers.get('subject', '')
    display_name, _ = parseaddr(evidence.headers.get('from', ''))
    subject_company = f' {normalized(subject)} '
    sender_name = f' {normalized(display_name)} '
    sender_labels = evidence.sender.rpartition('@')[2].split('.')[:-1]
    current_company = f' {normalized(evidence.current_text)} '
    current_role = f" {role_identity(subject + ' ' + evidence.current_text)} "
    named_company = company_identity(evidence.details.company)
    named_role = role_identity(evidence.details.job_title)
    references = {value.casefold() for value in REQUISITION.findall(subject + ' ' + evidence.current_text)}
    by_reference, by_role = [], []
    for app in records:
        company = company_identity(app.company)
        if not company or (named_company and company != named_company):
            continue
        sender_support = company.replace(' ', '') in sender_labels or contains(sender_name, company)
        if not (named_company or sender_support or contains(subject_company, company) or contains(current_company, company)):
            continue
        if references.intersection(value.casefold() for value in REQUISITION.findall(app.job_url or '')):
            by_reference.append(app)
        role = role_identity(app.job_title)
        if named_role:
            if role == named_role:
                by_role.append(app)
        elif len(role) >= 4 and contains(current_role, role):
            by_role.append(app)
    return by_reference or by_role


def _recipient_and_vacancy(session, records, evidence):
    """A reply can come from a colleague of the original hiring contact."""
    sender = evidence.sender
    if not sender:
        return []
    domain = sender.rpartition('@')[2]
    role_text = f" {role_identity(evidence.headers.get('subject', '') + ' ' + evidence.current_text)} "
    addresses = {app.id: {(app.contact_email or '').casefold()} for app in records}
    for application_id, address in session.execute(select(FollowUp.application_id, FollowUp.recipient_email).where(
            FollowUp.recipient_email.is_not(None))):
        if application_id in addresses:
            addresses[application_id].add(address.casefold())
    # A sender alone cannot select a vacancy. Require the exact role as well,
    # and never treat a shared personal email provider as an employer identity.
    return [app for app in records if _compatible_vacancy(app, evidence) and len(role_identity(app.job_title)) >= 4
            and contains(role_text, role_identity(app.job_title))
            and any(address == sender or (domain not in PERSONAL_MAIL_DOMAINS
                    and address.rpartition('@')[2] == domain) for address in addresses[app.id] if address)]


def match_correspondence(session, evidence):
    """Names retrieve related history; they alone never authorize an outcome."""
    content = f" {normalized(evidence.headers.get('subject', '') + ' ' + evidence.current_text)} "
    role_text = f" {role_identity(evidence.headers.get('subject', '') + ' ' + evidence.current_text)} "
    records = list(session.scalars(select(Application).where(Application.deleted_at.is_(None))))
    records = [app for app in records if _compatible_vacancy(app, evidence)]
    companies = [app for app in records if contains(content, company_identity(app.company))]
    roles = [app for app in records if len(role_identity(app.job_title)) >= 4
             and contains(role_text, role_identity(app.job_title))]
    candidates = ([app for app in companies if app in roles] or companies) if companies else roles
    return ApplicationMatch(candidates[0]) if len(candidates) == 1 else ApplicationMatch(None, bool(candidates))


def match_application(session: Session, account: str, evidence: MailEvidence, *, not_before=None) -> ApplicationMatch:
    if evidence.details.kind == 'JOB_ALERT':
        return ApplicationMatch(None)
    query = select(Application)
    if not_before is not None:
        # Out-of-scope history must not block a new application for the same
        # employer/role. Tombstones inside the current scope still prevent revival.
        query = query.where(Application.date_applied >= not_before)
    records = list(session.scalars(query))
    candidates = [app for app in records if _has_reference(app, evidence)]
    if not candidates and evidence.thread_id:
        prior = set(session.scalars(select(MailImportReceipt.application_id).where(
            MailImportReceipt.account == account, MailImportReceipt.thread_id == evidence.thread_id,
            MailImportReceipt.application_id.is_not(None), MailImportReceipt.state != 'IGNORED')))
        candidates = [app for app in records if app.id in prior and _compatible_vacancy(app, evidence)]
    vacancy_evidence = evidence.actionable or evidence.details.kind == 'APPLICATION_UPDATE'
    if not candidates and vacancy_evidence and evidence.posting.get('job_url'):
        posting = canonical(evidence.posting['job_url'])
        candidates = [app for app in records if app.job_url and canonical(app.job_url) == posting]
    if not candidates and evidence.details.company and evidence.details.job_title:
        candidates = [app for app in records if _compatible_vacancy(app, evidence)]
    if not candidates and vacancy_evidence:
        candidates = _employer_and_vacancy(records, evidence)
    if not candidates and vacancy_evidence:
        candidates = _recipient_and_vacancy(session, records, evidence)

    # A weaker match must never break a tie between stronger candidates.
    # Keep tombstones as matches so a later confirmation cannot recreate them.
    active = [app for app in candidates if not app.deleted_at]
    candidates = active or candidates
    if len(candidates) != 1:
        return ApplicationMatch(None, ambiguous=bool(candidates))
    return ApplicationMatch(candidates[0])
