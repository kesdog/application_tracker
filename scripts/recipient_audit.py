"""Opt-in bounded live audit. Writes reports to an isolated output directory."""
import argparse
import asyncio
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from sqlalchemy import create_engine

from app.config import Settings
from app.google_connection import GoogleConnection, GoogleMailProvider
from app.recipient_mail import ApplicationMailResearch
from app.recipient_research import PublicRecipientResearch
from app.recipient_sources import source_provenance


async def run(args):
    records = json.loads(args.applications.read_text(encoding='utf-8'))
    if not 1 <= len(records) <= 100 or len({r['id'] for r in records}) != len(records):
        raise ValueError('Select between one and one hundred distinct application records')
    args.output.mkdir(parents=True, exist_ok=True)
    settings = Settings()
    engine = create_engine('sqlite+pysqlite:///' + str(settings.app_data_dir / 'tracker.sqlite3'))
    provider = GoogleMailProvider(GoogleConnection(engine, settings)) if args.mailbox else None
    researcher = PublicRecipientResearch(args.output / 'search.sqlite3',
        mail_research=ApplicationMailResearch(provider, settings.timezone if hasattr(settings, 'timezone') else 'Europe/Paris'))
    semaphore = asyncio.Semaphore(3)
    started = time.monotonic()

    async def case(record):
        async with semaphore:
            stamp = time.monotonic()
            context = {**record, 'application_id': record['id'], 'page_limit': 6,
                       'refresh_after': datetime.now(timezone.utc).replace(tzinfo=None).isoformat()}
            try:
                result = await asyncio.wait_for(researcher.discover(context), timeout=120)
            except Exception as exc:
                result = {'outcome': 'FAILED', 'diagnostics': {'failure_stage': 'research', 'error_type': type(exc).__name__}}
            report = {'application_id': record['id'], 'company': record['company'], 'job_title': record['job_title'],
                      'audit_split': record.get('audit_split', 'unspecified'), 'source_provenance': source_provenance(record),
                      'elapsed_seconds': round(time.monotonic() - stamp, 2), **result}
            (args.output / (record['id'] + '.json')).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
            print(record['company'], report['outcome'], report['elapsed_seconds'], flush=True)
            return report

    try:
        results = await asyncio.gather(*(case(record) for record in records))
    finally:
        await researcher.close()
        engine.dispose()
    summary = {'mode': 'live_public_and_native_mailbox' if args.mailbox else 'live_public_only',
               'record_count': len(records), 'elapsed_seconds': round(time.monotonic() - started, 2),
               'inference_api_calls': 0, 'cost': 'No paid inference API was used. Network/provider costs were not metered.',
               'results': results}
    def verified(candidate):
        return bool(candidate.get('email') and candidate.get('company_match') == 'confirmed'
            and candidate.get('contact_priority', {}).get('outreach_eligible')
            and not candidate.get('requires_review') and not candidate.get('excluded'))

    summary['metrics'] = {
        'candidate_applications': sum(bool(r.get('candidates')) for r in results),
        'verified_applications': sum(any(verified(c) for c in r.get('candidates', [])) for r in results),
        'outcomes': dict(Counter(r['outcome'] for r in results)),
        'mailbox_outcomes': dict(Counter(a['outcome'] for r in results for a in r.get('diagnostics', {}).get('mailbox', []))),
        'search_outcomes': dict(Counter(a.get('outcome', 'unknown') for r in results for a in r.get('diagnostics', {}).get('search_attempts', []))),
        'page_outcomes': dict(Counter(p.get('outcome', 'unknown') for r in results for p in r.get('diagnostics', {}).get('pages', []))),
    }
    summary['by_source'] = {}
    for group in sorted({r['source_provenance']['source_group'] for r in results}):
        subset = [r for r in results if r['source_provenance']['source_group'] == group]
        summary['by_source'][group] = {
            'applications': len(subset), 'held_out': sum(r['audit_split'] == 'held_out' for r in subset),
            'candidate_applications': sum(bool(r.get('candidates')) for r in subset),
            'verified_applications': sum(any(verified(c) for c in r.get('candidates', [])) for r in subset),
            'incomplete_applications': sum(r.get('diagnostics', {}).get('completion') == 'partial' or r['outcome'] == 'FAILED' for r in subset),
            'independently_adjudicated_wrong_suggestions': None,
            'adjudication_note': 'Requires independent source review; no-result and unreviewed are not negative labels.',
            'listing_adapters': dict(Counter((p.get('listing_evidence') or {}).get('adapter', 'unavailable')
                for r in subset for p in r.get('diagnostics', {}).get('pages', []) if p.get('listing_evidence'))),
            'listing_extraction': dict(Counter((p.get('listing_evidence') or {}).get('extraction', 'unavailable')
                for r in subset for p in r.get('diagnostics', {}).get('pages', []) if p.get('listing_evidence'))),
        }
    (args.output / 'results.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--applications', type=Path, required=True, help='JSON list of explicitly selected application contexts')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--mailbox', action='store_true', help='Allow bounded reads of linked messages through the native Google connection')
    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == '__main__':
    main()
