"""Published contact suggestions remain user-selected, with their provenance."""
from sqlalchemy import select
from sqlalchemy.orm import load_only
from urllib.parse import urlsplit

from app.models import Application, FollowUp, RecipientCandidate


def contact_suggestions(session):
    result = []
    candidates = session.execute(select(RecipientCandidate, Application).join(Application,
        RecipientCandidate.application_id == Application.id).where(Application.deleted_at.is_(None))
        .options(load_only(RecipientCandidate.id, RecipientCandidate.value), load_only(Application.id, Application.company))
        .order_by(RecipientCandidate.created_at.desc(), RecipientCandidate.id)).all()
    recipients = session.execute(select(FollowUp, Application).join(Application,
        FollowUp.application_id == Application.id).where(Application.deleted_at.is_(None),
        FollowUp.recipient_email.is_not(None))
        .options(load_only(FollowUp.id, FollowUp.recipient_name, FollowUp.recipient_email, FollowUp.recipient_source_url),
            load_only(Application.id, Application.company))
        .order_by(FollowUp.updated_at.desc(), FollowUp.id)).all()
    rows = [('recipient:' + row.id, application, {'name': row.recipient_name,
        'email': row.recipient_email, 'source_url': row.recipient_source_url}, False) for row, application in recipients]
    rows.extend(('candidate:' + row.id, application, row.value, True) for row, application in candidates)
    seen = set()
    for identifier, application, value, review in rows:
        emails = [value.get('email')]
        for item in value.get('emails', []) if isinstance(value.get('emails'), list) else []:
            if isinstance(item, str):
                emails.append(item)
            elif isinstance(item, dict):
                emails.append(item.get('email') or item.get('address'))
        emails = list(dict.fromkeys(email for email in emails if isinstance(email, str) and email.strip()))
        phone = value.get('phone_number') or value.get('phone')
        if not isinstance(phone, str):
            phone = None
        if value.get('excluded') or not (emails or phone):
            continue
        source = value.get('source_url')
        try:
            url = urlsplit(source) if isinstance(source, str) else None
            source = source if url and url.scheme in {'http', 'https'} and url.hostname and not url.username and not url.password else None
        except ValueError:
            source = None
        for index, email in enumerate(emails or [None]):
            key = (application.company.casefold(), (email or '').casefold(), phone)
            if key in seen:
                continue
            seen.add(key)
            result.append({'id': identifier + ':' + str(index), 'company': application.company,
                'contact_name': value.get('name') if isinstance(value.get('name'), str) else None,
                'contact_email': email, 'phone_number': phone, 'contact_type': 'EMAIL' if email else 'PHONE',
                'source_url': source, 'requires_review': review})
    return result
