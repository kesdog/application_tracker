"""Optional Windows startup checks and explicit, verified installer handoff."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from urllib.parse import urlsplit
import urllib.request

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app import __version__
from app.config import PROJECT_ROOT
from app.update_protocol import verify_feed, version_key


class ReleaseRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        validate_download_url(new_url)
        return super().redirect_request(request, fp, code, message, headers, new_url)


def validate_download_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.username or parsed.password or parsed.port not in {None, 443} or parsed.hostname not in {
        'github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com'}:
        raise ValueError('Untrusted update download origin')


def open_release(url):
    validate_download_url(url)
    return urllib.request.build_opener(ReleaseRedirects()).open(url, timeout=30)


class DesktopUpdates:
    def __init__(self, settings, stop, *, fetch=open_release, launch=subprocess.Popen, executable=None, enabled=None):
        self.settings, self.stop, self.fetch, self.launch = settings, stop, fetch, launch
        self.executable = Path(executable or sys.executable).resolve()
        self.enabled = (sys.platform == 'win32' and getattr(sys, 'frozen', False)) if enabled is None else enabled
        self.guard = threading.Lock()
        self.offer = None
        self.busy = False
        self.error = ''
        try:
            if (settings.app_data_dir / 'update-error.json').is_file():
                self.error = 'The update could not be installed. Your data was preserved.'
        except OSError:
            pass
        self.preferences = settings.app_data_dir / 'update-preferences.json'
        try:
            self.skipped = json.loads(self.preferences.read_text()).get('skip', '')
        except (OSError, ValueError, TypeError):
            self.skipped = ''

    def start(self):
        if self.enabled:
            threading.Thread(target=self.check, name='tracker-update-check', daemon=True).start()

    def check(self):
        try:
            key = json.loads((PROJECT_ROOT / 'packaging/update-public-key.json').read_text())['public_key']
            url = 'https://github.com/kesdog/application_tracker/releases/latest/download/updates-desktop-windows-x64.json'
            with self.fetch(url) as response:
                raw = response.read(65537)
            if len(raw) > 65536:
                raise ValueError('Update feed is too large')
            payload = verify_feed(json.loads(raw), key, 'desktop', 'windows', 'x64')
            if version_key(payload['version']) > version_key(__version__) and payload['version'] != self.skipped:
                with self.guard:
                    self.offer = payload
        except Exception:
            # Offline, no release, or an invalid signature must leave local use available.
            return

    def status(self):
        with self.guard:
            return {'version': self.offer['version'] if self.offer else None, 'busy': self.busy, 'error': self.error}

    def action(self, action, version):
        with self.guard:
            if not self.enabled or self.busy or not self.offer or self.offer['version'] != version:
                raise ValueError('This update offer is no longer available')
            if action == 'install':
                self.busy = True
                threading.Thread(target=self.install, args=(self.offer,), name='tracker-update-install', daemon=True).start()
            elif action in {'later', 'skip'}:
                if action == 'skip':
                    self.preferences.write_text(json.dumps({'skip': version}))
                    self.skipped = version
                self.offer = None
            else:
                raise ValueError('Unknown update action')

    def install(self, payload):
        try:
            directory = self.settings.app_data_dir / 'updates'
            directory.mkdir(exist_ok=True)
            destination = directory / payload['artifact']['name']
            # Never follow a pre-existing update-cache symlink when writing executable bytes.
            if directory.is_symlink() or destination.is_symlink():
                raise ValueError('Unsafe update cache')
            expected = payload['artifact']
            digest = hashlib.sha256(); size = 0
            with self.fetch(expected['url']) as response, destination.open('wb') as output:
                while chunk := response.read(65536):
                    size += len(chunk)
                    if size > expected['size']:
                        raise ValueError('Update exceeds its signed size')
                    digest.update(chunk); output.write(chunk)
            if size != expected['size'] or digest.hexdigest() != expected['sha256']:
                raise ValueError('Update checksum does not match its signed manifest')
            helper = PROJECT_ROOT / 'packaging/windows/apply-update.ps1'
            backup = self.settings.app_data_dir.parent / ('ApplicationTracker-backup-' + payload['version'] + '-' + str(os.getpid()))
            # A separate OS helper waits for clean shutdown, backs up with this old
            # executable, runs the user-scoped installer and restarts the same workspace.
            self.launch(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(helper),
                '-TrackerProcessId', str(os.getpid()), '-Executable', str(self.executable), '-Installer', str(destination),
                '-ExpectedHash', expected['sha256'], '-DataDirectory', str(self.settings.app_data_dir),
                '-BackupDirectory', str(backup), '-Port', str(self.settings.app_port), '-ExpectedVersion', payload['version']],
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            self.stop()
        except Exception:
            with self.guard:
                self.busy = False
                self.error = 'The update could not be installed. Your data was preserved.'


def update_router(service, address):
    router = APIRouter()

    class Action(BaseModel):
        action: str
        version: str

    @router.get('/api/desktop-update')
    def status():
        return service.status()

    @router.post('/api/desktop-update')
    def act(data: Action, request: Request):
        if request.headers.get('origin') != address or request.headers.get('authorization'):
            raise HTTPException(403, 'Use the local desktop window to choose an update')
        try:
            service.action(data.action, data.version)
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        return service.status()

    return router
