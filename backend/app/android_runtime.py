"""Thread-owned Android workspace runtime; transport remains inside the process.

This module does not authenticate callers. An Android host must expose it only
through a main-frame, origin-restricted native bridge, not a network listener.
"""
import asyncio
import base64
import binascii
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path
import threading

from app.android_bridge import open_android_local_bridge


class AndroidWorkspaceRuntime:
    """Keep the full local ASGI workspace alive across calls from a native host."""

    def __init__(self, data_dir: str | Path, startup_timeout: float = 30, native_google=None, native_secrets=None):
        self._data_dir = Path(data_dir)
        if not self._data_dir.is_absolute():
            raise ValueError('Android workspace data directory must be absolute')
        self._ready = threading.Event()
        self._abandoned = threading.Event()
        self._startup_error: BaseException | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop: asyncio.Event | None = None
        self._bridge = None
        self._native_google, self._native_secrets = native_google, native_secrets
        self._thread = threading.Thread(target=self._run, name='tracker-android-workspace', daemon=True)
        self._thread.start()
        if not self._ready.wait(startup_timeout):
            self._abandoned.set()
            if self._loop and self._stop:
                self._loop.call_soon_threadsafe(self._stop.set)
            raise TimeoutError('Android workspace startup did not complete')
        if self._startup_error:
            raise RuntimeError('Android workspace could not start') from self._startup_error

    def _run(self):
        try:
            asyncio.run(self._serve())
        except BaseException as error:
            self._startup_error = error
            self._ready.set()

    async def _serve(self):
        self._loop = asyncio.get_running_loop()
        self._stop = asyncio.Event()
        async with open_android_local_bridge(self._data_dir, self._native_google, self._native_secrets) as bridge:
            if self._abandoned.is_set():
                return
            self._bridge = bridge
            self._ready.set()
            await self._stop.wait()
            self._bridge = None

    def request(self, method: str, target: str, body_base64: str = '',
                content_type: str = '', timeout: float = 30) -> dict:
        """Return a binary-safe response to a trusted native caller.

        Cancellation or timeout does not imply a write was rolled back. Callers
        must report an uncertain result and never automatically replay writes.
        """
        if not self._loop or not self._thread.is_alive() or not self._bridge:
            raise RuntimeError('Android workspace is not running')
        if len(body_base64) > 32 * 1024 * 1024:
            raise ValueError('Request exceeds the Android bridge size limit')
        try:
            body = base64.b64decode(body_base64, validate=True)
        except (binascii.Error, ValueError) as error:
            raise ValueError('Request body is not valid base64') from error
        operation = self._bridge.request(method, target, body=body, content_type=content_type or None)
        try:
            future = asyncio.run_coroutine_threadsafe(operation, self._loop)
        except RuntimeError:
            # Shutdown may race a native call; do not leak an unawaited coroutine.
            operation.close()
            raise RuntimeError('Android workspace is not running') from None
        try:
            response = future.result(timeout)
        except FutureTimeout as error:
            future.cancel()
            raise TimeoutError('Request timed out; its result may be unknown') from error
        # httpx may decompress response bytes; never return stale transfer headers.
        headers = [(key, value) for key, value in response.headers.multi_items()
                   if key.lower() not in {'content-length', 'content-encoding', 'transfer-encoding', 'set-cookie'}]
        return {'status': response.status_code, 'headers': headers,
                'body': base64.b64encode(response.content).decode('ascii')}

    def close(self, timeout: float = 30):
        if self._loop and self._stop and self._thread.is_alive():
            self._loop.call_soon_threadsafe(self._stop.set)
            self._thread.join(timeout)
            if self._thread.is_alive():
                raise TimeoutError('Android workspace shutdown did not complete')
