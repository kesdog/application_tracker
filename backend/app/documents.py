from pathlib import Path
from uuid import uuid4
import hashlib
import base64
import json
import os
import re
from io import BytesIO
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile
from xml.etree import ElementTree

from fastapi import UploadFile
from defusedxml import ElementTree as safe_xml
from defusedxml.common import DefusedXmlException
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from app.activity import record_audit, record_event
from app.applications import ApplicationNotFound, InvalidApplication, get_application
from app.models import ActorType, ApplicationDocument, DocumentType, LibraryDocument

MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def _clean_filename(value: str | None) -> str:
    filename = Path((value or "").replace("\\", "/")).name.strip()
    filename = re.sub(r'[\x00-\x1f\x7f<>:"|?*]', '_', filename).rstrip('. ')
    if not filename or filename in {".", ".."}:
        raise InvalidApplication("Provide a document filename")
    if len(filename) > 500:
        raise InvalidApplication("Document filename must be 500 characters or fewer")
    return filename


def list_documents(session: Session, application_id: str) -> list[ApplicationDocument]:
    get_application(session, application_id)
    return list(session.scalars(
        select(ApplicationDocument)
        .where(ApplicationDocument.application_id == application_id)
        .order_by(ApplicationDocument.created_at.desc(), ApplicationDocument.id.desc())
    ))


def create_document(
    session: Session,
    application_id: str,
    document_type: DocumentType,
    data_dir: Path,
    *,
    upload: UploadFile | None = None,
    filename: str | None = None,
    external_reference: str | None = None,
    actor_type: ActorType = ActorType.HUMAN,
    actor_reference: str | None = None,
) -> ApplicationDocument:
    get_application(session, application_id)
    reference = external_reference.strip() if external_reference else None
    has_upload = upload is not None and bool(upload.filename)
    if has_upload == bool(reference):
        raise InvalidApplication("Provide either one uploaded file or one external/local reference")

    display_name = _clean_filename(upload.filename if has_upload else filename)
    if has_upload and document_type == DocumentType.COVER_LETTER:
        from app.letter_files import MAX_LETTER_BYTES, sanitize
        raw = sanitize(upload.file.read(MAX_LETTER_BYTES + 1), display_name)
        upload = UploadFile(filename=display_name, file=BytesIO(raw))
    stored_path: Path | None = None
    if has_upload:
        directory = (data_dir / "documents" / application_id).resolve()
        directory.mkdir(parents=True, exist_ok=True)
        stored_path = directory / f"{uuid4().hex}_{display_name}"
        try:
            with stored_path.open("wb") as destination:
                total = 0
                while chunk := upload.file.read(1024 * 1024):
                    total += len(chunk)
                    if total > MAX_UPLOAD_BYTES:
                        raise InvalidApplication('Documents must be 20 MiB or smaller')
                    destination.write(chunk)
        except OSError:
            stored_path.unlink(missing_ok=True)
            raise InvalidApplication('The document could not be saved. Check available disk space and workspace permissions.') from None
        except Exception:
            stored_path.unlink(missing_ok=True)
            raise

    document = ApplicationDocument(
        application_id=application_id,
        type=document_type,
        filename=display_name,
        storage_path=str(stored_path) if stored_path else None,
        external_reference=reference,
    )
    session.add(document)
    session.flush()
    record_event(
        session, application_id, "DOCUMENT_ATTACHED", f"{document_type.value.replace('_', ' ').title()} attached: {display_name}",
        actor_type=actor_type, actor_reference=actor_reference, metadata={"document_id": document.id},
    )
    record_audit(
        session, application_id, "DOCUMENT", document.id, "CREATE",
        new={"type": document_type.value, "filename": display_name, "external_reference": reference, "uploaded": has_upload},
        actor_type=actor_type, actor_reference=actor_reference,
    )
    try:
        session.commit()
    except Exception:
        if stored_path:
            stored_path.unlink(missing_ok=True)
        raise
    session.refresh(document)
    return document


def get_document(session: Session, application_id: str, document_id: str) -> ApplicationDocument:
    get_application(session, application_id)
    document = session.scalar(select(ApplicationDocument).where(
        ApplicationDocument.id == document_id,
        ApplicationDocument.application_id == application_id,
    ))
    if document is None:
        raise ApplicationNotFound("Document not found for this application")
    return document


def uploaded_path(session: Session, application_id: str, document_id: str, data_dir: Path) -> tuple[Path, str]:
    document = get_document(session, application_id, document_id)
    if not document.storage_path:
        raise ApplicationNotFound("This document is a reference and has no uploaded file")
    root = (data_dir / "documents").resolve()
    path = Path(document.storage_path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ApplicationNotFound("Uploaded document file not found")
    return path, document.filename


def tailoring_evidence(session: Session, application_id: str, data_dir: Path, *, document_types: set[DocumentType] | None = None) -> list[dict]:
    """Read bounded text from this application's uploaded CVs and letters on request.

    Linked references are deliberately not fetched: they may be private, local paths,
    or require credentials. Missing and image-only documents remain explicit.
    """
    evidence = []
    rows = list_documents(session, application_id)
    if document_types is not None:
        rows = [row for row in rows if row.type in document_types]
    selected = rows[:6]
    # Do not let many versions of one document hide the only other type.
    for kind in DocumentType:
        if selected and not any(document.type == kind for document in selected):
            alternative = next((document for document in rows if document.type == kind), None)
            if alternative:
                selected[-1] = alternative
    for document in selected:
        entry = {'id': document.id, 'type': document.type.value, 'filename': document.filename,
                 'reference': document.external_reference, 'status': 'reference', 'text': '', 'truncated': False}
        if not document.storage_path:
            evidence.append(entry)
            continue
        try:
            path, _ = uploaded_path(session, application_id, document.id, data_dir)
            if path.stat().st_size > MAX_UPLOAD_BYTES:
                entry['status'] = 'too_large'
                evidence.append(entry)
                continue
            entry.update(extract_evidence(path.read_bytes(), document.filename))
        except ApplicationNotFound:
            entry['status'] = 'missing'
        except (OSError, UnicodeError, ValueError, KeyError, TypeError, EOFError,
                BadZipFile, ElementTree.ParseError, DefusedXmlException, PdfReadError):
            entry['status'] = 'unreadable'
        evidence.append(entry)
    return evidence


def extract_evidence(raw: bytes, filename: str) -> dict:
    result = {'sha256': hashlib.sha256(raw).hexdigest(), 'text': '', 'truncated': False}
    try:
        suffix = Path(filename).suffix.lower()
        if suffix in ('.txt', '.md'):
            content = raw.decode('utf-8-sig')
        elif suffix == '.docx':
            with ZipFile(BytesIO(raw)) as archive:
                member = archive.getinfo('word/document.xml')
                if member.file_size > 2 * 1024 * 1024:
                    raise ValueError('Document XML too large')
                xml = safe_xml.fromstring(archive.read(member))
                ns = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
                content = '\n'.join(''.join(node.text or '' for node in para.iter(ns + 't')) for para in xml.iter(ns + 'p'))
        elif suffix == '.pdf':
            reader = PdfReader(BytesIO(raw))
            if reader.is_encrypted:
                return {**result, 'status': 'encrypted'}
            content = '\n'.join(page.extract_text() or '' for page in reader.pages[:30])
            result['truncated'] = len(reader.pages) > 30
        else:
            return {**result, 'status': 'unsupported'}
        content = content.strip()
        return {**result, 'text': content[:20000], 'truncated': result['truncated'] or len(content) > 20000,
                'status': 'available' if content else 'no_text'}
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, EOFError,
            BadZipFile, ElementTree.ParseError, DefusedXmlException, PdfReadError):
        return {**result, 'status': 'unreadable'}


def list_library_documents(session: Session) -> list[LibraryDocument]:
    return list(session.scalars(select(LibraryDocument).order_by(
        LibraryDocument.created_at.desc(), LibraryDocument.id.desc())))


def add_library_document(session: Session, document_type: DocumentType, upload: UploadFile) -> LibraryDocument:
    filename = _clean_filename(upload.filename)
    if Path(filename).suffix.lower() not in {'.pdf', '.docx', '.txt', '.md'}:
        raise InvalidApplication('Upload a PDF, DOCX, UTF-8 text or Markdown document.')
    raw = upload.file.read(MAX_UPLOAD_BYTES + 1)
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise InvalidApplication('The document must be non-empty and no larger than 20 MiB.')
    if document_type == DocumentType.COVER_LETTER:
        from app.letter_files import sanitize
        raw = sanitize(raw, filename)
    evidence = extract_evidence(raw, filename)
    if evidence['status'] == 'unreadable':
        raise InvalidApplication('This file could not be read. Check the format and upload it again.')
    document = LibraryDocument(
        type=document_type, filename=filename, size_bytes=len(raw), content=raw,
        status=evidence['status'], sha256=evidence['sha256'], extracted_text=evidence['text'],
        truncated=evidence['truncated'],
    )
    session.add(document)
    session.commit()
    session.refresh(document)
    return document


def get_library_document(session: Session, document_id: str, *, with_content: bool = False) -> LibraryDocument:
    query = select(LibraryDocument).where(LibraryDocument.id == document_id)
    if with_content:
        query = query.options(undefer(LibraryDocument.content))
    document = session.scalar(query)
    if document is None:
        raise ApplicationNotFound('Document not found in your library')
    return document


def library_evidence(session: Session, ids: list[str]) -> list[dict]:
    if not ids:
        return []
    rows = list(session.scalars(
        select(LibraryDocument).options(undefer(LibraryDocument.extracted_text)).where(LibraryDocument.id.in_(ids))
        .order_by(LibraryDocument.id)))
    if len(rows) != len(ids) or any(row.status != 'available' for row in rows):
        raise InvalidApplication('A selected document is missing or has no readable text. Refresh your selection.')
    return [{'id': row.id, 'scope': 'library', 'type': row.type.value, 'filename': row.filename,
             'sha256': row.sha256, 'status': row.status, 'truncated': row.truncated, 'text': row.extracted_text}
            for row in rows]


def general_resume(data_dir: Path) -> dict | None:
    path = data_dir / 'documents' / '_general_resume.json'
    if not path.is_file():
        return None
    try:
        if path.stat().st_size > MAX_UPLOAD_BYTES * 2:
            raise ValueError()
        record = json.loads(path.read_text(encoding='utf-8'))
        filename = _clean_filename(record['filename'])
        raw = base64.b64decode(record['data'], validate=True)
        if len(raw) > MAX_UPLOAD_BYTES:
            raise ValueError()
        return {'id': 'general-resume', 'type': 'CV', 'scope': 'general', 'filename': filename,
                'reference': None, **extract_evidence(raw, filename)}
    except (OSError, ValueError, KeyError, TypeError):
        return {'id': 'general-resume', 'type': 'CV', 'scope': 'general', 'filename': 'Resume',
                'reference': None, 'status': 'unreadable', 'text': '', 'truncated': False}


def save_general_resume(data_dir: Path, upload: UploadFile) -> dict:
    from app.resume_storage import resume_lock
    with resume_lock(data_dir):
        return _save_general_resume(data_dir, upload)


def _save_general_resume(data_dir: Path, upload: UploadFile) -> dict:
    filename = _clean_filename(upload.filename)
    if Path(filename).suffix.lower() not in {'.pdf', '.docx', '.txt', '.md'}:
        raise InvalidApplication('Upload a PDF, DOCX, UTF-8 text or Markdown resume')
    raw = upload.file.read(MAX_UPLOAD_BYTES + 1)
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise InvalidApplication('The resume must be non-empty and no larger than 20 MiB')
    entry = extract_evidence(raw, filename)
    if entry['status'] != 'available':
        raise InvalidApplication('The resume has no readable text. Upload a readable PDF, DOCX or text file.')
    directory = data_dir / 'documents'
    directory.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=directory, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump({'filename': filename, 'data': base64.b64encode(raw).decode('ascii')}, stream)
        os.replace(temporary, directory / '_general_resume.json')
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
    return {'filename': filename, 'status': entry['status'], 'truncated': entry['truncated']}
