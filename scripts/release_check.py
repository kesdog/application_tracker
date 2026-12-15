"""Validate version agreement without importing the app or reading dotenv files."""
import argparse
import ast
import json
from pathlib import Path
import re
import subprocess
import tomllib

ROOT = Path(__file__).resolve().parents[1]
VERSION = re.compile(r'\d+\.\d+\.\d+(?:-(?:alpha|beta|rc)\.\d+)?')


def validate_source_tag(root, tag, expected_commit):
    """Require an annotated tag for this exact checkout on main, in either channel."""
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=root, text=True).strip()
    ref = 'refs/tags/' + tag
    if git('cat-file', '-t', ref) != 'tag':
        raise ValueError('Release requires an annotated tag; checkout must preserve the tag object')
    commit = git('rev-parse', ref + '^{commit}')
    if commit != expected_commit or git('rev-parse', 'HEAD') != expected_commit:
        raise ValueError('Release tag does not match the checked-out workflow commit')
    if subprocess.run(['git', 'merge-base', '--is-ancestor', commit, 'refs/remotes/origin/main'], cwd=root).returncode:
        raise ValueError('Release tag commit is not in main history')


def validate_tag(root, tag, expected_commit):
    """Production tags keep the signing and increasing Android version-code policy."""
    if not tag.startswith('v') or not VERSION.fullmatch(tag[1:]):
        raise ValueError('Release ref must be a version tag')
    validate_source_tag(root, tag, expected_commit)

    def git(*args):
        return subprocess.check_output(['git', *args], cwd=root, text=True).strip()

    package = root / 'packaging/application.json'
    if package.is_file():
        code = json.loads(package.read_text()).get('android_version_code', 0)
        for previous in git('tag', '--list', 'v*').splitlines():
            if previous == tag or not VERSION.fullmatch(previous[1:]):
                continue
            old = subprocess.run(['git', 'show', previous + ':packaging/application.json'], cwd=root, capture_output=True, text=True)
            if old.returncode == 0 and json.loads(old.stdout).get('android_version_code', 0) >= code:
                raise ValueError('Increase android_version_code before publishing another version')


def check(root=ROOT, tag=None):
    versions = {'pyproject.toml': tomllib.loads((root / 'pyproject.toml').read_text())['project']['version']}
    module = ast.parse((root / 'backend/app/__init__.py').read_text())
    versions['backend'] = next(ast.literal_eval(node.value) for node in module.body
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == '__version__' for t in node.targets))
    for name in ['frontend/package.json', 'frontend/public/manifest.webmanifest',
                 'frontend/public/phone/manifest.webmanifest', 'packaging/application.json']:
        versions[name] = json.loads((root / name).read_text(encoding='utf-8'))['version']
    version = versions['pyproject.toml']
    if not VERSION.fullmatch(version) or set(versions.values()) != {version}:
        raise ValueError(f'Application versions disagree or are invalid: {versions}')
    if tag is not None and tag != 'v' + version:
        raise ValueError(f'Tag {tag!r} must equal v{version}')
    package = json.loads((root / 'packaging/application.json').read_text())
    code = package.get('android_version_code')
    if type(code) is not int or not 1 <= code <= 2_100_000_000 or package.get('android_package_id') != 'com.applicationtracker.phone':
        raise ValueError('Android package identity and a positive version code are required')
    return version


def metadata(root=ROOT, tag=None):
    version = check(root, tag)
    sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    return {'version': version, 'commit': sha, 'compact_sync': {'minimum': 1, 'maximum': 1}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--expected-commit', help='Also validate annotated tag, checkout SHA and main ancestry')
    args = parser.parse_args()
    if args.expected_commit:
        if not args.tag:
            parser.error('--expected-commit requires --tag')
        validate_tag(ROOT, args.tag, args.expected_commit)
    result = metadata(tag=args.tag)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
