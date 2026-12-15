"""Conservative interview details from current message text, never quoted history."""
from datetime import date, datetime, timedelta, timezone
import re
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.activity import record_audit, record_event
from app.interview_schemas import InterviewCreate
from app.mail_scanners.languages import LANGUAGES, normalized
from app.models import ActorType, Interview, InterviewType, InvalidationEvent


# Month vocabulary is shared with the message scanners, independently of UI locale.
MONTHS = {normalized(name): i for pack in LANGUAGES for i, name in enumerate(pack.months, 1)}
MONTH_PATTERN = '|'.join(sorted(MONTHS, key=len, reverse=True))
INVITATION = re.compile(r'\b(?:entretien|interview|vorstellungsgesprach|entrevista|colloquio|sollicitatiegesprek|rozmow\w*)\b')


def schedule(evidence, timezone_name='Europe/Paris', *, scheduling_text=None, location_text=None):
    """Return one supported schedule; alternatives/missing details require AI review."""
    raw = scheduling_text or evidence.current_text
    text = normalized(raw)
    if not INVITATION.search(normalized(evidence.current_text)) or not evidence.message_at:
        return None
    # A proposal, cancellation or reschedule must not silently create an event.
    if re.search(r'\b(?:si vous|if you|disponibilites|availability|annul\w*|cancel\w*|reporter|reschedul\w*)\b', text):
        return None
    dates = []
    for m in re.finditer(r'\b(\d{4})-(\d{2})-(\d{2})\b', raw):
        dates.append((int(m[1]), int(m[2]), int(m[3])))
    for m in re.finditer(r'\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b', raw):
        if int(m[1]) <= 12 and int(m[2]) <= 12 and m[1] != m[2] and evidence.scan.language not in ('fr', 'de', 'es', 'it', 'pt', 'nl', 'pl'):
            return None
        dates.append((int(m[3]), int(m[2]), int(m[1])))
    # Accent folding keeps French and other supported month names readable.
    for pattern, order in [
        (rf'\b(\d{{1,2}})\s+({MONTH_PATTERN})(?:\s+(\d{{4}}))?\b', 'day'),
        (rf'\b({MONTH_PATTERN})\s+(\d{{1,2}})(?:\s+(\d{{4}}))?\b', 'month'),
    ]:
        for m in re.finditer(pattern, text):
            day, month = (int(m[1]), MONTHS[m[2]]) if order == 'day' else (int(m[2]), MONTHS[m[1]])
            dates.append((int(m[3]) if m[3] else None, month, day))
    # Keep punctuation for clocks; normalized() intentionally removes colons.
    clocks = []
    for m in re.finditer(r'(?i)\b(\d{1,2})(?:\s*[:h]\s*(\d{2})?|\s*(am|pm)\b)', raw):
        if re.search(r'(?:UTC|GMT)\s*[+-]\s*$', raw[max(0, m.start()-12):m.start()], re.I):
            continue  # An explicit timezone offset is not another proposed time.
        hour, minute = int(m[1]), int(m[2] or 0)
        meridian = m[3]
        if meridian:
            if not 1 <= hour <= 12:
                return None
            hour = hour % 12 + (12 if meridian.lower() == 'pm' else 0)
        elif re.search(r'\b(?:am|pm)\b', raw[m.end():m.end()+4], re.I):
            meridian = re.search(r'\b(am|pm)\b', raw[m.end():m.end()+4], re.I)[1]
            hour = hour % 12 + (12 if meridian.lower() == 'pm' else 0)
        if hour > 23 or minute > 59:
            return None
        clocks.append((hour, minute))
    dates, clocks = set(dates), set(clocks)
    if len(dates) != 1 or len(clocks) != 1:
        return None
    # Explicit timezone offsets/abbreviations take precedence over workspace time.
    zone = ZoneInfo(timezone_name)
    offset = re.search(r'\b(?:UTC|GMT)\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?', raw, re.I)
    if offset:
        hours, minutes = int(offset[2]), int(offset[3] or 0)
        if hours > 14 or minutes > 59:
            return None
        zone = timezone((1 if offset[1] == '+' else -1) * timedelta(hours=hours, minutes=minutes))
    elif re.search(r'\b(?:UTC|GMT)\b', raw):
        zone = timezone.utc
    elif re.search(r'\b(?:EST|EDT|PST|PDT|CST|CDT|MST|MDT)\b', raw):
        return None
    if re.search(r'\bCEST\b', raw):
        zone = timezone(timedelta(hours=2))
    elif re.search(r'\bCET\b', raw):
        zone = timezone(timedelta(hours=1))
    local_received = evidence.message_at.replace(tzinfo=timezone.utc).astimezone(zone)
    year, month, day = dates.pop()
    if year is None:
        year = local_received.year
        try:
            candidate = date(year, month, day)
        except ValueError:
            return None
        if candidate < local_received.date():
            year += 1
        # Do not turn a past or unclear date into an interview a year away.
        if (date(year, month, day) - local_received.date()).days > 183:
            return None
    hour, minute = clocks.pop()
    try:
        instant = datetime(year, month, day, hour, minute, tzinfo=zone)
    except ValueError:
        return None
    # Reject nonexistent/ambiguous local times around DST transitions.
    if (instant.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) != instant.replace(tzinfo=None)
            or instant.utcoffset() != instant.replace(fold=1).utcoffset()):
        return None
    weekday_names = ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')
    english_names = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
    days = {i for names in (weekday_names, english_names) for i, name in enumerate(names) if re.search(rf'\b{name}\b', text)}
    if days and days != {instant.weekday()}:
        return None
    location = None
    lines = [line.strip() for line in (location_text or evidence.current_text).splitlines() if line.strip()]
    for i, line in enumerate(lines):
        marker = re.search(r'(?i)(?:lieu|adresse|location|address|dans nos locaux|at our offices)\s*:\s*(.*)', line)
        if marker:
            selected = ([marker[1]] if marker[1] else [])
            for following in lines[i+1:i+5]:
                if re.match(r'(?i)(?:au plaisir|bien cordialement|cordialement|best|regards|https?://)', following):
                    break
                selected.append(following)
            location = ', '.join(selected)[:300] or None
            break
    links = [*getattr(evidence, 'links', ()), *re.findall(r'https://[^\s<>]+', evidence.current_text)]
    meeting = next((u for u in links if re.match(r'https://(?:[\w.-]+\.)?(?:zoom\.us|teams\.microsoft\.com|teams\.live\.com|meet\.google\.com|webex\.com)/', u, re.I)), None)
    if not location and not meeting and not re.search(r'\b(?:telephone|telephonique|phone|call)\b', text):
        return None
    kind = InterviewType.ONSITE if location else InterviewType.PHONE if not meeting else InterviewType.OTHER
    duration = re.search(r'(?i)(?:durée|duration|lasting|for)\s*:?\s*(\d{1,3})\s*(?:minutes?|mins?)\b', raw)
    return InterviewCreate(type=kind, scheduled_at=instant, duration=int(duration[1]) if duration else None,
                           location=location, meeting_url=meeting,
                           notes=f'Extracted from the linked email. Timezone: {timezone_name} when none is stated. Verify details against the original message.')


def record_schedule(session, app, evidence, reference, timezone_name, *, parsed=None):
    """Share the same idempotent interview creation in manual links and Gmail sync."""
    data = parsed or schedule(evidence, timezone_name)
    if data is None:
        return None
    ident = str(uuid5(NAMESPACE_URL, f'linked-interview:{app.id}:{evidence.message_id}'))
    existing = session.get(Interview, ident) or session.scalar(select(Interview).where(Interview.application_id == app.id,
        (Interview.email_reference == reference) | (Interview.scheduled_at == data.scheduled_at)))
    if existing:
        # Reprocessing cannot replace a user's edited location/time/details.
        return existing
    session.info['sync_actor'] = 'SYSTEM'
    values = {**data.model_dump(), 'email_reference': reference}
    interview = Interview(id=ident, application_id=app.id, **values)
    session.add(interview)
    session.flush()
    record_event(session, app.id, 'INTERVIEW_CREATED', 'Interview scheduled from linked email',
                 actor_type=ActorType.SYSTEM, actor_reference='linked-email',
                 metadata={'interview_id': ident, 'gmail_message_id': evidence.message_id, 'scheduled_at': data.scheduled_at})
    record_audit(session, app.id, 'INTERVIEW', ident, 'CREATE', new={**data.model_dump(), 'email_reference': reference},
                 actor_type=ActorType.SYSTEM, actor_reference='linked-email')
    session.add(InvalidationEvent(topic='interview.updated', application_id=app.id))
    return interview
