"""Bounded Gmail queries for correspondence about applications already tracked."""
from sqlalchemy import select

from app.models import Application

QUERY_BYTES = 1400
FOLLOWUP_TERMS = ('follow up', 'follow-up', 'following up', 'relance', 'suivi')


def related_queries(session):
    """Quote names as data and split the OR search without dropping any names."""
    phrases = set(FOLLOWUP_TERMS)
    for company, title in session.execute(select(Application.company, Application.job_title).where(
            Application.deleted_at.is_(None))):
        for value in (company, title):
            # Quotes and slashes cannot escape a literal phrase into operators.
            phrase = ' '.join((value or '').replace('"', ' ').replace('\\', ' ').split())
            if phrase:
                phrases.add(phrase)
    batch, size = [], 2
    for phrase in sorted(phrases, key=lambda value: (value.casefold(), value)):
        term = '"' + phrase + '"'
        length = len(term.encode('utf-8')) + 1
        if batch and size + length > QUERY_BYTES:
            yield '{' + ' '.join(batch) + '}'
            batch, size = [], 2
        batch.append(term)
        size += length
    if batch:
        yield '{' + ' '.join(batch) + '}'
