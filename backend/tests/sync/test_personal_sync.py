"""Encrypted CV/contact delivery, local-first edits, retries and review."""
import base64
import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.documents import general_resume, tailoring_evidence
from app.models import Application, ApplicationDocument, DocumentType, FollowUp, FollowUpStatus, RecipientCandidate
from app.sync.personal import PersonalSync
from app.sync.models import SyncWorkspace
from app.sync.selective_crypto import open_extended
from sync_support import ObjectStore, create_application, update


def pair(replicas):
    create, _ = replicas
    left, right = create('desktop'), create('phone')
    export = left.initialize('Desktop')['recovery_export']
    assert left.run(manual=True)['error'] is None
    right.initialize('Phone', export)
    private = ObjectStore()
    for replica in (left, right):
        root = Path(replica.engine.url.database).parent
        replica.personal = PersonalSync(replica, root, transport=private)
    return left, right, private


def resume(replica, content, filename='Private CV.txt'):
    folder = Path(replica.engine.url.database).parent / 'documents'
    folder.mkdir(exist_ok=True)
    (folder / '_general_resume.json').write_text(json.dumps({
        'filename': filename, 'data': base64.b64encode(content.encode()).decode()}), encoding='utf-8')


def enable(*replicas):
    for replica in replicas:
        replica.personal.configure(True)


def run(*replicas):
    for replica in replicas:
        result = replica.run(manual=True, wait=True)
        assert result['error'] is None, result


def test_library_additions_persist_across_restart_and_sync_only_changes(replicas, monkeypatch):
    from io import BytesIO
    from fastapi import UploadFile
    from app.documents import add_library_document, get_library_document, list_library_documents
    from app.sync.engine import SyncEngine
    from app.models import InvalidationEvent
    from unittest.mock import Mock

    left, right, personal = pair(replicas)
    library = ObjectStore()
    left.personal.library_transport = right.personal.library_transport = library
    resume(left, 'General CV stays separate')

    def upload(replica, text, kind=DocumentType.CV):
        with Session(replica.engine) as session:
            return add_library_document(session, kind, UploadFile(filename='resume.txt', file=BytesIO(text))).id

    first = upload(left, b'First library resume')
    run(left, right)
    with Session(right.engine) as session:
        assert get_library_document(session, first, with_content=True).content == b'First library resume'
        assert list(session.scalars(select(InvalidationEvent).where(InvalidationEvent.topic == 'documents.updated')))
    # Rebuild the runtime over the saved phone database; offline reads need no transport.
    restarted = SyncEngine(right.engine, right.transport, right.secrets)
    restarted.personal = PersonalSync(restarted, right.personal.data_dir, transport=personal, library_transport=library)
    with Session(restarted.engine) as session:
        assert [row.id for row in list_library_documents(session)] == [first]
        assert get_library_document(session, first, with_content=True).content == b'First library resume'
    assert general_resume(restarted.personal.data_dir)['text'] == 'General CV stays separate'

    second = upload(left, b'New library resume')
    letter = upload(left, b'Cover letter evidence', DocumentType.COVER_LETTER)
    run(left)
    list_files = Mock(wraps=library.list_files)
    monkeypatch.setattr(library, 'list_files', list_files)
    downloads = library.downloads
    cloud_before = dict(library.files)
    run(restarted)
    assert not list_files.called
    assert library.downloads > downloads
    assert library.files == cloud_before  # Downloading does not re-upload the library.
    with Session(restarted.engine) as session:
        assert {row.id for row in list_library_documents(session)} == {first, second, letter}
        assert get_library_document(session, second, with_content=True).content == b'New library resume'
        assert get_library_document(session, letter).type == DocumentType.COVER_LETTER
    wire = b''.join(value for _, value in library.files.values())
    assert b'New library resume' not in wire and b'resume.txt' not in wire
    # No library events enter the legacy personal channel.
    with Session(left.engine) as session:
        workspace = session.get(SyncWorkspace, 1)
        key = left._key(workspace)
        for _, raw in personal.files.values():
            _, payload = open_extended(raw, key, workspace.workspace_id)
            assert all(event['kind'] != 'library_document' for event in payload['events'])
    # An idle catch-up makes no uploads or downloads after its own intents are observed.
    run(left, restarted)
    before_downloads, before_files = library.downloads, dict(library.files)
    run(left, restarted)
    assert library.downloads == before_downloads and library.files == before_files
    with Session(left.engine) as session:
        session.delete(get_library_document(session, first)); session.commit()
    run(left, restarted)
    with Session(restarted.engine) as session:
        assert {row.id for row in list_library_documents(session)} == {second, letter}


def test_personal_data_syncs_automatically_and_is_encrypted_before_drive_upload(replicas):
    left, right, private = pair(replicas)
    entity_id = create_application(left, contact_email='private@example.invalid', contact_name='Private Person',
        description='Do not synchronize these role notes')
    resume(left, 'Private CV contents')
    run(left, right)
    assert private.files and right.personal.status()['enabled']
    wire = b''.join(value for _, value in private.files.values())
    for secret in (b'private@example.invalid', b'Private Person', b'Private CV', b'Do not synchronize'):
        assert secret not in wire
    with Session(right.engine) as session:
        item = session.get(Application, entity_id)
        assert item.contact_email == 'private@example.invalid'
        assert item.description != 'Do not synchronize these role notes'
    assert general_resume(right.personal.data_dir)['text'] == 'Private CV contents'
    assert right.personal.status()['pending_uploads'] == 0


def test_shared_templates_sync_unrendered_and_mobile_editors_render_application_variables(replicas):
    from app.config import Settings
    from app import followup_templates, motivation_letters, work
    from app.models import GeneralSettings
    left, right, cloud = pair(replicas)
    app_id = create_application(left, company='Acme')
    with Session(left.engine) as session:
        session.add(GeneralSettings(id=1, values={
            'subject_template': 'Follow-up: {position_name} at {company_name}',
            'body_template': 'Applied on {date_applied}. Regards, {signature}',
            'motivation_letter_template': 'Dear {company_name}, I want to be your {position_name}. {signature}',
            'signature': 'Private Candidate', 'instructions': 'Keep the shared style',
        }, revision=1))
        item = FollowUp(application_id=app_id, sequence_number=1, due_at=datetime(2026, 12, 20))
        session.add(item); session.commit(); followup_id = item.id
    with Session(right.engine) as session:
        session.add(GeneralSettings(id=1, values={'notifications_enabled': False}, revision=4))
        session.commit()
    run(left, right, left, right)
    with Session(right.engine) as session:
        settings = Settings(app_data_dir=right.personal.data_dir, _env_file=None)
        current = followup_templates.current_settings(session)
        assert '{company_name}' in current['subject_template']
        assert '{signature}' in current['motivation_letter_template']
        assert current['notifications_enabled'] is False
        assert current['revision'] == 5
        preview = work.proposed_message(session, app_id, followup_id, settings)
        assert preview['subject']['text'] == 'Follow-up: Engineer at Acme'
        assert 'Private Candidate' in preview['body']['text']
        letter = motivation_letters.context(session, app_id, settings)
        assert letter['body'] == 'Dear Acme, I want to be your Engineer. Private Candidate'
        assert session.get(FollowUp, followup_id).approved_revision is None
    assert b'Private Candidate' not in b''.join(raw for _, raw in cloud.files.values())
    before = len(cloud.files)
    with Session(right.engine) as session:
        record = session.get(GeneralSettings, 1)
        record.values = {**record.values, 'motivation_letter_template': 'Mobile letter for {company_name}. {signature}'}
        session.commit()
    run(right, left, right, left)
    with Session(left.engine) as session:
        assert followup_templates.current_settings(session)['motivation_letter_template'].startswith('Mobile letter')
    assert len(cloud.files) == before + 1


def test_competing_templates_keep_local_versions_and_can_be_resolved(replicas):
    from app import followup_templates
    from app.models import GeneralSettings
    left, right, _ = pair(replicas)
    with Session(left.engine) as session:
        session.add(GeneralSettings(id=1, values={'signature': 'Initial signature'}, revision=1)); session.commit()
    run(left, right)
    for replica, value in ((left, 'Desktop signature'), (right, 'Phone signature')):
        with Session(replica.engine) as session:
            record = session.get(GeneralSettings, 1)
            record.values = {**record.values, 'signature': value}; session.commit()
    run(left, right, left)
    with Session(right.engine) as session:
        assert followup_templates.current_settings(session)['signature'] == 'Phone signature'
    conflict = next(item for item in right.personal.conflicts() if item['key'].startswith('templates:'))
    assert {version['preview'].split('\n', 1)[0] for version in conflict['versions']} == {'Signature: Desktop signature', 'Signature: Phone signature'}
    right.personal.resolve(conflict['key'], conflict['heads'], 'local')
    run(right, left)
    with Session(left.engine) as session:
        assert followup_templates.current_settings(session)['signature'] == 'Phone signature'


def test_application_cvs_and_discovered_contacts_arrive_without_transferring_approval(replicas):
    left, right, _ = pair(replicas)
    entity_id = create_application(left)
    folder = left.personal.data_dir / 'documents' / entity_id
    folder.mkdir(parents=True)
    cv = folder / 'My private CV.txt'
    cv.write_text('Application-specific CV evidence', encoding='utf-8')
    with Session(left.engine) as session:
        document = ApplicationDocument(application_id=entity_id, type=DocumentType.CV, filename=cv.name, storage_path=str(cv))
        candidate = RecipientCandidate(application_id=entity_id, context={'company': 'Company'},
            value={'name': 'Published Contact', 'email': 'contact@example.invalid', 'source_url': 'https://company.example/team',
                   'requires_review': False, 'contact_priority': {'outreach_eligible': True}, 'investigation_id': 'device-local-proof'})
        session.add_all([document, candidate]); session.commit()
        document_id, candidate_id = document.id, candidate.id
    enable(left, right)
    run(left, right)
    with Session(right.engine) as session:
        imported = session.get(ApplicationDocument, document_id)
        assert imported.storage_path != str(cv)
        assert Path(imported.storage_path).is_relative_to(right.personal.data_dir / 'documents')
        assert Path(imported.storage_path).read_bytes() == cv.read_bytes()
        assert tailoring_evidence(session, entity_id, right.personal.data_dir)[0]['text'] == 'Application-specific CV evidence'
        contact = session.get(RecipientCandidate, candidate_id)
        assert contact.value['email'] == 'contact@example.invalid'
        assert contact.value['source_url'] == 'https://company.example/team'
        assert contact.value['requires_review'] and contact.value['stale']
        assert contact.value['contact_priority']['outreach_eligible'] is False
        assert 'investigation_id' not in contact.value
        from app.contact_autofill import contact_suggestions
        suggestions = contact_suggestions(session)
        assert suggestions[0]['contact_email'] == 'contact@example.invalid'
        assert suggestions[0]['source_url'] == 'https://company.example/team'
        assert suggestions[0]['requires_review'] is True
    run(right, left)
    with Session(left.engine) as session:
        assert session.get(RecipientCandidate, candidate_id).value['requires_review'] is False


def test_disjoint_contact_edits_merge_and_competing_cv_edits_require_review(replicas):
    left, right, _ = pair(replicas)
    entity_id = create_application(left, contact_email='first@example.invalid', phone_number='+33123456789')
    resume(left, 'Original CV')
    enable(left, right); run(left, right)
    update(left, entity_id, contact_email='updated@example.invalid')
    update(right, entity_id, phone_number='+33987654321')
    run(left, right, left)
    for replica in (left, right):
        with Session(replica.engine) as session:
            row = session.get(Application, entity_id)
            assert (row.contact_email, row.phone_number) == ('updated@example.invalid', '+33987654321')
    resume(left, 'Desktop CV revision')
    resume(right, 'Phone CV revision')
    run(left, right, left)
    assert general_resume(left.personal.data_dir)['text'] == 'Desktop CV revision'
    assert general_resume(right.personal.data_dir)['text'] == 'Phone CV revision'
    conflict = right.personal.conflicts()[0]
    assert right.personal.status()['conflicts'] == 1
    with pytest.raises(ValueError, match='changed'):
        right.personal.resolve(conflict['key'], [str(uuid4())], 'local')
    right.personal.resolve(conflict['key'], conflict['heads'], 'local')
    run(right, left)
    assert general_resume(left.personal.data_dir)['text'] == 'Phone CV revision'
    assert left.personal.status()['conflicts'] == 0


def test_uncertain_upload_reconciles_its_durable_ciphertext_without_duplicate_edits(replicas):
    left, right, private = pair(replicas)
    resume(left, 'Saved CV')
    enable(left, right)
    private.lose_upload_response = True
    assert left.run(manual=True)['error']
    assert left.personal.status()['pending_uploads'] == 1
    before = dict(private.files)
    run(left, right)
    assert private.files == before
    assert general_resume(right.personal.data_dir)['text'] == 'Saved CV'
    assert left.personal.status()['pending_uploads'] == 0


def test_tampering_preserves_the_receiving_devices_local_data(replicas):
    left, right, private = pair(replicas)
    resume(left, 'Desktop private data')
    enable(left, right); run(left)
    file_id = next(iter(private.files))
    name, raw = private.files[file_id]
    value = json.loads(raw); value['header']['entity_id'] = str(uuid4())
    private.files[file_id] = (name, json.dumps(value).encode())
    assert right.run(manual=True)['error']
    assert general_resume(right.personal.data_dir) is None
    assert right.personal.status()['error']


def test_disabling_personal_sync_leaves_pending_edits_local(replicas):
    left, right, private = pair(replicas)
    resume(left, 'First CV'); enable(left, right); run(left, right)
    before = dict(private.files)
    left.personal.configure(False)
    resume(left, 'New local CV')
    run(left)
    assert private.files == before
    assert general_resume(right.personal.data_dir)['text'] == 'First CV'


def test_saved_followup_recipients_sync_for_autofill_without_message_or_approval(replicas):
    left, right, private = pair(replicas)
    entity_id = create_application(left)
    with Session(left.engine) as session:
        followup = FollowUp(application_id=entity_id, sequence_number=1, due_at=datetime(2026, 12, 20),
            status=FollowUpStatus.READY, recipient_email='saved@example.invalid', recipient_name='Saved Contact',
            recipient_source_url='https://company.example/hiring', subject='Private subject', body='Private message body', approved_revision=1)
        session.add(followup); session.commit(); followup_id = followup.id
    enable(left, right); run(left, right)
    with Session(right.engine) as session:
        row = session.get(FollowUp, followup_id)
        assert row.recipient_email == 'saved@example.invalid' and row.recipient_name == 'Saved Contact'
        assert row.body != 'Private message body' and row.approved_revision is None
        from app.contact_autofill import contact_suggestions
        assert contact_suggestions(session)[0]['contact_email'] == 'saved@example.invalid'
    wire = b''.join(value for _, value in private.files.values())
    assert b'Private message' not in wire and b'saved@example.invalid' not in wire
    with Session(left.engine) as session:
        workspace = session.get(SyncWorkspace, 1)
        key = left._key(workspace)
        contents = [open_extended(value, key, workspace.workspace_id)[1] for _, value in private.files.values()]
    assert 'Private subject' not in json.dumps(contents) and 'Private message body' not in json.dumps(contents)


def test_clear_contacts_and_cv_removal_propagate_with_a_local_cv_recovery_copy(replicas):
    left, right, _ = pair(replicas)
    entity_id = create_application(left, contact_email='private@example.invalid')
    resume(left, 'Keep a recovery copy'); enable(left, right); run(left, right)
    update(left, entity_id, contact_email=None, contact_name=None, phone_number=None)
    (left.personal.data_dir / 'documents' / '_general_resume.json').unlink()
    run(left, right)
    with Session(right.engine) as session:
        assert session.get(Application, entity_id).contact_email is None
    assert general_resume(right.personal.data_dir) is None
    assert list((right.personal.data_dir / 'documents' / '_resume_history').glob('*.json'))


def test_many_contacts_share_a_few_encrypted_network_bundles(replicas):
    left, right, private = pair(replicas)
    entity_id = create_application(left)
    with Session(left.engine) as session:
        session.add_all(RecipientCandidate(application_id=entity_id, context={},
            value={'name': 'Published Contact', 'email': f'person{index}@example.invalid'}) for index in range(120))
        session.commit()
    enable(left, right); run(left, right)
    assert len(private.files) < 10
    with Session(right.engine) as session:
        assert len(list(session.scalars(select(RecipientCandidate)))) == 120


def test_authenticated_but_invalid_bundle_never_partially_applies_a_cv(replicas):
    from app.sync.selective_crypto import seal_extended

    left, right, private = pair(replicas)
    resume(left, 'Valid private CV'); enable(left, right); run(left)
    file_id = next(iter(private.files))
    name, raw = private.files[file_id]
    with Session(left.engine) as session:
        workspace = session.get(SyncWorkspace, 1)
        key = left._key(workspace)
        header, data = open_extended(raw, key, workspace.workspace_id)
        data['events'].append({'event_id': str(uuid4()), 'entity_id': str(uuid4()), 'kind': 'application',
            'parents': [], 'changes': {'contact_name': 'Contact', 'body': 'Must never enter this channel'}})
        private.files[file_id] = (name, seal_extended(workspace.workspace_id, header['object_id'], header['entity_id'],
            'bundle', {}, data, key))
    assert right.run(manual=True)['error']
    assert general_resume(right.personal.data_dir) is None
