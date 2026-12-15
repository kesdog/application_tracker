import json
from types import SimpleNamespace

import httpx
import pytest

from app.android_bridge import AndroidLocalBridge
from app.authorized_api import AuthorizedRequestError
from app.android_google_sync import AndroidGoogleDrive, google_error_codes


@pytest.mark.asyncio
@pytest.mark.parametrize('kind', ['authorization', 'setup_required', 'unexpected'])
async def test_failed_setup_returns_safe_diagnostics_without_credentials(kind):
    def setup(*, progress):
        progress('account_recovery')
        if kind == 'unexpected':
            raise RuntimeError('private-token person@example.test document contents')
        raise AuthorizedRequestError(kind, status=403)

    google = SimpleNamespace(status=lambda: {'connected': True, 'email': 'person@example.test'},
                             last_request={'operation': 'list', 'status': 403, 'code': 'authorization', 'reasons': ['insufficientPermissions']})
    sync = SimpleNamespace(setup_from_account=setup, status=lambda: {'initialized': False})
    async with httpx.AsyncClient() as client:
        bridge = AndroidLocalBridge(client, google=google, sync=sync)
        response = await bridge.request('POST', '/api/android/google/setup-sync')
        assert response.status_code == 409
        assert response.json()['step'] == 'account_recovery'
        assert response.json()['code'] == kind
        assert 'Google Drive: HTTP 403 · insufficientPermissions' in response.json()['detail']
        report = await bridge.request('GET', '/api/android/google/diagnostics')
        assert report.status_code == 200 and report.headers['cache-control'] == 'no-store'
        assert report.json()['events'][-1]['code'] == kind
        assert report.json()['provider']['status'] == 403
        public = json.dumps([response.json(), report.json()])
        assert 'private-token' not in public and 'person@example.test' not in public and 'document contents' not in public


def test_original_google_machine_codes_are_preserved_without_its_message():
    response = httpx.Response(403, json={'error': {'code': 403, 'status': 'PERMISSION_DENIED',
        'message': 'private-token person@example.test', 'errors': [{'reason': 'insufficientPermissions'}],
        'details': [{'reason': 'ACCESS_TOKEN_SCOPE_INSUFFICIENT', 'metadata': {'token': 'private-token'}}]}})
    result = google_error_codes(response)
    assert result == {'google_status': 'PERMISSION_DENIED', 'reasons': ['ACCESS_TOKEN_SCOPE_INSUFFICIENT', 'insufficientPermissions']}
    assert 'private-token' not in json.dumps(result) and 'person@example.test' not in json.dumps(result)


def test_native_google_status_is_shown_without_exception_contents():
    class Native:
        def authorize(self, _interactive):
            raise RuntimeError('private-token person@example.test')
        def getLastErrorCode(self):
            return 10
    google = AndroidGoogleDrive(Native())
    with pytest.raises(ValueError, match='Google Play services code 10') as error:
        google.connect()
    assert 'private-token' not in str(error.value)
    assert google.last_request['native_status'] == 10
