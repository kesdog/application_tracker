"""Bounded operational runner: only explicitly named unresolved-worker applications.

Does not start the web app, sync, reminders, posting checks or a general sweep.
The normal app has its own optional Codex consumer; this runner verifies/repairs
one or two existing cases without enabling unrelated production work.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import create_database, migrate_database
from app import recipient_discovery as crawler, recipient_investigations as queue
from app.models import Application, RecipientDiscovery, RecipientInvestigation
from app.recipient_agent import InvestigationWorker
from app.recipient_codex import CodexInvestigator
from app.recipient_research import PublicRecipientResearch
from app.recipient_reports import PageReports
from app.recipient_mail import ApplicationMailResearch
from app.google_connection import GoogleConnection, GoogleMailProvider


def prepare(session, ids):
    """Validate the complete allowlist before mutating either selected job."""
    session.execute(text('BEGIN IMMEDIATE'))
    apps = []
    for identifier in ids:
        app = session.get(Application, identifier)
        job = session.scalar(select(RecipientDiscovery).where(RecipientDiscovery.application_id == identifier))
        if not queue.application_eligible(session, app) or not job or job.state not in ('FAILED', 'NO_RESULTS', 'COMPLETED'):
            raise ValueError('Each named application must have an ended crawler run and an active missing email recipient.')
        if job.context == crawler.context(app) and not queue.eligible(session, app):
            raise ValueError('The worker already resolved a named application; it is excluded.')
        apps.append(app)
    for app in apps:
        # Refresh only the explicit stale/failed examples through the existing
        # worker first. The agent still cannot claim until that worker finishes.
        crawler.restart_investigation(session, app.id)
        crawler.queue_locked(session, app)
    session.commit()


async def run(ids, status_file, stay_connected=False):
    settings = Settings()
    engine = create_database(settings.app_data_dir)
    executor = CodexInvestigator(settings)
    worker = discovery = None
    try:
        migrate_database(engine)
        with Session(engine) as session: prepare(session, ids)
        provider = GoogleMailProvider(GoogleConnection(engine, settings))
        researcher = PublicRecipientResearch(settings.app_data_dir/'recipient-search-cache.sqlite3',
            PageReports(engine), ApplicationMailResearch(provider))
        discovery = crawler.RecipientScheduler(engine, settings, researcher, provider, application_ids=ids)
        worker = InvestigationWorker(engine, settings, provider, executor, application_ids=ids)
        discovery.start()
        worker.start()
        while True:
            with Session(engine) as session:
                rows = []
                for identifier in ids:
                    app = session.get(Application, identifier)
                    job = session.scalar(select(RecipientDiscovery).where(RecipientDiscovery.application_id == identifier))
                    investigation = session.scalar(select(RecipientInvestigation).where(RecipientInvestigation.application_id == identifier))
                    rows.append({'application_id': identifier, 'company': app.company, 'worker': job.state,
                        'investigation': queue.read(investigation), 'worker_resolved': not investigation and
                            job.state in ('COMPLETED', 'NO_RESULTS', 'FAILED') and not queue.eligible(session, app)})
            status = {'at': datetime.now(timezone.utc).isoformat(), 'scope': ids,
                'consumer': executor.status(), 'applications': rows}
            if status_file:
                status_file.parent.mkdir(parents=True, exist_ok=True)
                temporary = status_file.with_suffix('.tmp')
                temporary.write_text(json.dumps(status, default=str, indent=2), encoding='utf-8')
                temporary.replace(status_file)
            if not stay_connected and all(r['worker_resolved'] or (r['investigation'] and
                    r['investigation']['state'] in queue.TERMINAL) for r in rows): break
            await asyncio.sleep(2)
    finally:
        if discovery: await discovery.close()
        if worker: await worker.close()
        else: await executor.close()
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--application', action='append', required=True, help='Explicit existing application UUID; at most two.')
    parser.add_argument('--status-file', type=Path)
    parser.add_argument('--stay-connected', action='store_true')
    args = parser.parse_args()
    ids = list(dict.fromkeys(str(UUID(value)) for value in args.application))
    if not 1 <= len(ids) <= 2: parser.error('Name one or two applications; a general sweep is not supported.')
    asyncio.run(run(ids, args.status_file, args.stay_connected))


if __name__ == '__main__': main()
