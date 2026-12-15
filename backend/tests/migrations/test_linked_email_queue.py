"""New local work does not rewrite existing application records on upgrade."""
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import create_database, migrate_database
from app.models import Application, LinkedEmailScan


def test_linked_email_queue_upgrade_and_restart(legacy_database, tmp_path):
    with legacy_database('0035_google_activity') as connection:
        connection.execute(text("INSERT INTO applications(id,job_title,company,date_applied,email_reference) VALUES ('legacy','Engineer','Example','2026-09-03','original source')"))
    engine = create_database(tmp_path)
    try:
        migrate_database(engine)
        with Session(engine) as session:
            app = session.get(Application, 'legacy')
            assert app.email_reference == 'original source' and app.revision == 1
            row = LinkedEmailScan(application_id=app.id, message_id='abcdef123456', reference='abcdef123456')
            session.add(row)
            session.commit()
            ident = row.id
        migrate_database(engine)
        with Session(engine) as session:
            assert session.get(LinkedEmailScan, ident).state == 'PENDING'
    finally:
        engine.dispose()
