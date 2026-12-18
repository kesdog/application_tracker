import base64
import json
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.documents import create_document, save_general_resume
from app.models import ApplicationDocument, DocumentType, GeneralSettings
from app.sync.letter_models import LetterSyncObject
from app.sync.letter_sync import LetterSync
from app.sync.selective_crypto import open_extended, seal_extended
from sync_support import ObjectStore, create_application


def pair(replicas):
    create, _ = replicas
    left, right = create('letters-desktop'), create('letters-phone')
    recovery = left.initialize('Desktop')['recovery_export']
    assert left.run(manual=True)['error'] is None
    right.initialize('Phone', recovery)
    cloud = ObjectStore()
    for replica in (left, right):
        replica.letters = LetterSync(replica, Path(replica.engine.url.database).parent, transport=cloud)
    return left, right, cloud


def attach(replica, app_id, body='Private letter text'):
    with Session(replica.engine) as session:
        return create_document(session, app_id, DocumentType.COVER_LETTER, replica.letters.data_dir,
            upload=UploadFile(filename='Private motivation.txt', file=BytesIO(body.encode()))).id


def run(*replicas):
    for replica in replicas:
        result = replica.run(manual=True, wait=True)
        assert result['error'] is None, result


def test_letters_and_generation_evidence_are_encrypted_and_separate_from_compact_sync(replicas):
    left, right, cloud = pair(replicas)
    app_id = create_application(left, description='Private role requirements', requirements='Python and SQL')
    with Session(left.engine) as session:
        session.add(GeneralSettings(id=1, values={'signature': 'Private Candidate', 'motivation_letter_template': 'Dear {company_name},\n{signature}'}, revision=1))
        session.commit()
    save_general_resume(left.letters.data_dir, UploadFile(filename='CV.txt', file=BytesIO(b'Private CV experience')))
    first = attach(left, app_id)
    run(left, right, left)
    wire = b''.join(value for _, value in cloud.files.values())
    for secret in (b'Private letter', b'Private role', b'Private CV', b'Private Candidate', b'Dear {company_name}'):
        assert secret not in wire
    with Session(right.engine) as session:
        item = session.get(ApplicationDocument, first)
        assert item.type == DocumentType.COVER_LETTER and Path(item.storage_path).read_text() == 'Private letter text'
        assert Path(item.storage_path).is_relative_to(right.letters.data_dir / 'documents')
        templates = list(session.scalars(select(LetterSyncObject).where(LetterSyncObject.kind == 'letter_template')))
        assert len(templates) == 1 and templates[0].payload['resume'] == 'Private CV experience'
        contexts = list(session.scalars(select(LetterSyncObject).where(LetterSyncObject.kind == 'letter_context')))
        assert len(contexts) == 1 and contexts[0].payload['application']['requirements'] == 'Python and SQL'
    second = attach(right, app_id, 'Phone version')
    run(right, left)
    with Session(left.engine) as session:
        assert session.get(ApplicationDocument, first)
        assert Path(session.get(ApplicationDocument, second).storage_path).read_text() == 'Phone version'


def test_uncertain_letter_upload_reuses_ciphertext_and_does_not_duplicate_versions(replicas):
    left, right, cloud = pair(replicas)
    app_id = create_application(left)
    document_id = attach(left, app_id)
    cloud.lose_upload_response = True
    assert left.run(manual=True)['error']
    before = dict(cloud.files)
    run(left, right)
    assert cloud.files == before
    with Session(right.engine) as session:
        assert list(session.scalars(select(ApplicationDocument.id))) == [document_id]


def test_remote_letters_wait_for_their_parent_and_tampering_preserves_data(replicas):
    left, right, cloud = pair(replicas)
    app_id = create_application(left)
    document_id = attach(left, app_id)
    left.letters.run()
    right.letters.run()
    with Session(right.engine) as session:
        assert session.get(ApplicationDocument, document_id) is None
        assert not session.get(LetterSyncObject, document_id).applied
    run(left, right)
    with Session(right.engine) as session:
        assert session.get(ApplicationDocument, document_id)
    file_id = next(iter(cloud.files))
    name, raw = cloud.files[file_id]
    value = json.loads(raw); value['header']['entity_id'] = str(uuid4())
    cloud.files[str(uuid4())] = (name, json.dumps(value).encode())
    assert right.run(manual=True)['error']
    with Session(right.engine) as session:
        assert session.get(ApplicationDocument, document_id)


def test_letter_version_ids_cannot_replace_a_cv(replicas):
    left, right, cloud = pair(replicas)
    app_id = create_application(left)
    run(left, right)
    document_id = str(uuid4())
    path = right.letters.data_dir / 'documents' / app_id / 'CV.txt'
    path.parent.mkdir(parents=True, exist_ok=True); path.write_text('Preserved CV')
    with Session(right.engine) as session:
        session.add(ApplicationDocument(id=document_id, application_id=app_id, type=DocumentType.CV, filename='CV.txt', storage_path=str(path))); session.commit()
    from app.sync.models import SyncWorkspace
    with Session(left.engine) as session:
        workspace = session.get(SyncWorkspace, 1)
        raw = seal_extended(workspace.workspace_id, document_id, document_id, 'document', {'type': 'COVER_LETTER', 'deleted': False},
            {'application_id': app_id, 'filename': 'letter.txt', 'content_base64': base64.b64encode(b'New letter').decode(), 'created_at': datetime.now(timezone.utc).isoformat()}, left._key(workspace))
    cloud.upload_immutable(document_id, raw)
    assert right.run(manual=True)['error']
    assert path.read_text() == 'Preserved CV'


def test_letter_channel_refuses_another_google_account(replicas):
    left, _, cloud = pair(replicas)
    app_id = create_application(left)
    attach(left, app_id)
    cloud.account = 'another-account'
    assert left.run(manual=True)['error']
    assert cloud.files == {}


def test_reverting_a_shared_template_publishes_a_new_recoverable_version(replicas):
    left, right, cloud = pair(replicas)
    create_application(left)
    with Session(left.engine) as session:
        session.add(GeneralSettings(id=1, values={'signature': 'Alex', 'motivation_letter_template': 'Original template'}, revision=1)); session.commit()
    run(left, right)
    for template in ('Edited template', 'Original template'):
        with Session(left.engine) as session:
            settings = session.get(GeneralSettings, 1)
            settings.values = {**settings.values, 'motivation_letter_template': template}; settings.revision += 1; session.commit()
        run(left, right)
    with Session(right.engine) as session:
        versions = list(session.scalars(select(LetterSyncObject).where(LetterSyncObject.kind == 'letter_template')))
        assert len(versions) == 3
        assert max(versions, key=lambda row: row.payload['created_at']).payload['template'] == 'Original template'
