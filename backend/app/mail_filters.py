"""Exact sender rules for tracker Gmail searches and review lists."""
from email.utils import parseaddr
import re

from sqlalchemy import or_, select

from app.models import MailImportReceipt, MailSenderFilter

DEFAULT_PUBLICITY = frozenset({'donotreply@match.indeed.com'})
MAX_CUSTOM_FILTERS = 40
_ADDRESS = re.compile(r'[a-z0-9._+%-]{1,64}@[a-z0-9-]+(?:\.[a-z0-9-]+)+', re.ASCII)


def sender_address(header):
    address = parseaddr(header or '')[1].lower()
    # Only use a single exact address made of safe Gmail search characters.
    return address if len(address) <= 254 and _ADDRESS.fullmatch(address) else ''


def saved_filters(session, account):
    return {rule.sender: rule for rule in session.scalars(
        select(MailSenderFilter).where(MailSenderFilter.account == account).order_by(MailSenderFilter.sender))}


def publicity_senders(rules):
    return sorted((DEFAULT_PUBLICITY - rules.keys()) |
                  {address for address, rule in rules.items() if rule.kind == 'publicity'})


def ignored_senders(rules):
    return sorted(address for address, rule in rules.items() if rule.kind == 'ignore')


def review_query(account, publicity, *, ignored=(), show_publicity=False):
    sender = MailImportReceipt.sender
    condition = (sender.in_(publicity) if show_publicity
                 else or_(sender.is_(None), sender.not_in((*publicity, *ignored))))
    return select(MailImportReceipt).where(
        MailImportReceipt.account == account, MailImportReceipt.state == 'REVIEW', condition)
