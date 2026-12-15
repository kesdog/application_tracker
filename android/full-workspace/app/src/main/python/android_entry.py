"""Android native host entry; workspace data and bundled code have separate paths."""
import json
import os

_runtime = None


def start(project_root, data_dir, native_google, native_secrets):
    global _runtime
    if _runtime is not None:
        return
    # Migrations and Alembic configuration are copied from APK assets, never from user data.
    os.environ['APP_PROJECT_ROOT'] = str(project_root)
    from app.android_runtime import AndroidWorkspaceRuntime
    _runtime = AndroidWorkspaceRuntime(str(data_dir), native_google=native_google, native_secrets=native_secrets)


def request(method, target, body, content_type):
    if _runtime is None:
        raise RuntimeError('Workspace has not started')
    timeout = 180 if str(target) in {'/api/android/google/connect', '/api/android/google/setup-sync'} or str(target).startswith('/api/sync/') else 30
    return json.dumps(_runtime.request(str(method), str(target), str(body), str(content_type), timeout=timeout))


def stop():
    global _runtime
    if _runtime is not None:
        _runtime.close()
        _runtime = None
