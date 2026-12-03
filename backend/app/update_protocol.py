"""Signed, narrowly targeted release feeds shared by release tooling and desktop.

The signed payload contains one installer. Clients must verify both the signature
and their exact identity before presenting or downloading anything.
"""
import base64
import json
import re

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

REPOSITORY = 'kesdog/application_tracker'
RELEASE_BASE = f'https://github.com/{REPOSITORY}/releases/download/'
TARGETS = {
    ('desktop', 'windows', 'x64'): ('exe', None),
    ('desktop', 'linux', 'x64'): ('deb', None),
    ('android', 'android', 'universal'): ('apk', 'com.applicationtracker.phone'),
}
VERSION = re.compile(r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-(alpha|beta|rc)\.(0|[1-9]\d*))?')


def version_key(value):
    match = VERSION.fullmatch(value)
    if not match:
        raise ValueError('Invalid update version')
    major, minor, patch, label, sequence = match.groups()
    return (int(major), int(minor), int(patch), {'alpha': 0, 'beta': 1, 'rc': 2, None: 3}[label], int(sequence or 0))


def canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def validate_payload(payload, client, platform, architecture):
    if (client, platform, architecture) not in TARGETS:
        raise ValueError('Unsupported update target')
    required = {'schema', 'client', 'platform', 'architecture', 'version', 'commit', 'channel', 'artifact', 'package_id', 'version_code'}
    if not isinstance(payload, dict) or set(payload) != required or payload['schema'] != 1:
        raise ValueError('Unsupported update payload')
    if (payload['client'], payload['platform'], payload['architecture']) != (client, platform, architecture):
        raise ValueError('Update belongs to another client, operating system or architecture')
    version_key(payload['version'])
    if payload['channel'] != 'stable' or '-' in payload['version']:
        raise ValueError('Automatic updates only accept stable releases')
    if not re.fullmatch('[0-9a-f]{40}', payload['commit']):
        raise ValueError('Invalid update commit')
    suffix, package_id = TARGETS[(client, platform, architecture)]
    if payload['package_id'] != package_id:
        raise ValueError('Wrong application identity')
    if type(payload['version_code']) is not int or (client == 'android' and payload['version_code'] < 1):
        raise ValueError('Invalid Android update version code')
    artifact = payload['artifact']
    name = f'ApplicationTracker-{payload["version"]}-{platform}-{architecture}.{suffix}'
    if not isinstance(artifact, dict) or set(artifact) != {'name', 'url', 'sha256', 'size'}:
        raise ValueError('Invalid update artifact')
    if artifact['name'] != name or artifact['url'] != RELEASE_BASE + 'v' + payload['version'] + '/' + name:
        raise ValueError('Update URL does not match its signed client artifact')
    if not re.fullmatch('[0-9a-f]{64}', artifact['sha256']) or type(artifact['size']) is not int or not 0 < artifact['size'] <= 1024 * 1024 * 1024:
        raise ValueError('Invalid update checksum or size')
    return payload


def verify_feed(envelope, public_key, client, platform, architecture):
    if not isinstance(envelope, dict) or set(envelope) != {'payload', 'signature'}:
        raise ValueError('Invalid update envelope')
    try:
        raw = base64.b64decode(envelope['payload'], validate=True)
        if len(raw) > 32768:
            raise ValueError('Update payload is too large')
        signature = base64.b64decode(envelope['signature'], validate=True)
        Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key, validate=True)).verify(signature, raw)
        payload = json.loads(raw)
    except Exception as error:
        raise ValueError('Update signature could not be verified') from error
    return validate_payload(payload, client, platform, architecture)
