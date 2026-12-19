"""Thin human-only endpoints; agents keep their existing six permissions."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field

from app.sync.engine import SyncError
from app.sync.schemas import WireModel


class Initialize(WireModel):
    label: str = Field(min_length=1, max_length=100)
    recovery_export: str | None = Field(default=None, max_length=150)
    confirm_encrypted_google_storage: bool


class Resolve(WireModel):
    state: dict
    expected_heads: list[str] = Field(min_length=1, max_length=1000)


class PairPhone(WireModel):
    confirm_encrypted_google_storage: bool


class AccountSetup(PairPhone):
    label: str = Field(default='Desktop', min_length=1, max_length=100)


class PersonalSettings(WireModel):
    enabled: bool


class PersonalResolution(WireModel):
    expected_heads: list[str] = Field(min_length=1, max_length=1000)
    choice: str = Field(min_length=1, max_length=40)


class ProbeStart(WireModel):
    phone_client_id: str = Field(pattern=r'^[A-Za-z0-9_-]+\.apps\.googleusercontent\.com$', max_length=256)


class ProbeVerify(WireModel):
    probe_id: str = Field(min_length=20, max_length=100)
    phone_file_id: str = Field(pattern=r'^[A-Za-z0-9_-]+$', max_length=256)
    phone_batch_id: str = Field(pattern=r'^[0-9a-f-]{36}$')


class ProbeCleanup(WireModel):
    probe_id: str = Field(min_length=20, max_length=100)


def sync_router():
    router = APIRouter(prefix='/api/sync')

    def human(request: Request):
        if request.headers.get('authorization'):
            raise HTTPException(403, 'Use the human workspace session for sync management')
        owner = request.app.state.human_access.connection_owner(request)
        if owner is None:
            raise HTTPException(401, 'Sign in to manage sync')
        return request.app.state.sync

    @router.get('/status')
    def status(engine=Depends(human)):
        return engine.status()

    @router.get('/personal/status')
    def personal_status(engine=Depends(human)):
        return JSONResponse(engine.personal.status(), headers={'Cache-Control': 'no-store'})

    @router.put('/personal/settings')
    def personal_settings(data: PersonalSettings, request: Request, engine=Depends(human)):
        # Local-mode PUTs need the same origin check as connection POSTs.
        if request.headers.get('origin') != str(request.base_url).rstrip('/'):
            raise HTTPException(403, 'Manage CV and contact sync from this workspace')
        try:
            return engine.personal.configure(data.enabled)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None

    @router.get('/personal/conflicts')
    def personal_conflicts(engine=Depends(human)):
        return JSONResponse(engine.personal.conflicts(), headers={'Cache-Control': 'no-store'})

    @router.post('/personal/conflicts/{record_key}/resolve')
    def personal_resolve(record_key: str, data: PersonalResolution, engine=Depends(human)):
        try:
            return engine.personal.resolve(record_key, data.expected_heads, data.choice)
        except ValueError:
            # Validation errors can contain private CV/contact input values.
            raise HTTPException(409, 'This version could not be applied. Sync again and review the current versions.') from None

    @router.post('/initialize')
    def initialize(data: Initialize, engine=Depends(human)):
        if not data.confirm_encrypted_google_storage:
            raise HTTPException(422, 'Confirm storage of compact encrypted files in your Google account')
        try:
            return engine.initialize(data.label, data.recovery_export)
        except (SyncError, ValueError) as exc:
            raise HTTPException(409, str(exc)) from None

    @router.post('/pair-phone')
    def pair_phone(data: PairPhone, response: Response, engine=Depends(human)):
        if not data.confirm_encrypted_google_storage:
            raise HTTPException(422, 'Confirm storage of compact encrypted files in your Google account')
        response.headers['Cache-Control'] = 'no-store'
        try:
            return engine.prepare_phone()
        except (SyncError, ValueError) as exc:
            raise HTTPException(409, str(exc)) from None

    @router.post('/setup-account')
    def setup_account(data: AccountSetup, engine=Depends(human)):
        if not data.confirm_encrypted_google_storage:
            raise HTTPException(422, 'Confirm storage of compact encrypted files in your Google account')
        try:
            return engine.setup_from_account(data.label)
        except (SyncError, ValueError) as exc:
            raise HTTPException(409, str(exc)) from None

    @router.post('/probe/start')
    def probe_start(data: ProbeStart, request: Request, _engine=Depends(human)):
        try:
            return request.app.state.sync_probe.begin(data.phone_client_id)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None

    @router.post('/probe/verify')
    def probe_verify(data: ProbeVerify, request: Request, _engine=Depends(human)):
        try:
            return request.app.state.sync_probe.verify(data.probe_id, data.phone_file_id, data.phone_batch_id)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None

    @router.post('/probe/cleanup')
    def probe_cleanup(data: ProbeCleanup, request: Request, _engine=Depends(human)):
        try:
            return request.app.state.sync_probe.cleanup(data.probe_id)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None

    @router.post('/run')
    def run(engine=Depends(human)):
        result = engine.run(manual=True, wait=True)
        if result.get('initialized') and not result.get('error') and hasattr(engine.transport, 'save_account_recovery'):
            engine.enable_account_recovery()
        return result

    @router.get('/conflicts')
    def conflicts(engine=Depends(human)):
        return engine.conflicts()

    @router.post('/conflicts/{conflict_id}/resolve')
    def resolve(conflict_id: str, data: Resolve, engine=Depends(human)):
        try:
            return engine.resolve(conflict_id, data.state, data.expected_heads)
        except ValueError:
            raise HTTPException(409, 'Resolution is invalid or the conflict changed. Refresh and review every current branch.') from None

    return router
