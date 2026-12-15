"""Publish only tested, unsigned candidates through a separate preview channel."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
from zipfile import ZipFile

try:
    from .release_check import ROOT, VERSION, check, metadata, validate_source_tag
    from .package_phone import validate_archive
    from .release_notes import notes
except ImportError:
    from release_check import ROOT, VERSION, check, metadata, validate_source_tag
    from package_phone import validate_archive
    from release_notes import notes


def validate_preview_tag(root, tag, expected_commit):
    match = re.fullmatch(r'preview-v(' + VERSION.pattern + r')-([1-9]\d*)', tag)
    if not match or match[1] != check(root):
        raise ValueError('Preview tag must be preview-v<application-version>-<positive-number>')
    # Preview publication cannot be used to replace a production version tag.
    validate_source_tag(root, tag, expected_commit)
    return match[1]


def digest(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def candidate_file(directory, name):
    path = directory / name
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'Missing or unsafe preview candidate: {name}')
    return path


def assemble(candidates, destination, info, tag, android_version_code):
    """Use explicit assets; never copy logs, images, credentials or stable feeds."""
    if not re.fullmatch('preview-v' + re.escape(info['version']) + r'-[1-9]\d*', tag):
        raise ValueError('Preview channel requires its own version tag')
    if destination.exists() and (destination.is_symlink() or any(destination.iterdir())):
        raise ValueError('Use an empty preview output directory')
    version = info['version']
    targets = [
        ('windows', 'windows', 'x64', '', ['-unsigned.exe', '-unsigned.zip']),
        ('linux', 'linux', 'x64', '', ['.deb', '.tar.gz']),
        ('android', 'android', 'universal', '-preview', ['.apk']),
    ]
    files, builds = [], []
    for folder, os_name, architecture, suffix, extensions in targets:
        prefix = f'ApplicationTracker-{version}-{os_name}-{architecture}{suffix}'
        directory = candidates / folder
        if os_name == 'android':
            # APKs and emulator reports share one CI artifact, preserving .run/.
            directory = directory / '.run'
        receipt_path = candidate_file(directory, prefix + '.build.json')
        receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
        if any(receipt.get(key) != info[key] for key in ['version', 'commit', 'compact_sync']):
            raise ValueError('Preview build metadata does not match the tested commit/version')
        if (receipt.get('os'), receipt.get('architecture')) != (os_name, architecture):
            raise ValueError('Preview build target does not match its artifact')
        if receipt.get('signed_release') is not False:
            raise ValueError('Preview builds must be labelled as non-production')
        artifacts = [candidate_file(directory, prefix + extension) for extension in extensions]
        if os_name == 'android':
            if receipt.get('package_id') != 'com.applicationtracker.phone.preview' or receipt.get('version_code') != android_version_code:
                raise ValueError('Preview APK must have the isolated preview package and expected version code')
            if not re.fullmatch(r'[0-9a-f]{64}', receipt.get('certificate_sha256', '')) or digest(artifacts[0]) != receipt.get('artifact_sha256'):
                raise ValueError('Preview APK does not match its verified signature/hash receipt')
        files.extend([receipt_path, *artifacts])
        builds.append(receipt)
    phone = candidate_file(candidates / 'phone-web', 'ApplicationTracker-phone.zip')
    validate_archive(phone)
    with ZipFile(phone) as archive:
        if json.loads(archive.read('phone/manifest.webmanifest'))['version'] != version:
            raise ValueError('Preview phone web version does not match the tested application')
    files.append(phone)
    destination.mkdir(parents=True, exist_ok=True)
    assets = []
    for source in files:
        target = destination / source.name
        shutil.copyfile(source, target)
        assets.append({'name': target.name, 'size': target.stat().st_size, 'sha256': digest(target)})
    result = {**info, 'schema': 1, 'channel': 'preview', 'tag': tag, 'builds': builds,
              'assets': assets, 'update_feeds': []}
    # This code has no signing-key input and never writes a production update feed.
    manifest = destination / 'preview-manifest.json'
    manifest.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    (destination / 'SHA256SUMS').write_text(''.join(f'{a["sha256"]}  {a["name"]}\n' for a in assets)
        + f'{digest(manifest)}  {manifest.name}\n', encoding='utf-8')
    return result


def preview_notes(root, tag):
    version = check(root)
    return (f'# Application Tracker {version} preview\n\n'
        'Test builds: Windows installers are unsigned; Android uses a debug signature '
        'and the separate com.applicationtracker.phone.preview package. '
        'Debug certificates can differ between CI runs, so keep a backup before replacing a preview.\n\n'
        'Production signing, stable update feeds and registry promotion are separate. '
        'This prerelease is excluded from latest/stable updates. '
        'Native iOS and macOS release packaging remain deferred.\n\n'
        f'Preview tag: `{tag}`. Exact source and checksums are recorded in preview-manifest.json and SHA256SUMS.\n\n'
        + notes(root, 'v' + version))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag', required=True)
    parser.add_argument('--expected-commit', required=True)
    parser.add_argument('--candidates', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--notes', type=Path)
    args = parser.parse_args()
    version = validate_preview_tag(ROOT, args.tag, args.expected_commit)
    if args.candidates:
        if args.output is None or args.notes is None:
            parser.error('--candidates requires --output and --notes')
        config = json.loads((ROOT / 'packaging/application.json').read_text())
        result = assemble(args.candidates, args.output, metadata(), args.tag, config['android_version_code'])
        args.notes.write_text(preview_notes(ROOT, args.tag), encoding='utf-8')
        print(f'Verified {len(result["assets"])} preview assets at {args.expected_commit}')
    else:
        print(f'Validated preview {args.tag} for {version} at {args.expected_commit}')


if __name__ == '__main__':
    main()
