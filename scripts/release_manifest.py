"""Bind release assets to their exact client and publish signed per-target feeds."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.update_protocol import canonical, validate_payload
from cryptography.hazmat.primitives import serialization

try:
    from .release_check import metadata
except ImportError:
    from release_check import metadata

TARGETS = {('windows', 'x64'), ('linux', 'x64'), ('android', 'universal')}


def describe(name, version):
    prefix = f'ApplicationTracker-{version}-'
    if name.startswith(prefix):
        target = name[len(prefix):]
        if target == 'windows-x64.exe':
            return {'client': 'desktop', 'platform': 'windows', 'architecture': 'x64', 'kind': 'installer'}
        if target == 'linux-x64.deb':
            return {'client': 'desktop', 'platform': 'linux', 'architecture': 'x64', 'kind': 'installer'}
        if target == 'android-universal.apk':
            return {'client': 'android', 'platform': 'android', 'architecture': 'universal', 'kind': 'installer'}
    if name == 'ApplicationTracker-phone.zip':
        return {'client': 'phone-web', 'platform': 'web', 'architecture': 'any', 'kind': 'static-site'}
    if name == 'ApplicationTracker-oci.json':
        return {'client': 'server', 'platform': 'linux', 'architecture': 'x64', 'kind': 'image-receipt'}
    return {'client': 'metadata', 'platform': 'none', 'architecture': 'none', 'kind': 'verification'}


def generate(directory, info, require_complete=False, signing_key=None, public_key=None):
    paths = sorted(p for p in directory.iterdir() if p.name.startswith('ApplicationTracker-'))
    if not paths or any(p.is_symlink() or not p.is_file() or not re.fullmatch(r'ApplicationTracker-[A-Za-z0-9_.-]+', p.name) for p in paths):
        raise ValueError('Release assets must be regular files with safe names')
    receipts = [json.loads(p.read_text()) for p in paths if p.name.endswith('.build.json')]
    for receipt in receipts:
        if any(receipt.get(key) != info[key] for key in ['version', 'commit', 'compact_sync']):
            raise ValueError('Release asset metadata does not match this commit/version')
    if require_complete:
        if len(receipts) != len(TARGETS) or {(r['os'], r['architecture']) for r in receipts} != TARGETS:
            raise ValueError('A required desktop or Android platform is missing from the release')
        if any(not r['signed_release'] for r in receipts if r['os'] in {'windows', 'android'}):
            raise ValueError('Public Windows and Android releases require signing')
        names = {p.name for p in paths}
        allowed = {'ApplicationTracker-phone.zip', 'ApplicationTracker-oci.json'}
        required = set(allowed)
        for target, architecture in TARGETS:
            prefix = f'ApplicationTracker-{info["version"]}-{target}-{architecture}'
            artifact = prefix + {'windows': '.exe', 'linux': '.deb', 'android': '.apk'}[target]
            required.update({artifact, prefix + '.build.json'})
            allowed.update({artifact, prefix + '.build.json'})
            if target == 'linux':
                allowed.add(prefix + '.tar.gz')
        if not required.issubset(names):
            raise ValueError('Missing required client release asset')
        if names - allowed:
            raise ValueError('Unexpected file in release artifacts')
    assets = []
    for path in paths:
        with path.open('rb') as handle:
            digest = hashlib.file_digest(handle, 'sha256').hexdigest()
        assets.append({'name': path.name, 'sha256': digest, 'size': path.stat().st_size, **describe(path.name, info['version'])})
    result = {**info, 'schema': 2, 'builds': receipts, 'assets': assets}
    feeds = []
    if signing_key:
        key = serialization.load_pem_private_key(signing_key, password=None)
        actual_public = base64.b64encode(key.public_key().public_bytes_raw()).decode()
        if actual_public != public_key:
            raise ValueError('Release signing key does not match installed client trust')
        # Prereleases remain downloadable artifacts, but never enter stable client feeds.
        if '-' not in info['version']:
            for asset in assets:
                if asset['kind'] != 'installer':
                    continue
                receipt = next((r for r in receipts if (r['os'], r['architecture']) == (asset['platform'], asset['architecture'])), None)
                if receipt is None or (asset['platform'] in {'windows', 'android'} and not receipt['signed_release']):
                    raise ValueError('Cannot advertise an unsigned or unverified installer')
                payload = {'schema': 1, 'client': asset['client'], 'platform': asset['platform'], 'architecture': asset['architecture'],
                    'version': info['version'], 'commit': info['commit'], 'channel': 'stable',
                    'package_id': receipt.get('package_id'), 'version_code': receipt.get('version_code', 0),
                    'artifact': {name: asset[name] for name in ['name', 'sha256', 'size']}}
                payload['artifact']['url'] = f'https://github.com/kesdog/application_tracker/releases/download/v{info["version"]}/{asset["name"]}'
                validate_payload(payload, asset['client'], asset['platform'], asset['architecture'])
                envelope = {'payload': base64.b64encode(canonical(payload)).decode(), 'signature': base64.b64encode(key.sign(canonical(payload))).decode()}
                name = f'updates-{asset["client"]}-{asset["platform"]}-{asset["architecture"]}.json'
                # Android uses a distinct fixed feed URL, never the desktop aggregate.
                if asset['client'] == 'android': name = 'updates-android-universal.json'
                (directory / name).write_text(json.dumps(envelope, separators=(',', ':')) + '\n')
                feeds.append(name)
    elif require_complete:
        raise ValueError('UPDATE_SIGNING_PRIVATE_KEY is required for public client update feeds')
    result['update_feeds'] = feeds
    (directory / 'release-manifest.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    checksums = [f'{a["sha256"]}  {a["name"]}\n' for a in assets]
    for name in [*feeds, 'release-manifest.json']:
        checksums.append(f'{hashlib.sha256((directory / name).read_bytes()).hexdigest()}  {name}\n')
    (directory / 'SHA256SUMS').write_text(''.join(checksums), encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--tag', required=True)
    parser.add_argument('--require-complete', action='store_true')
    args = parser.parse_args()
    import os
    private_key = os.environ.get('UPDATE_SIGNING_PRIVATE_KEY')
    public = json.loads((ROOT / 'packaging/update-public-key.json').read_text())['public_key']
    result = generate(args.directory, metadata(tag=args.tag), args.require_complete, private_key.encode() if private_key else None, public)
    print(f'Hashed {len(result["assets"])} assets and generated {len(result["update_feeds"])} client-specific feeds for {result["version"]}')


if __name__ == '__main__':
    main()
