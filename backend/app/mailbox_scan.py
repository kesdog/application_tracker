"""One bounded Gmail scan, independent of job scheduling and Drive synchronization."""
from datetime import date, datetime, timezone
from typing import NamedTuple

from sqlalchemy import or_, select, text, update
from sqlalchemy.orm import Session

from app.google_connection import GoogleConnectionError
from app.followup_templates import current_settings
from app.mail_filters import ignored_senders, publicity_senders, saved_filters
from app.mailbox_evidence import MAIL_CLASSIFIER_VERSION, MailEvidence, account_key, mail_boundary_timestamp, months_before, read_evidence
from app.mailbox_import import reconcile_evidence
from app.mailbox_search import related_queries
from app.mailbox_sent import reconcile_sent, sent_receipt_handled
from app.models import MailImportReceipt, MailSenderFilter, MailSyncBoundary, MailSyncScope, utc_now

READ_ATTEMPTS = 4
MAX_RETRY_DELAY = 60
CHECKPOINT_OVERLAP = 300
QUERY_VERSION = 4


class ScanWindow(NamedTuple):
    after: int | None
    before: int


class GmailScan:
    def __init__(self, *, engine, settings, mail, connection_status, email, mail_limit, closed, clock, progress):
        self.engine, self.settings, self.mail = engine, settings, mail
        self.connection_status, self.email = connection_status, email
        self.account = account_key(email)
        self.mail_limit, self.closed, self.clock, self.progress = mail_limit, closed, clock, progress
        self.checked = 0
        self.created_ids: set[str] = set()
        self.updated_ids: set[str] = set()
        self.pending_matches: dict[str, MailEvidence] = {}

    def check_account(self):
        connection = self.connection_status()
        if connection.get('email') != self.email or not connection['capabilities'].get('gmail_read'):
            raise GoogleConnectionError('The Google account or Gmail permission changed. Reconnect and sync again.')

    def read(self, operation, *args, **kwargs):
        # Retry only provider reads. A database or mailbox write must never be
        # blindly repeated after an uncertain result.
        for attempt in range(READ_ATTEMPTS):
            self.check_account()
            try:
                result = operation(*args, **kwargs)
            except GoogleConnectionError as exc:
                if exc.kind != 'rate_limit' or attempt == READ_ATTEMPTS - 1:
                    raise
                delay = exc.retry_after if exc.retry_after is not None else 5 * 2 ** attempt
                if delay > MAX_RETRY_DELAY:
                    raise
                if self.closed.wait(max(1, delay)):
                    raise GoogleConnectionError('Gmail import stopped. Completed changes are saved.', kind='unavailable') from None
            else:
                self.check_account()
                return result

    def load_windows(self) -> tuple[ScanWindow, ScanWindow]:
        with Session(self.engine) as session:
            boundary = session.get(MailSyncBoundary, self.account)
            checked_through = boundary.checked_through if boundary else None
            older_query = boundary is not None and boundary.query_version < QUERY_VERSION
            scope = session.get(MailSyncScope, self.account)
            # Apply the absolute boundary to legacy accounts too. Gmail's after
            # operator is exclusive, so include the boundary's first second.
            general = current_settings(session, self.settings)
            self.application_not_before = date.fromisoformat(general['mail_sync_not_before'])
            floor = mail_boundary_timestamp(general)
            initial_after = max(scope.scan_after if scope else 0, floor)
        # Freeze the upper cutoff once. The overlap tolerates indexing delays;
        # receipts prevent repeat writes and the initial lower bound stays fixed.
        before = max(int(self.clock()), checked_through or 0)
        after = max(initial_after or 0, checked_through - CHECKPOINT_OVERLAP) if checked_through is not None else initial_after
        if after == floor:
            after -= 1
        recent_after = max(initial_after, months_before(before, 3, general['timezone'])) - 1
        # Expanded company/role retrieval must catch up inside the saved scope,
        # rather than advancing past messages the former keyword query missed.
        self.expanded_search = older_query
        if older_query:
            after = min(after, initial_after - 1 if scope else recent_after)
        return ScanWindow(after, before), ScanWindow(recent_after, before)

    def receipt_state(self, message_id: str) -> str | None:
        with Session(self.engine) as session:
            return session.scalar(select(MailImportReceipt.state).where(
                MailImportReceipt.account == self.account, MailImportReceipt.message_id == message_id))

    def process(self, message_id: str, evidence: MailEvidence, *, publicity=False, message=None):
        self.check_account()
        if message and 'SENT' in message.get('labels', []) and evidence.sender == self.email.casefold():
            application_id = reconcile_sent(self.engine, self.account, message, mailbox_email=self.email,
                                             not_before=self.application_not_before)
            if application_id:
                self.updated_ids.add(application_id)
                self.progress(updated=len(self.updated_ids - self.created_ids))
            return
        result = reconcile_evidence(self.engine, self.settings, self.account, evidence,
                                    mailbox_email=self.email, publicity=publicity)
        if result.application_id is not None:
            if result.created:
                self.created_ids.add(result.application_id)
            if result.changed:
                self.updated_ids.add(result.application_id)
        # An application created and then updated in this run counts only as new.
        self.progress(created=len(self.created_ids), updated=len(self.updated_ids - self.created_ids))
        if not publicity and result.application_id is None and evidence.actionable:
            self.pending_matches.setdefault(message_id, evidence)

    def counted(self):
        self.checked += 1
        self.progress(checked=self.checked)

    def scan_pages(self, window: ScanWindow, publicity, ignored, *, senders=(), fallback=False) -> bool:
        """Return true only when the limit leaves an actual unprocessed message."""
        token, seen_tokens = None, set()
        while not self.closed.is_set():
            page = self.read(self.mail.application_messages, token, after=window.after, before=window.before,
                             include_senders=senders, exclude_senders=ignored if fallback else tuple(sorted((*publicity, *ignored))),
                             publicity=fallback)
            for message in page.get('messages', []):
                if self.closed.is_set():
                    return False
                message_id = message['id']
                if self.receipt_state(message_id) is not None:
                    continue
                # Checking for another message first lets an exact-size final
                # batch complete rather than reporting an unnecessary cap.
                if self.checked >= self.mail_limit:
                    return True
                message = self.read(self.mail.application_message, message_id)
                evidence = read_evidence(message)
                # Gmail sender search supplies candidates. Confirm the actual
                # From address before a saved rule can give a message priority.
                if evidence.sender not in ignored and (not senders or evidence.sender in senders):
                    self.process(message_id, evidence, publicity=evidence.sender in publicity, message=message)
                self.counted()
            token = page.get('nextPageToken')
            if not token:
                return False
            if token in seen_tokens:
                raise GoogleConnectionError('Gmail pagination did not advance. Saved imports are retained; try again.')
            seen_tokens.add(token)
        return False

    def scan_related(self, window, excluded):
        """Search received and sent mail by names without imposing job keywords."""
        search = getattr(self.mail, 'related_messages', None)
        if search is None:
            return False
        with Session(self.engine) as session:
            queries = list(related_queries(session))
        for query in queries:
            token, seen = None, set()
            while not self.closed.is_set():
                page = self.read(search, query, token, after=window.after, before=window.before,
                                 exclude_senders=excluded)
                for item in page.get('messages', []):
                    if self.closed.is_set():
                        return False
                    message_id = item['id']
                    with Session(self.engine) as session:
                        receipt = session.get(MailImportReceipt, (self.account, message_id))
                        retry_sent = (receipt is not None and receipt.sender == self.email.casefold()
                                      and not sent_receipt_handled(receipt))
                        if receipt is not None and not retry_sent:
                            continue
                    if self.checked >= self.mail_limit:
                        return True
                    message = self.read(self.mail.application_message, message_id)
                    evidence = read_evidence(message)
                    if evidence.sender not in excluded:
                        self.process(message_id, evidence, message=message)
                    self.counted()
                token = page.get('nextPageToken')
                if not token:
                    break
                if token in seen:
                    raise GoogleConnectionError('Gmail pagination did not advance. Saved imports are retained; try again.')
                seen.add(token)
        return False

    def classify_legacy_reviews(self, recent: ScanWindow) -> bool:
        """Read only From for pending reviews saved before senders were stored."""
        earliest = datetime.fromtimestamp(recent.after + 1, timezone.utc).replace(tzinfo=None)
        latest = datetime.fromtimestamp(recent.before, timezone.utc).replace(tzinfo=None)
        with Session(self.engine) as session:
            pending = list(session.scalars(select(MailImportReceipt.message_id).where(
                MailImportReceipt.account == self.account, MailImportReceipt.state == 'REVIEW',
                MailImportReceipt.sender.is_(None), MailImportReceipt.message_at >= earliest,
                MailImportReceipt.message_at <= latest,
            ).order_by(MailImportReceipt.message_at.desc(), MailImportReceipt.message_id)
              .limit(self.mail_limit - self.checked + 1)))
        for message_id in pending:
            if self.closed.is_set():
                return False
            if self.checked >= self.mail_limit:
                return True
            try:
                sender = self.read(self.mail.application_sender, message_id)
            except GoogleConnectionError as exc:
                if exc.kind != 'missing':
                    raise
                sender = ''
            self.check_account()
            with Session(self.engine) as session:
                session.execute(update(MailImportReceipt).where(
                    MailImportReceipt.account == self.account, MailImportReceipt.message_id == message_id,
                    MailImportReceipt.sender.is_(None)).values(sender=sender))
                session.commit()
            self.counted()
        return False

    def recheck_reviews(self, recent: ScanWindow, excluded) -> bool:
        """Reconsider recent unresolved mail once per classifier version."""
        earliest = datetime.fromtimestamp(recent.after + 1, timezone.utc).replace(tzinfo=None)
        latest = datetime.fromtimestamp(recent.before, timezone.utc).replace(tzinfo=None)
        receipt = MailImportReceipt
        with Session(self.engine) as session:
            pending = list(session.scalars(select(receipt.message_id).where(
                receipt.account == self.account, receipt.state == 'REVIEW',
                receipt.scanner_version < MAIL_CLASSIFIER_VERSION, receipt.message_at >= earliest,
                receipt.message_at <= latest, or_(receipt.sender.is_(None), receipt.sender.not_in(excluded)),
            ).order_by(receipt.message_at.desc(), receipt.message_id).limit(self.mail_limit - self.checked + 1)))
        for message_id in pending:
            if self.closed.is_set():
                return False
            if self.checked >= self.mail_limit:
                return True
            try:
                message = self.read(self.mail.application_message, message_id)
            except GoogleConnectionError as exc:
                if exc.kind != 'missing':
                    raise
                with Session(self.engine) as session:
                    session.execute(update(receipt).where(
                        receipt.account == self.account, receipt.message_id == message_id, receipt.state == 'REVIEW',
                    ).values(scanner_version=MAIL_CLASSIFIER_VERSION))
                    session.commit()
            else:
                self.process(message_id, read_evidence(message), message=message)
            self.counted()
        return False

    def scan_priority(self, priority, window, recent, publicity, ignored) -> bool:
        if not priority:
            return False
        catch_up = [rule for rule in priority if not rule.backfill_done]
        capped = self.scan_pages(recent if catch_up else window, publicity, ignored,
                                 senders=tuple(rule.sender for rule in priority))
        if catch_up and not capped and not self.closed.is_set():
            self.check_account()
            with Session(self.engine) as session:
                for rule in catch_up:
                    session.execute(update(MailSenderFilter).where(
                        MailSenderFilter.account == self.account, MailSenderFilter.sender == rule.sender,
                        MailSenderFilter.updated_at == rule.updated_at).values(backfill_done=True))
                session.commit()
        return capped

    def rematch_pending(self):
        if not (self.created_ids or self.updated_ids):
            return
        # A later confirmation may identify an earlier reply. Reuse parsed
        # evidence from this run; neither Gmail reads nor the allowance repeat.
        for message_id, evidence in tuple(self.pending_matches.items()):
            if self.closed.is_set():
                return
            if self.receipt_state(message_id) == 'REVIEW':
                self.process(message_id, evidence)

    def save_checkpoint(self, before: int):
        with Session(self.engine) as session:
            session.execute(text('BEGIN IMMEDIATE'))
            boundary = session.get(MailSyncBoundary, self.account)
            if boundary is None:
                boundary = MailSyncBoundary(account=self.account, checked_through=before)
            else:
                boundary.checked_through = max(boundary.checked_through, before)
            boundary.query_version = max(boundary.query_version or 0, QUERY_VERSION)
            boundary.updated_at = utc_now()
            session.add(boundary)
            session.commit()

    def scan_sent(self, recent):
        # Recheck the bounded recent window independently of the incoming-mail
        # checkpoint, including sends the old importer explicitly ignored.
        search = getattr(self.mail, 'sent_followup_messages', None)
        if search is None:
            return False
        token, seen = None, set()
        while not self.closed.is_set():
            page = self.read(search, token, after=recent.after, before=recent.before)
            for value in page.get('messages', []):
                if self.closed.is_set():
                    return False
                with Session(self.engine) as session:
                    receipt = session.get(MailImportReceipt, (self.account, value['id']))
                    handled = sent_receipt_handled(receipt)
                if handled:
                    continue
                if self.checked >= self.mail_limit:
                    return True
                message = self.read(self.mail.application_message, value['id'])
                self.check_account()
                application_id = reconcile_sent(self.engine, self.account, message, mailbox_email=self.email,
                                                not_before=self.application_not_before)
                if application_id:
                    self.updated_ids.add(application_id)
                    self.progress(updated=len(self.updated_ids - self.created_ids))
                self.counted()
            token = page.get('nextPageToken')
            if not token:
                return False
            if token in seen:
                raise GoogleConnectionError('Gmail pagination did not advance. Saved imports are retained; try again.')
            seen.add(token)
        return False

    def run(self, *, include_publicity=False):
        window, recent = self.load_windows()
        with Session(self.engine) as session:
            rules = saved_filters(session, self.account)
        publicity = tuple(publicity_senders(rules))
        ignored = tuple(ignored_senders(rules))
        priority = [rule for rule in rules.values() if rule.kind == 'priority']
        self.progress(gmail='RUNNING')
        capped = (self.scan_sent(recent)
                  or self.scan_priority(priority, window, recent, publicity, ignored)
                  or self.scan_pages(window, publicity, ignored)
                  or self.scan_related(window, (*publicity, *ignored))
                  or self.classify_legacy_reviews(window if self.expanded_search else recent)
                  or self.recheck_reviews(window if self.expanded_search else recent, (*publicity, *ignored)))
        if include_publicity and publicity and not capped and not self.closed.is_set():
            capped = self.scan_pages(recent, publicity, ignored, senders=publicity, fallback=True)
        self.rematch_pending()
        if self.closed.is_set():
            return
        self.check_account()
        if capped:
            # Saved receipts survive the cap, but advancing the checkpoint here
            # would skip the unfinished part of the scan on its next run.
            self.progress(gmail='LIMIT_REACHED', limit_reached=True)
            return
        self.save_checkpoint(window.before)
        self.progress(gmail='COMPLETED')
