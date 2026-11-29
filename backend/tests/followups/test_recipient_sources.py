import pytest
from webtoolbox.cache import SQLiteCache
from webtoolbox.core import _key

from app.recipient_reports import SearchOnlyCache, derived_report
from app.recipient_sources import source_provenance, vacancy_snapshot


@pytest.mark.parametrize(('html', 'confirmed'), [
    ('<h3>Envoyez CV &amp; lettre de motivation à</h3><p>Service Recrutement, 41 rue de la Prairie</p><p>Ou encore par mail à : <a href="mailto:recrutement@northstar-demo.com">recrutement@northstar-demo.com</a></p>', True),
    ('<p>Send your CV to recrutement@northstar-demo.com</p>', True),
    ('<h3>Send your CV through our portal</h3><nav>Careers Contact About</nav><footer><p>Contact: recrutement@northstar-demo.com</p></footer>', False),
    ('<p>Do not send your CV to recrutement@northstar-demo.com</p>', False),
])
def test_explicit_published_email_instructions_are_local_and_bounded(tmp_path, html, confirmed):
    from types import SimpleNamespace
    from webtoolbox.contacts import extract_contacts
    from webtoolbox import merge_and_rank
    from app.recipient_sources import enrich_recruiting_links
    url = 'https://northstar-demo.com/careers'
    web = SimpleNamespace(cache=SearchOnlyCache(SQLiteCache(tmp_path/'instructions.sqlite3')))
    web.cache.set(_key('page', url, 'auto'), {'html': html, 'final_url': url}, 60)
    page = {'url': url, 'outcome': 'results', 'candidates': merge_and_rank(extract_contacts(html, url))}
    result = enrich_recruiting_links(web, url, page, 'auto')
    assert bool(result['candidates'][0].get('recruitment_instructions_confirmed')) == confirmed


@pytest.mark.parametrize(('source', 'url', 'expected'), [
    ('INDEED', None, 'indeed'),
    ('OTHER', 'https://fr.indeed.com/viewjob?jk=1234567890abcdef', 'indeed'),
    ('LINKEDIN', 'https://www.linkedin.com/jobs/view/123456789/', 'linkedin'),
    ('FREEWORK', 'https://www.free-work.com/fr/tech-it/developpeur/job-mission/engineer', 'freework'),
    ('OTHER', 'https://www.iscod.fr/offres-emploi-en-alternance/alternance-engineer', 'other_identified_third_party'),
    ('OTHER', 'https://jobs.smartrecruiters.com/Agency/12345678', 'other_identified_third_party'),
    ('OTHER', 'https://indeed.com.unrelated.test/vacancy', 'uncertain_unknown'),
    ('OTHER', 'https://[invalid', 'uncertain_unknown'),
    ('INDEED', 'https://www.linkedin.com/jobs/view/123456789/', 'uncertain_unknown'),
])
def test_source_attribution_does_not_certify_the_hiring_employer(source, url, expected):
    value = source_provenance({'source': source, 'job_url': url, 'company': 'Actual Employer'},
                              'https://agency.greenhouse.io/jobs/123')
    assert value['source_group'] == expected
    assert value['stored_source'] == source
    assert value['resolved_platform'] == 'greenhouse'
    assert value['employer'] == {'name': 'Actual Employer', 'state': 'application_label_unverified'}


def test_saved_vacancy_adapter_reuses_memory_and_keeps_hidden_employer_unresolved(tmp_path):
    class Web:
        cache = SearchOnlyCache(SQLiteCache(tmp_path/'search.sqlite3'))

    url = 'https://www.iscod.fr/offres-emploi-en-alternance/alternance-engineer'
    html = '<h1>Engineer</h1><script type="application/ld+json">{"@type":"JobPosting","title":"Engineer","hiringOrganization":{"@type":"Organization","name":"ISCOD"}}</script><p>Notre entreprise partenaire recherche un alternant.</p>'
    Web.cache.set(_key('page', url, 'auto'), {'html': html, 'final_url': url}, 60)
    value = vacancy_snapshot(Web(), url, {'url': url, 'outcome': 'results'}, 'auto')
    assert value['adapter'] == 'iscod' and value['extraction'] == 'parsed'
    assert not value['declared_employer'] and value['employer_state'] == 'unconfirmed'
    report = derived_report({'url': url, 'listing_evidence': value}, url)
    assert report['listing_evidence'] == value and html not in str(report)
    Web.cache.set(_key('page', url, 'auto'), {'html': html, 'final_url': 'https://www.iscod.fr/'}, 60)
    assert vacancy_snapshot(Web(), url, {'url': 'https://www.iscod.fr/', 'outcome': 'results'}, 'auto')['extraction'] == 'redirected_requires_review'
    assert vacancy_snapshot(Web(), url, {'url': url, 'outcome': 'blocked'}, 'auto')['extraction'] == 'unavailable'
