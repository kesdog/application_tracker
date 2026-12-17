from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import Settings
from app.main import create_app
from app.models import Application, RecipientCandidate
from tests.support import MemorySecrets


def test_discovered_contacts_autofill_as_reviewable_suggestions_and_ignore_unsafe_sources(tmp_path):
    app = create_app(Settings(app_data_dir=tmp_path, _env_file=None), google_store=MemorySecrets(), sync_background=False)
    with TestClient(app) as client:
        with Session(app.state.engine) as session:
            parent = Application(company='Company', job_title='Engineer', job_url='https://company.example/job', date_applied=date(2026, 12, 1))
            session.add(parent); session.flush()
            session.add_all([
                RecipientCandidate(application_id=parent.id, context={}, value={'name': 'Published Contact',
                    'email': 'one@example.invalid', 'emails': ['one@example.invalid', {'email': 'two@example.invalid'}],
                    'source_url': 'javascript:alert(1)'}),
                RecipientCandidate(application_id=parent.id, context={}, value={'email': 'excluded@example.invalid', 'excluded': True}),
            ])
            session.commit()
        # Connection-management endpoints require the configured loopback origin.
        result = client.get('http://127.0.0.1:8000/api/applications/contact-suggestions')
        assert result.status_code == 200 and result.headers['cache-control'] == 'no-store'
        values = result.json()
        assert {item['contact_email'] for item in values} == {'one@example.invalid', 'two@example.invalid'}
        assert all(item['requires_review'] and item['source_url'] is None for item in values)
        assert client.get('http://127.0.0.1:8000/api/applications/contact-suggestions', headers={'Authorization': 'Bearer agent'}).status_code == 403
