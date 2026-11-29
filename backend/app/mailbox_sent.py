"""Reconcile confirmed outgoing follow-ups without sending or changing application outcomes."""
import re
from email.utils import getaddresses

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.activity import record_audit, record_event
from app.followup_templates import remember_message
from app.mailbox_evidence import MAIL_CLASSIFIER_VERSION, mail_reference, read_evidence
from app.mailbox_matching import ApplicationMatch, GMAIL_REFERENCE, company_identity, contains, role_identity, match_correspondence
from app.mail_scanners.languages import normalized
from app.models import (ActorType, Application, FollowUp, FollowUpChannel, FollowUpStatus,
                        InvalidationEvent, MailDraftOperation, MailImportReceipt, TimelineEvent)

SUBJECT_TERMS = '{subject:suivi subject:relance subject:"follow-up" subject:"follow up"}'
FOLLOWUP_BODY = re.compile(
    r'following up|follow[ -]?up|(?:receipt|received).{0,30}application|'
    r'confirming.{0,30}receipt|(?:concernant|suite de|revenir.{0,20}) ma candidature|'
    r'(?:je reviens|je vous relance|je vous recontacte).{0,60}ma candidature|'
    r'checking in.{0,50}(?:application|position)|'
    r'(?:update|news).{0,40}application', re.I)
APPLICATION_CONTEXT = re.compile(r'\b(?:candidature|application|apprentice\w*|alternance|recruit\w*|poste|position)\b', re.I)
GENERIC_COMPANIES = {'indeed', 'linkedin', 'you', 'alternance', 'iscod'}
AUTO_SENT_REASONS = {'Sent from the connected mailbox.', 'Sent message is not a follow-up.'}
SENT_REVIEW_REASONS = {'Confirmed sent follow-up. Choose the correct application.',
                       'Sent correspondence found. Choose the correct application.'}


def sent_receipt_handled(receipt):
    if receipt is None:
        return False
    if receipt.state == 'FOLLOWUP_SENT':
        return True
    if receipt.state == 'SENT_LINKED':
        return receipt.scanner_version >= MAIL_CLASSIFIER_VERSION
    if receipt.state == 'IGNORED':
        return receipt.reason not in AUTO_SENT_REASONS or receipt.scanner_version >= MAIL_CLASSIFIER_VERSION
    return (receipt.state == 'REVIEW' and receipt.reason in SENT_REVIEW_REASONS
            and receipt.scanner_version >= MAIL_CLASSIFIER_VERSION)


def recipients(evidence):
    headers = [evidence.headers[name] for name in ('to', 'cc', 'bcc') if evidence.headers.get(name)]
    return {address.casefold() for _, address in getaddresses(headers)
            if '@' in address and address.casefold() != evidence.sender}


def is_sent_followup(message, evidence, mailbox_email):
    labels = set(message.get('labels', []))
    # A From address or a draft receipt alone never proves a send. Replied-to
    # subjects also need fresh follow-up intent outside the quoted conversation.
    return bool('SENT' in labels and not labels.intersection({'DRAFT', 'TRASH', 'SPAM'})
                and evidence.sender == (mailbox_email or '').casefold()
                and evidence.message_at and recipients(evidence)
                and APPLICATION_CONTEXT.search(evidence.headers.get('subject', '') + ' ' + evidence.current_text)
                and FOLLOWUP_BODY.search(' '.join(evidence.current_text.split())))


def _one(candidates):
    return ApplicationMatch(candidates[0]) if len(candidates) == 1 else ApplicationMatch(None, bool(candidates))


def _message_body(value):
    # HTML can put punctuation in its own text node. Keep the original stored
    # body, but ignore rendering-only spaces when matching an existing send.
    return re.sub(r'\s+([,.;:!?])', r'\1', ' '.join(value.split()))


def match_sent_application(session, account, evidence):
    """Prefer mailbox draft/thread identity; require employer support for text matches."""
    addresses = recipients(evidence)
    query = select(Application).where(
        Application.deleted_at.is_(None), Application.date_applied <= evidence.message_at.date())
    apps = list(session.scalars(query))
    by_id = {app.id: app for app in apps}
    direct = [app for app in apps if evidence.message_id.casefold() in
              {value.casefold() for value in GMAIL_REFERENCE.findall(app.email_reference or '')}]
    if direct:
        return _one(direct)
    draft_ids = {operation.application_id for operation in session.scalars(select(MailDraftOperation))
                 if any((operation.result or {}).get('message_reference', '').endswith('/' + identity)
                        for identity in (evidence.message_id, evidence.thread_id) if identity)}
    if draft_ids:
        return _one([by_id[key] for key in draft_ids if key in by_id])
    prior_ids = set(session.scalars(select(MailImportReceipt.application_id).where(
        MailImportReceipt.account == account, MailImportReceipt.thread_id == evidence.thread_id,
        MailImportReceipt.application_id.is_not(None), MailImportReceipt.state != 'IGNORED')))
    content = ' ' + normalized(evidence.headers.get('subject', '') + ' ' + evidence.current_text) + ' '
    role_text = ' ' + role_identity(evidence.headers.get('subject', '') + ' ' + evidence.current_text) + ' '
    known_ids = set(session.scalars(select(FollowUp.application_id).where(
        func.lower(FollowUp.recipient_email).in_(addresses))))
    known_ids.update(app.id for app in apps if (app.contact_email or '').casefold() in addresses)
    candidates = [app for app in apps if app.id in prior_ids]
    if not candidates:
        candidates = [app for app in apps if app.id in known_ids]
    if not candidates:
        domains = {normalized(value).replace(' ', '') for address in addresses
                   for value in (address.split('@')[1], address.split('@')[1].split('.')[0])}
        for app in apps:
            company = company_identity(app.company)
            if company in GENERIC_COMPANIES or len(company) < 3:
                continue
            if company.replace(' ', '') in domains or (len(company) >= 4 and contains(content, company)):
                candidates.append(app)
    if len(candidates) > 1:
        # Shared inboxes and threads can cover multiple vacancies. An exact
        # role/reference narrows them; a weak similarity never breaks a tie.
        exact = [app for app in candidates if contains(role_text, role_identity(app.job_title))]
        references = [app for app in candidates if any(
            contains(content, value) for value in re.findall(r'\b\d{5,}\b', app.job_url or ''))]
        candidates = references or exact or candidates
    return _one(candidates)


def _link_sent_correspondence(engine, account, evidence, mailbox_email):
    """Keep ordinary replies in history without treating them as follow-ups."""
    with Session(engine) as session:
        session.execute(text('BEGIN IMMEDIATE'))
        receipt = session.get(MailImportReceipt, (account, evidence.message_id))
        if sent_receipt_handled(receipt):
            return None
        match = match_sent_application(session, account, evidence)
        if not match.application and not match.ambiguous:
            match = match_correspondence(session, evidence)
        app = match.application
        receipt = receipt or MailImportReceipt(account=account, message_id=evidence.message_id)
        receipt.thread_id, receipt.sender = evidence.thread_id, evidence.sender
        receipt.subject, receipt.message_at = evidence.headers.get('subject', '')[:500], evidence.message_at
        receipt.scanner_version, receipt.lifecycle_applied = MAIL_CLASSIFIER_VERSION, False
        receipt.state, receipt.reason = 'REVIEW', 'Sent correspondence found. Choose the correct application.'
        changed = False
        if app and app.date_applied <= evidence.message_at.date():
            receipt.application_id, receipt.state, receipt.reason = app.id, 'SENT_LINKED', ''
            exists = session.scalar(select(TimelineEvent.id).where(TimelineEvent.application_id == app.id,
                TimelineEvent.event_metadata['gmail_message_id'].as_string() == evidence.message_id))
            if not exists:
                source = mail_reference(evidence.message_id, mailbox_email)
                record_event(session, app.id, 'MANUAL', ('Sent email: ' + receipt.subject + ' ' + source)[:500],
                    actor_type=ActorType.SYSTEM, actor_reference='gmail-sync', occurred_at=evidence.message_at,
                    metadata={'gmail_message_id': evidence.message_id, 'gmail_thread_id': evidence.thread_id,
                              'direction': 'SENT', 'source_url': source})
                session.add(InvalidationEvent(topic='application.updated', application_id=app.id))
                changed = True
        session.add(receipt)
        session.commit()
        return app.id if app and changed else None


def reconcile_sent(engine, account, message, *, mailbox_email, not_before=None):
    """Persist one real send and its receipt atomically, including legacy ignored mail."""
    evidence = read_evidence(message)
    if (not evidence.message_at or evidence.sender != (mailbox_email or '').casefold()
            or 'SENT' not in message.get('labels', [])
            or set(message.get('labels', [])).intersection({'DRAFT', 'SPAM', 'TRASH'})
            or not_before and evidence.email_on < not_before):
        return None
    if not is_sent_followup(message, evidence, mailbox_email):
        return _link_sent_correspondence(engine, account, evidence, mailbox_email)
    with Session(engine) as session:
        session.info['sync_actor'] = ActorType.SYSTEM.value
        session.execute(text('BEGIN IMMEDIATE'))
        receipt = session.get(MailImportReceipt, (account, evidence.message_id))
        if sent_receipt_handled(receipt):
            return None
        match = match_sent_application(session, account, evidence)
        if match.application is None:
            # Keep unresolved sends reviewable for explicit application linking.
            if receipt is None or receipt.state in ('IGNORED', 'REVIEW'):
                receipt = receipt or MailImportReceipt(account=account, message_id=evidence.message_id)
                receipt.thread_id, receipt.sender = evidence.thread_id, evidence.sender
                receipt.subject, receipt.message_at = evidence.headers.get('subject', '')[:500], evidence.message_at
                receipt.state, receipt.reason = 'REVIEW', 'Confirmed sent follow-up. Choose the correct application.'
                receipt.scanner_version = MAIL_CLASSIFIER_VERSION
                session.add(receipt)
                session.commit()
            return None
        app = match.application
        addresses = recipients(evidence)
        primary = {address.casefold() for _, address in getaddresses([evidence.headers.get('to', '')])
                   if address.casefold() in addresses}
        recipient = sorted(primary or addresses)[0]
        subject, body = evidence.headers.get('subject', ''), evidence.current_text
        existing = list(session.scalars(select(FollowUp).where(FollowUp.application_id == app.id)))
        bindings = {}
        for event in session.scalars(select(TimelineEvent).where(TimelineEvent.application_id == app.id)):
            metadata = event.event_metadata
            if metadata.get('followup_id') and metadata.get('gmail_message_id'):
                bindings.setdefault(metadata['followup_id'], set()).add(metadata['gmail_message_id'])
        eligible = [item for item in existing if item.channel != FollowUpChannel.PHONE
                    and not (bindings.get(item.id, set()) - {evidence.message_id})]
        same = [item for item in eligible
                if item.subject.strip() == subject.strip() and _message_body(item.body) == _message_body(body)
                and (item.recipient_email or '').casefold() in addresses]
        sent = [item for item in same if item.status == FollowUpStatus.SENT and item.sent_at == evidence.message_at]
        known = [item for item in eligible if evidence.message_id in bindings.get(item.id, set())]
        # Manually recorded sends may predate Gmail receipts. Their verified
        # timestamp, recipient and subject identify the existing history entry.
        manual = [item for item in eligible if item.status == FollowUpStatus.SENT and not bindings.get(item.id)
                  and item.sent_at == evidence.message_at and item.subject.strip() == subject.strip()
                  and (item.recipient_email or '').casefold() in addresses]
        prepared = [item for item in same if item.status != FollowUpStatus.SENT and not item.archived_at]
        item = (known[0] if len(known) == 1 else sent[0] if len(sent) == 1 else manual[0] if len(manual) == 1
                else prepared[0] if len(prepared) == 1 else None)
        created = item is None
        if created:
            # Historical imports never schedule extra reminders or replace a
            # newer edited draft. Existing application outcomes remain intact.
            item = FollowUp(application_id=app.id, sequence_number=max((x.sequence_number for x in existing), default=0) + 1,
                            due_at=evidence.message_at, subject=subject, body=body, recipient_email=recipient,
                            recipient_source_url=mail_reference(evidence.message_id, mailbox_email),
                            is_automatic=False, message_language='fr' if re.search(r'\b(?:suivi|relance)\b', subject, re.I) else 'en')
            session.add(item)
        else:
            recipient = item.recipient_email
        previous = {'status': item.status, 'sent_at': item.sent_at} if not created else None
        changed = created or item.status != FollowUpStatus.SENT
        item.status, item.sent_at = FollowUpStatus.SENT, evidence.message_at
        if changed and not created:
            item.revision += 1
        session.flush()
        if changed:
            remember_message(session, item, activated=True)
            record_event(session, app.id, 'FOLLOWUP_SENT', f'Follow-up #{item.sequence_number} confirmed sent in Gmail',
                         actor_type=ActorType.SYSTEM, actor_reference='gmail-sync', occurred_at=evidence.message_at,
                         metadata={'followup_id': item.id, 'gmail_message_id': evidence.message_id,
                                   'gmail_thread_id': evidence.thread_id, 'recipients': sorted(recipients(evidence)),
                                   'source_url': mail_reference(evidence.message_id, mailbox_email)})
            record_audit(session, app.id, 'FOLLOWUP', item.id, 'CREATE' if created else 'UPDATE',
                         previous=previous, new={'status': item.status, 'sent_at': item.sent_at,
                         'subject': item.subject, 'body': item.body, 'recipient_email': recipient},
                         actor_type=ActorType.SYSTEM, actor_reference='gmail-sync')
            session.add_all([InvalidationEvent(topic='followup.updated', application_id=app.id),
                             InvalidationEvent(topic='application.updated', application_id=app.id)])
        elif evidence.message_id not in bindings.get(item.id, set()):
            source_event = session.scalar(select(TimelineEvent).where(TimelineEvent.application_id == app.id,
                TimelineEvent.event_metadata['gmail_message_id'].as_string() == evidence.message_id))
            if source_event:
                source_event.event_metadata = {**source_event.event_metadata, 'followup_id': item.id}
            else:
                record_event(session, app.id, 'MANUAL', 'Existing sent follow-up verified in Gmail',
                    actor_type=ActorType.SYSTEM, actor_reference='gmail-sync', occurred_at=evidence.message_at,
                    metadata={'followup_id': item.id, 'gmail_message_id': evidence.message_id,
                              'gmail_thread_id': evidence.thread_id, 'source_url': mail_reference(evidence.message_id, mailbox_email)})
        receipt = receipt or MailImportReceipt(account=account, message_id=evidence.message_id)
        receipt.thread_id, receipt.sender, receipt.application_id = evidence.thread_id, evidence.sender, app.id
        receipt.subject, receipt.message_at = subject[:500], evidence.message_at
        receipt.state, receipt.reason = 'FOLLOWUP_SENT', ''
        receipt.scanner_version = MAIL_CLASSIFIER_VERSION
        session.add(receipt)
        session.commit()
        return app.id
