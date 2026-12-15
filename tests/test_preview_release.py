"""Preview downloads must remain isolated from signed production promotion."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from zipfile import ZipFile

import pytest

from scripts.preview_release import assemble, preview_notes, validate_preview_tag
from scripts.release_check import ROOT, check, validate_tag


def git(root, *args):
    return subprocess.check_output(['git', *args], cwd=root, text=True, stderr=subprocess.DEVNULL).strip()


@pytest.fixture
def preview_repo(tmp_path):
    root = tmp_path / 'repo'
    root.mkdir()
    for name in ['pyproject.toml', 'backend/app/__init__.py', 'frontend/package.json',
                 'frontend/public/manifest.webmanifest', 'frontend/public/phone/manifest.webmanifest',
                 'packaging/application.json', 'CHANGELOG.md']:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    git(root, 'init', '-b', 'main')
    git(root, 'config', 'user.name', 'Synthetic CI test')
    git(root, 'config', 'user.email', 'ci@example.invalid')
    git(root, 'add', '.')
    git(root, 'commit', '-m', 'synthetic preview source')
    commit = git(root, 'rev-parse', 'HEAD')
    git(root, 'update-ref', 'refs/remotes/origin/main', commit)
    tag = 'preview-v' + check(root) + '-1'
    git(root, 'tag', '-a', tag, '-m', 'synthetic preview')
    return root, tag, commit


def test_preview_tag_isolated_from_production_and_bound_to_tested_main_commit(preview_repo):
    root, tag, commit = preview_repo
    assert validate_preview_tag(root, tag, commit) == check(root)
    for invalid in ['v' + check(root), 'preview-v0.0.0-1', 'preview-v' + check(root) + '-0']:
        with pytest.raises(ValueError, match='Preview tag'):
            validate_preview_tag(root, invalid, commit)
    with pytest.raises(ValueError, match='version tag'):
        validate_tag(root, tag, commit)
    with pytest.raises(ValueError, match='match'):
        validate_preview_tag(root, tag, 'b' * 40)
    git(root, 'tag', '-d', tag)
    git(root, 'tag', tag)
    with pytest.raises(ValueError, match='annotated'):
        validate_preview_tag(root, tag, commit)


def test_preview_rejects_source_outside_main(preview_repo):
    root, tag, _commit = preview_repo
    git(root, 'tag', '-d', tag)
    (root / 'unreviewed.txt').write_text('branch-only source')
    git(root, 'add', '.')
    git(root, 'commit', '-m', 'not merged to remote main')
    commit = git(root, 'rev-parse', 'HEAD')
    git(root, 'tag', '-a', tag, '-m', 'unmerged preview')
    with pytest.raises(ValueError, match='main history'):
        validate_preview_tag(root, tag, commit)


@pytest.fixture
def candidates(tmp_path):
    root = tmp_path / 'candidates'
    info = {'version': '1.2.3', 'commit': 'a' * 40, 'compact_sync': {'minimum': 1, 'maximum': 1}}
    for folder, target, arch, suffix, extensions in [
        ('windows', 'windows', 'x64', '', ['-unsigned.exe', '-unsigned.zip']),
        ('linux', 'linux', 'x64', '', ['.deb', '.tar.gz']),
        ('android/.run', 'android', 'universal', '-preview', ['.apk']),
    ]:
        directory = root / folder
        directory.mkdir(parents=True)
        prefix = f'ApplicationTracker-1.2.3-{target}-{arch}{suffix}'
        for extension in extensions:
            (directory / (prefix + extension)).write_bytes(b'synthetic installer')
        receipt = {**info, 'os': target, 'architecture': arch, 'signed_release': False}
        if target == 'android':
            receipt.update(package_id='com.applicationtracker.phone.preview', version_code=7,
                certificate_sha256='b' * 64, artifact_sha256=hashlib.sha256(b'synthetic installer').hexdigest())
        (directory / (prefix + '.build.json')).write_text(json.dumps(receipt))
    phone = root / 'phone-web' / 'ApplicationTracker-phone.zip'
    phone.parent.mkdir()
    with ZipFile(phone, 'w') as archive:
        for name in ['index.html', 'DEPLOY.txt', '_headers', 'phone/index.html', 'phone/sw.js',
                     'icons/icon-192.png', 'icons/icon-512.png']:
            archive.writestr(name, 'public synthetic asset')
        archive.writestr('phone/manifest.webmanifest', json.dumps({'version': info['version']}))
    return root, info


def test_only_tested_preview_assets_are_published_without_feeds_or_private_payload(candidates, tmp_path):
    root, info = candidates
    (root / 'windows/.env').write_text('private synthetic configuration')
    (root / 'linux/ApplicationTracker-linux-image.tar.gz').write_bytes(b'CI image; not a download')
    (root / 'android/.run/updates-android-universal.json').write_text('must not become a stable feed')
    output = tmp_path / 'publish'
    result = assemble(root, output, info, 'preview-v1.2.3-1', 7)
    assert result['channel'] == 'preview' and result['update_feeds'] == []
    assert len(result['builds']) == 3 and len(result['assets']) == 9
    names = {path.name for path in output.iterdir()}
    assert '.env' not in names and not any(name.startswith('updates-') for name in names)
    assert 'ApplicationTracker-linux-image.tar.gz' not in names
    assert {'preview-manifest.json', 'SHA256SUMS', 'ApplicationTracker-1.2.3-android-universal-preview.apk'} <= names
    for line in (output / 'SHA256SUMS').read_text().splitlines():
        checksum, name = line.split('  ', 1)
        assert checksum == hashlib.sha256((output / name).read_bytes()).hexdigest()
    with pytest.raises(ValueError, match='empty preview'):
        assemble(root, output, info, 'preview-v1.2.3-1', 7)


@pytest.mark.parametrize(('field', 'value', 'error'), [
    ('commit', 'c' * 40, 'tested commit'),
    ('signed_release', True, 'non-production'),
    ('os', 'windows', 'target'),
    ('package_id', 'com.applicationtracker.phone', 'isolated preview'),
    ('version_code', 6, 'version code'),
    ('artifact_sha256', 'd' * 64, 'hash receipt'),
])
def test_preview_rejects_mixed_source_or_production_android_artifacts(candidates, tmp_path, field, value, error):
    root, info = candidates
    receipt = root / 'android/.run/ApplicationTracker-1.2.3-android-universal-preview.build.json'
    data = json.loads(receipt.read_text())
    data[field] = value
    receipt.write_text(json.dumps(data))
    with pytest.raises(ValueError, match=error):
        assemble(root, tmp_path / 'publish', info, 'preview-v1.2.3-1', 7)
    assert not (tmp_path / 'publish').exists()


def test_preview_refuses_production_tag_and_incomplete_platforms(candidates, tmp_path):
    root, info = candidates
    with pytest.raises(ValueError, match='own version tag'):
        assemble(root, tmp_path / 'publish', info, 'v1.2.3', 7)
    (root / 'windows/ApplicationTracker-1.2.3-windows-x64-unsigned.exe').unlink()
    with pytest.raises(ValueError, match='Missing'):
        assemble(root, tmp_path / 'publish', info, 'preview-v1.2.3-1', 7)


def test_preview_rejects_stale_phone_web_build(candidates, tmp_path):
    root, info = candidates
    phone = root / 'phone-web/ApplicationTracker-phone.zip'
    with ZipFile(phone) as archive:
        contents = {name: archive.read(name) for name in archive.namelist()}
    contents['phone/manifest.webmanifest'] = b'{"version":"0.0.0"}'
    with ZipFile(phone, 'w') as archive:
        for name, value in contents.items():
            archive.writestr(name, value)
    with pytest.raises(ValueError, match='phone web version'):
        assemble(root, tmp_path / 'publish', info, 'preview-v1.2.3-1', 7)


def test_preview_notes_explain_signing_boundary(preview_repo):
    root, tag, _commit = preview_repo
    text = preview_notes(root, tag)
    assert 'Windows installers are unsigned' in text and 'Android uses a debug signature' in text
    assert 'excluded from latest/stable updates' in text and tag in text
