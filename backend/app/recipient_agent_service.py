"""Run only the approved Codex fallback consumer, without starting the web app.

Never queues a general crawler sweep. Existing queue eligibility requires an
ended, current crawler result without a usable recipient before any agent claim.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import Settings
from app.database import create_database, migrate_database
from app.google_connection import GoogleConnection, GoogleMailProvider
from app.recipient_agent import InvestigationWorker, state
from app.recipient_codex import CodexInvestigator


async def run(status_file):
    settings = Settings()
    if settings.recipient_investigator != 'codex':
        raise ValueError('Set RECIPIENT_INVESTIGATOR=codex to enable the approved local consumer.')
    engine = create_database(settings.app_data_dir)
    worker = None
    try:
        migrate_database(engine)
        provider = GoogleMailProvider(GoogleConnection(engine, settings))
        executor = CodexInvestigator(settings)
        worker = InvestigationWorker(engine, settings, provider, executor)
        worker.start()
        while True:
            with Session(engine) as session:
                status = {'at': datetime.now(timezone.utc).isoformat(),
                    'mode': 'agent_only', **state(session, provider, executor)}
            status_file.parent.mkdir(parents=True, exist_ok=True)
            temporary = status_file.with_suffix('.tmp')
            temporary.write_text(json.dumps(status, default=str, indent=2), encoding='utf-8')
            temporary.replace(status_file)
            await asyncio.sleep(5)
    finally:
        if worker: await worker.close()
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--status-file', type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(run(args.status_file))


if __name__ == '__main__': main()
