"""Thin source adapters; listing/ATS identity never establishes employer identity."""
from urllib.parse import urlsplit
import re

from app.job_sources import infer_job_source


THIRD_PARTIES = {
    'iscod.fr': ('iscod', 'intermediary'),
    'welcometothejungle.com': ('welcometothejungle', 'job_board'),
    'aerocontact.com': ('aerocontact', 'job_board'),
    'smartrecruiters.com': ('smartrecruiters', 'ats'),
    'teamtailor.com': ('teamtailor', 'ats'),
    'myworkdayjobs.com': ('workday', 'ats'),
    'workdayjobs.com': ('workday', 'ats'),
    'greenhouse.io': ('greenhouse', 'ats'),
    'lever.co': ('lever', 'ats'),
}


def source_host(url):
    try:
        parsed = urlsplit(url or '')
        return (parsed.hostname or '').lower().rstrip('.') if parsed.scheme in ('https', 'http') and not parsed.username and not parsed.password else ''
    except ValueError:
        return ''


def platform(url):
    if not source_host(url):
        return 'unknown', 'unconfirmed_site'
    known = infer_job_source(url)
    if known != 'OTHER':
        return known.lower(), 'job_board'
    host = source_host(url)
    return next((value for domain, value in THIRD_PARTIES.items()
                 if host == domain or host.endswith('.'+domain)), ('unknown', 'unconfirmed_site'))


def source_provenance(context, resolved_url=None):
    """Keep stored application source, observed listing host and employer separate."""
    stored = str(context.get('source') or 'OTHER').upper()
    url = context.get('job_url') or ''
    observed, role = platform(url)
    known = {'INDEED', 'LINKEDIN', 'FREEWORK', 'HELLOWORK', 'ISCOD'}
    conflict = stored in known and observed in {s.lower() for s in known} and stored.lower() != observed
    if conflict:
        group, basis = 'uncertain_unknown', 'conflicting_stored_source_and_saved_listing'
    elif stored in {'INDEED', 'LINKEDIN', 'FREEWORK'}:
        group, basis = stored.lower(), 'stored_application_source'
    elif observed in {'indeed', 'linkedin', 'freework'}:
        group, basis = observed, 'saved_listing_url_only'
    elif stored in known or observed != 'unknown':
        group, basis = 'other_identified_third_party', 'stored_or_saved_third_party'
    else:
        group, basis = 'uncertain_unknown', 'insufficient_source_evidence'
    return {'stored_source': stored, 'source_group': group, 'attribution_basis': basis,
        'saved_listing_url': url or None, 'saved_listing_host': source_host(url) or None,
        'listing_platform': observed, 'listing_role': role, 'source_conflict': conflict,
        'resolved_host': source_host(resolved_url) or None,
        'resolved_platform': platform(resolved_url)[0] if resolved_url else None,
        'employer': {'name': context.get('company'), 'state': 'application_label_unverified'}}


def vacancy_snapshot(web, requested_url, page, mode):
    """Reuse the just-fetched in-memory HTML with the vendored listing parser.

    No second fetch, browser, private endpoint or raw-page persistence. This is
    the only adapter to the toolbox's page-cache key contract.
    """
    from webtoolbox.core import _key
    from webtoolbox.job_postings import job_route, parse_job_page, posting_identity, job_schema
    from bs4 import BeautifulSoup
    from webtoolbox.security import normalized_url

    requested = normalized_url(requested_url)
    route = job_route(requested)
    adapter, role = platform(requested)
    result = {'adapter': adapter, 'publisher_role': role, 'route': route,
        'requested_host': source_host(requested), 'resolved_host': source_host(page.get('url')),
        'extraction': 'unavailable', 'employer_state': 'unconfirmed'}
    if route['kind'] in ('non_job', 'application') or page.get('outcome') != 'results' or page.get('stale') or page.get('upstream_outcome'):
        return result
    cache = getattr(web, 'cache', None)
    snapshot = cache.get(_key('page', requested, mode)) if cache else None
    if not snapshot or not snapshot.get('html'):
        return result
    final = snapshot.get('final_url') or requested
    result['resolved_host'] = source_host(final)
    if posting_identity(final)['canonical_url'] != posting_identity(requested)['canonical_url']:
        result['extraction'] = 'redirected_requires_review'
        return result
    parsed = parse_job_page(snapshot['html'], final)
    schema = job_schema(BeautifulSoup(snapshot['html'], 'html.parser'), final) or {}
    organization = schema.get('hiringOrganization') or {}
    organization = organization if isinstance(organization, dict) else {}
    employer_url = organization.get('url') or organization.get('sameAs')
    if not isinstance(employer_url, str) or platform(employer_url)[1] != 'unconfirmed_site':
        employer_url = None
    result.update(extraction='parsed', identity=posting_identity(final),
        declared_title=parsed.get('title'), declared_employer=parsed.get('company'),
        declared_location=parsed.get('location'), schema_found=parsed.get('schema_found'),
        application_links=parsed.get('application_links', [])[:3],
        employer_url=employer_url,
        employer_state='page_declared_only' if parsed.get('company') else 'unconfirmed')
    return result


def enrich_recruiting_links(web, url, page, mode):
    """Recognize explicit CV/application instructions around a published email.

    A generic email local part is acceptable when this exact link invites
    applications. Navigation/footer keywords elsewhere do not qualify.
    """
    from bs4 import BeautifulSoup
    from webtoolbox.core import _key
    from webtoolbox.security import normalized_url
    from app.recipient_research import role_for_email
    from urllib.parse import unquote
    cache = getattr(web, 'cache', None)
    saved = cache.get(_key('page', normalized_url(url), mode)) if cache else None
    if not saved or page.get('outcome') != 'results' or page.get('stale'):
        return page
    soup = BeautifulSoup(saved.get('html', ''), 'html.parser')
    observations, nodes = {}, []
    emails = {str(c.get('email') or '').lower() for c in page.get('candidates', [])
        if not c.get('exclusion_reason') and role_for_email(str(c.get('email') or ''))}
    for anchor in soup.select('a[href^="mailto:"]')[:50]:
        nodes.append((unquote(anchor['href'][7:].split('?')[0]).strip().lower(), anchor))
    # Some employers publish a literal address without a mailto link. Only
    # enrich addresses already extracted from this page; never invent one.
    for node in soup.find_all(string=lambda value: value and '@' in value)[:100]:
        nodes.extend((email, node.parent) for email in emails if email in str(node).lower())
    for email, node in nodes:
        if email not in emails:
            continue
        parent = node.find_parent(['p', 'li', 'td']) or node
        text = parent.get_text(' ', strip=True)
        if len(text) > 600:
            text = node.get_text(' ', strip=True)
        # A short "or by email" paragraph can continue CV instructions over
        # an intervening postal address. Keep this bounded to two siblings;
        # unrelated navigation/footer recruitment words never qualify.
        if re.search(r'(?:par|by)\s+(?:(?:e[- ]?)?mail|courriel)|or.{0,15}email', text, re.I):
            previous = list(parent.find_previous_siblings(limit=2))
            previous = [p for p in previous if p.name in ('p', 'li', 'h2', 'h3', 'h4')]
            nearby = ' '.join(p.get_text(' ', strip=True) for p in reversed(previous))
            if len(nearby)+len(text) <= 800:
                text = nearby+' '+text
        invitation = re.search(r'je postule|candidature spontan|apply(?: now)?|(?:envoy|adress|send|submit).{0,100}(?:candidatur|\bcv\b|c\.v\.|r[eé]sum[eé]|application)', text, re.I)
        negative = re.search(r'ne pas|n.envoy|do not|don.t|privacy|donn[eé]es personnelles|technical support', text, re.I)
        if invitation and not negative:
            observations[email] = text[:600]
    candidates = []
    for candidate in page.get('candidates', []):
        email = (candidate.get('email') or '').lower()
        if email in observations and not candidate.get('exclusion_reason'):
            candidate = {**candidate, 'purpose': 'recruitment', 'contact_priority': {
                'category': 'recruitment_mailbox', 'score': 300, 'outreach_eligible': True,
                'recommended_action': 'review_published_application_instructions'}}
            evidence = dict(candidate.get('field_evidence') or {})
            evidence['email'] = list(evidence.get('email', []))+[{
                'source_url': page['url'], 'excerpt': observations[email], 'method': 'explicit_application_instructions'}]
            candidate['field_evidence'] = evidence
            candidate['recruitment_instructions_confirmed'] = True
            candidate['emails'] = [{**entry, 'purpose': 'recruitment'} if entry.get('email') == email
                else entry for entry in candidate.get('emails', [])]
        candidates.append(candidate)
    return {**page, 'candidates': candidates}


def application_routes(web, url, mode='auto'):
    """Reuse the platform parser on careers pages as well as individual jobs."""
    from webtoolbox.core import _key
    from webtoolbox.security import normalized_url
    from webtoolbox.job_postings import application_links
    cache = getattr(web, 'cache', None)
    saved = cache.get(_key('page', normalized_url(url), mode)) if cache else None
    return application_links(saved['html'], saved.get('final_url') or url)[:5] if saved and saved.get('html') else []
