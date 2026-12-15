"""Persistent, explicit human decisions for ambiguous mailbox imports."""
import asyncio
from datetime import datetime
import re
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from bs4 import BeautifulSoup
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, text

from app import applications
from app.activity import record_audit, record_event
from app.google_connection import GoogleConnectionError
from app.job_sources import infer_job_source
from app.mail_filters import (
    DEFAULT_PUBLICITY, MAX_CUSTOM_FILTERS, ignored_senders, publicity_senders, review_query, saved_filters, sender_address,
)
from app.mailbox_evidence import account_key, mail_reference, read_evidence
from app.models import FollowUp, FollowUpStatus, MailImportReceipt, MailSenderFilter, utc_now
from app.schemas import ApplicationCreate, ApplicationRead, ApplicationUpdate


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['ignore', 'link', 'create']
    application_id: str | None = None
    expected_revision: int | None = Field(default=None, ge=1)
    application: ApplicationCreate | None = None
    employer_reply: bool = False
    followups: Literal['keep', 'pause', 'archive'] = 'keep'


class ReviewPosting(BaseModel):
    model_config = ConfigDict(extra='forbid')
    url: str = Field(min_length=1, max_length=2048)


class ReviewFilter(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['priority', 'publicity', 'ignore']


class IgnoreSender(BaseModel):
    model_config = ConfigDict(extra='forbid')
    sender: str = Field(min_length=1, max_length=254)


def identity(google):
    email = google.status().get('email')
    if not email:
        raise applications.InvalidApplication('Connect the matching Google account to review its imported emails.')
    return account_key(email), email


def review_item(receipt, email):
    return {'message_id': receipt.message_id, 'subject': receipt.subject, 'reason': receipt.reason,
            'application_id': receipt.application_id, 'message_at': receipt.message_at,
            'sender': receipt.sender or None, 'url': mail_reference(receipt.message_id, email)}


def review_page(session, google, page=1, page_size=20, *, show_publicity=False):
    account, email = identity(google)
    rules = saved_filters(session, account)
    query = review_query(account, publicity_senders(rules), ignored=ignored_senders(rules), show_publicity=show_publicity)
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    filters = [{'sender': sender, 'kind': rules[sender].kind if sender in rules else 'publicity',
                'built_in': sender not in rules} for sender in sorted(DEFAULT_PUBLICITY | rules.keys())]
    return {'total': total, 'page': page, 'page_size': page_size, 'filters': filters, 'items': [
        review_item(item, email)
        for item in session.scalars(query.order_by(MailImportReceipt.message_at.desc(), MailImportReceipt.message_id)
                                    .offset((page - 1) * page_size).limit(page_size))]}


def pending_receipt(session, account, message_id):
    receipt = session.get(MailImportReceipt, (account, message_id))
    if receipt is None:
        raise applications.ApplicationNotFound('Review email not found for this Google account')
    if receipt.state != 'REVIEW':
        raise applications.InvalidApplication('This email has already been reviewed. Refresh the review list.')
    return receipt


def set_sender_filter(session, google, mail, message_id, kind):
    account, _ = identity(google)
    sender = pending_receipt(session, account, message_id).sender
    session.rollback()
    if sender is None:
        # Legacy receipts need one metadata read. Never take an address from
        # editable form data, Reply-To, or the message body.
        try:
            sender = mail.application_sender(message_id)
        except GoogleConnectionError as exc:
            if exc.kind != 'missing':
                raise applications.InvalidApplication(str(exc)) from None
    if not sender:
        raise applications.InvalidApplication('This email does not have a usable sender address.')
    if identity(google)[0] != account:
        raise applications.InvalidApplication('The Google account changed. Reopen the email review.')
    session.execute(text('BEGIN IMMEDIATE'))
    receipt = pending_receipt(session, account, message_id)
    save_sender_rule(session, account, sender, kind)
    receipt.sender = sender
    session.commit()
    return {'sender': sender, 'kind': kind}


def ignore_sender_address(session, google, value):
    account, _ = identity(google)
    sender = value.strip().lower()
    if not sender or sender != sender_address(sender):
        raise applications.InvalidApplication('Enter one complete sender email address.')
    session.execute(text('BEGIN IMMEDIATE'))
    save_sender_rule(session, account, sender, 'ignore')
    session.commit()
    return {'sender': sender, 'kind': 'ignore'}


def save_sender_rule(session, account, sender, kind):
    rule = session.get(MailSenderFilter, (account, sender))
    if not rule and (kind != 'publicity' or sender not in DEFAULT_PUBLICITY):
        if len(saved_filters(session, account)) >= MAX_CUSTOM_FILTERS:
            raise applications.InvalidApplication('Remove a sender filter before adding another (40 maximum).')
        rule = MailSenderFilter(account=account, sender=sender, kind=kind)
        session.add(rule)
    elif rule and rule.kind != kind:
        if kind == 'publicity' and sender in DEFAULT_PUBLICITY:
            session.delete(rule)
        else:
            rule.kind, rule.backfill_done, rule.updated_at = kind, False, utc_now()


def remove_sender_filter(session, google, sender):
    account, _ = identity(google)
    session.execute(text('BEGIN IMMEDIATE'))
    rule = session.get(MailSenderFilter, (account, sender))
    if rule:
        session.delete(rule)
    session.commit()
    return {'sender': sender}


def public_posting_url(value):
    from webtoolbox.job_postings import canonical_job_url

    try:
        parts = urlsplit(canonical_job_url(value))
        if parts.port is not None or re.search(r'/(?:login|sign-?in|auth|candidate|candidates|applications|reset|unsubscribe|track)(?:/|$)', parts.path, re.I):
            return None
        query = parts.query if infer_job_source(parts.geturl()) == 'INDEED' and re.fullmatch(r'jk=[A-Za-z0-9]{8,32}', parts.query) else ''
        return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ''))
    except ValueError:
        return None


def email_fields(evidence, content):
    """Draft suggestions only. The automatic import rules remain stricter."""
    from webtoolbox.job_postings import is_specific_job_url

    details = evidence.details
    subject = evidence.headers.get('subject', '')
    company, title, applied_on = details.company, details.job_title, details.date_applied
    if not company:
        employer = re.search(r'(?:thank you for (?:applying|your application) at |we have received your application at |(?:merci pour|suite à) votre candidature chez )(.+?)\s*[.!🎉]*$', subject, re.I)
        company = employer[1].strip() if employer else None
    named_role = re.fullmatch(r'Your application at (.+?) to (.+)', subject, re.I)
    if named_role:
        company, title = company or named_role[1], title or named_role[2]
    if not title:
        role = re.search(r'candidature bien reçue pour (.+)$', subject, re.I)
        if not role:
            role = re.search(r"(?:received your application for the position of |candidature au poste de |candidature pour le poste suivant\s*:\s*|merci pour votre candidature pour le poste de(?:/d['’])?\s*)([^\r\n]+?)(?:\.(?=\s|$)|$)", evidence.current_text, re.I | re.M)
        if not role:
            role = re.search(r'(?:applying to our|apply for the) (.+?) position\b', ' '.join(evidence.current_text.split()), re.I)
        title = role[1].strip() if role else None
    freework = re.search(r"Votre candidature a bien été transmise à (.+?) le (\d{2}/\d{2}/\d{4})", ' '.join(evidence.current_text.split()), re.I)
    if freework:
        company = company or freework[1]
        title = title or re.sub(r'^Confirmation de votre candidature\s+', '', subject, flags=re.I).strip()
        try:
            applied_on = applied_on or datetime.strptime(freework[2], '%d/%m/%Y').date().isoformat()
        except ValueError:
            pass
    job_url = public_posting_url(details.posting.get('job_url') or '')
    if not job_url:
        soup = BeautifulSoup(content[:120000], 'html.parser')
        for quoted in soup.select('blockquote, .gmail_quote, .gmail_extra, .yahoo_quoted'):
            quoted.decompose()
        links = {url for a in soup.find_all('a', href=True, limit=100)
                 if (url := public_posting_url(str(a['href']))) and is_specific_job_url(url)}
        if len(links) == 1:
            job_url = links.pop()
    fields = {'company': company, 'job_title': title, 'intermediary': details.intermediary,
              'date_applied': applied_on, 'job_url': job_url,
              'source': infer_job_source(job_url) if job_url else 'FREEWORK' if freework else None}
    return {key: value.strip() for key, value in fields.items() if value and 0 < len(value.strip()) <= (2048 if key == 'job_url' else 300)}


def preview(session, google, mail, message_id):
    account, email = identity(google)
    receipt = pending_receipt(session, account, message_id)
    item = review_item(receipt, email)
    fields = {'email_reference': item['url']}
    received_on = receipt.message_at.date() if receipt.message_at else None
    warning = None
    try:
        message = mail.application_message(message_id)
        evidence = read_evidence(message)
        fields.update(email_fields(evidence, message.get('content', '')))
        received_on = evidence.email_on or received_on
    except (GoogleConnectionError, ValueError, KeyError, TypeError, AttributeError, ImportError):
        warning = 'Could not read this email from Gmail. Open the original and enter its details.'
    if identity(google)[0] != account:
        raise applications.InvalidApplication('The Google account changed. Reopen the email review.')
    if received_on:
        fields.setdefault('date_applied', received_on)
    return {'email': item, 'fields': fields, 'received_on': received_on, 'warning': warning}


async def posting_fields(url, settings):
    from webtoolbox import Settings as ToolboxSettings, WebToolbox

    public_url = public_posting_url(url)
    if not public_url:
        raise applications.InvalidApplication('Enter a public job posting URL.')
    web = WebToolbox(ToolboxSettings(cache_path=settings.app_data_dir / 'recipient-web-cache.sqlite3',
                                   request_timeout=5, allow_private_urls=False))
    try:
        page = await asyncio.wait_for(web.check_job_status(public_url, max_tokens=2500), timeout=9)
    except (TimeoutError, ValueError):
        raise applications.InvalidApplication('Could not read details from this public posting.') from None
    finally:
        await web.close(cancel_pending=True)
    has_evidence = (page.get('status') == 'LIVE' or page.get('reason') in {'job_schema_without_apply_link', 'expired_schema_date'}
                    or (page.get('reason') == 'explicit_closed_notice' and page.get('company')))
    if not page.get('title') or not has_evidence:
        raise applications.InvalidApplication('Could not read details from this public posting.')
    return {field: page[key] for field, key in (('job_title', 'title'), ('company', 'company'), ('location', 'location')) if page.get(key)}


def decide(session, google, settings, message_id, data):
    account, email = identity(google)
    session.execute(text('BEGIN IMMEDIATE'))
    receipt = pending_receipt(session, account, message_id)
    parent = None
    if data.action == 'ignore':
        receipt.state, receipt.reason = 'IGNORED', 'Dismissed after human review'
    else:
        if data.action == 'create':
            if data.application is None:
                raise applications.InvalidApplication('Provide the reviewed application details.')
            parent = applications.create_application(session, data.application, settings=settings, commit=False)
        else:
            parent = applications.get_application(session, data.application_id or '')
            if data.expected_revision != parent.revision:
                raise applications.ApplicationRevisionConflict(parent, {})
        reference = mail_reference(message_id, email)
        refs = (parent.email_reference or '').splitlines()
        changes = {}
        if reference not in refs:
            joined = '\n'.join([*refs, reference])
            if len(joined) > 2048:
                raise applications.InvalidApplication('This application has reached its email-reference limit. Review its existing references before linking another email.')
            changes['email_reference'] = joined
        if data.followups == 'pause':
            changes['followup_paused'] = True
        if changes:
            applications.update_application(session, parent.id, ApplicationUpdate(**changes, expected_revision=parent.revision), settings=settings, commit=False)
        if data.followups == 'archive':
            for item in session.scalars(select(FollowUp).where(FollowUp.application_id == parent.id,
                    FollowUp.status != FollowUpStatus.SENT, FollowUp.archived_at.is_(None))):
                item.archived_at = utc_now()
                item.revision += 1
                item.approved_revision = None
                record_audit(session, parent.id, 'FOLLOWUP', item.id, 'UPDATE', previous={'archived_at': None}, new={'archived_at': item.archived_at})
        if data.employer_reply:
            record_event(session, parent.id, 'EMPLOYER_REPLY_RECORDED', 'Employer reply confirmed during email review',
                         occurred_at=receipt.message_at, metadata={'gmail_message_id': message_id})
        record_event(session, parent.id, 'MAIL_REVIEWED', 'Email linked after human review', metadata={'gmail_message_id': message_id})
        receipt.state, receipt.application_id, receipt.reason = 'APPLIED', parent.id, ''
        # Linking a review item must use the same classification path as pasting
        # a reference, even if this message link was already on the application.
        from app.linked_mail import enqueue
        enqueue(session, parent, force=True)
    session.commit()
    result = {'state': receipt.state, 'application_id': receipt.application_id}
    if data.action == 'create' and parent is not None:
        result['application'] = ApplicationRead.model_validate(parent)
    return result
