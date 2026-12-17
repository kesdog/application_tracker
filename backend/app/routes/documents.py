"""Documents HTTP routes; domain behavior is delegated to app services."""
from urllib.parse import quote
from fastapi import Depends, FastAPI, File, Form, Request, Response, UploadFile, APIRouter
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from app.config import Settings
from app import documents
from app.document_schemas import DocumentRead, LibraryDocumentRead
from app.models import DocumentType
from app.routes.dependencies import get_session, human_document_access


def create_router(application: FastAPI, settings: Settings) -> APIRouter:
    routes = APIRouter()
    hosted = settings.app_mode == "hosted"

    @routes.get("/api/applications/{application_id}/documents", response_model=list[DocumentRead])
    def list_documents(application_id: str, session: Session = Depends(get_session)):
        return documents.list_documents(session, application_id)

    @routes.post("/api/applications/{application_id}/documents", response_model=DocumentRead, status_code=201)
    def create_document(
        application_id: str,
        document_type: DocumentType = Form(),
        filename: str | None = Form(default=None),
        external_reference: str | None = Form(default=None),
        file: UploadFile | None = File(default=None),
        session: Session = Depends(get_session),
    ):
        return documents.create_document(
            session, application_id, document_type, settings.app_data_dir,
            upload=file, filename=filename, external_reference=external_reference,
        )

    @routes.get("/api/applications/{application_id}/documents/{document_id}/content")
    def download_document(application_id: str, document_id: str, session: Session = Depends(get_session)):
        path, filename = documents.uploaded_path(session, application_id, document_id, settings.app_data_dir)
        return FileResponse(path, filename=filename)

    @routes.get('/api/documents', response_model=list[LibraryDocumentRead], dependencies=[Depends(human_document_access)])
    def document_library(session: Session = Depends(get_session)):
        return documents.list_library_documents(session)

    @routes.post('/api/documents', response_model=LibraryDocumentRead, status_code=201,
                      dependencies=[Depends(human_document_access)])
    def upload_library_document(document_type: DocumentType = Form(), file: UploadFile = File(),
                                session: Session = Depends(get_session)):
        return documents.add_library_document(session, document_type, file)

    @routes.get('/api/documents/{document_id}/content', dependencies=[Depends(human_document_access)])
    def download_library_document(document_id: str, session: Session = Depends(get_session)):
        document = documents.get_library_document(session, document_id, with_content=True)
        return Response(document.content, media_type='application/octet-stream', headers={
            'Content-Disposition': f"attachment; filename*=UTF-8''{quote(document.filename, safe='')}",
            'X-Content-Type-Options': 'nosniff',
        })

    @routes.delete('/api/documents/{document_id}', status_code=204, dependencies=[Depends(human_document_access)])
    def remove_library_document(document_id: str, session: Session = Depends(get_session)):
        session.delete(documents.get_library_document(session, document_id))
        session.commit()
        return Response(status_code=204)

    @routes.get('/api/settings/general-resume')
    def read_general_resume(request: Request):
        human_document_access(request)
        entry = documents.general_resume(settings.app_data_dir)
        return {key: entry[key] for key in ('filename', 'status', 'truncated')} if entry else None

    @routes.post('/api/settings/general-resume')
    def upload_general_resume(request: Request, file: UploadFile = File()):
        human_document_access(request)
        return documents.save_general_resume(settings.app_data_dir, file)

    @routes.delete('/api/settings/general-resume')
    def remove_general_resume(request: Request):
        human_document_access(request)
        from app.resume_storage import resume_lock
        with resume_lock(settings.app_data_dir):
            (settings.app_data_dir / 'documents' / '_general_resume.json').unlink(missing_ok=True)
        return {'removed': True}


    return routes
