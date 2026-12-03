from pathlib import Path
import subprocess
import json

import pytest
from scripts.release_check import validate_tag


def git(root, *args):
    return subprocess.check_output(['git', *args], cwd=root, text=True, stderr=subprocess.DEVNULL).strip()


def test_tag_validation_accepts_annotated_commit_and_rejects_lightweight_or_wrong_sha(tmp_path):
    git(tmp_path, 'init', '-b', 'main')
    git(tmp_path, 'config', 'user.name', 'Synthetic CI test')
    git(tmp_path, 'config', 'user.email', 'ci@example.invalid')
    (tmp_path / 'synthetic.txt').write_text('release input')
    git(tmp_path, 'add', 'synthetic.txt'); git(tmp_path, 'commit', '-m', 'synthetic release')
    commit = git(tmp_path, 'rev-parse', 'HEAD')
    git(tmp_path, 'update-ref', 'refs/remotes/origin/main', commit)
    git(tmp_path, 'tag', '-a', 'v1.2.3', '-m', 'synthetic annotated tag')
    validate_tag(tmp_path, 'v1.2.3', commit)
    with pytest.raises(ValueError, match='match'):
        validate_tag(tmp_path, 'v1.2.3', 'b' * 40)
    git(tmp_path, 'tag', 'v1.2.4')
    with pytest.raises(ValueError, match='annotated'):
        validate_tag(tmp_path, 'v1.2.4', commit)
    # Reproduce the checkout action's destructive fallback observed in the failed run.
    git(tmp_path, 'update-ref', 'refs/tags/v1.2.3', commit)
    with pytest.raises(ValueError, match='tag object'):
        validate_tag(tmp_path, 'v1.2.3', commit)


def test_android_release_codes_must_increase_between_tags(tmp_path):
    git(tmp_path, 'init', '-b', 'main')
    git(tmp_path, 'config', 'user.name', 'Synthetic CI test'); git(tmp_path, 'config', 'user.email', 'ci@example.invalid')
    (tmp_path / 'packaging').mkdir()
    metadata = tmp_path / 'packaging/application.json'
    metadata.write_text(json.dumps({'android_version_code': 1}))
    git(tmp_path, 'add', '.'); git(tmp_path, 'commit', '-m', 'old synthetic release'); git(tmp_path, 'tag', '-a', 'v1.0.0', '-m', 'old')
    (tmp_path / 'change.txt').write_text('new synthetic version')
    git(tmp_path, 'add', '.'); git(tmp_path, 'commit', '-m', 'new synthetic release'); git(tmp_path, 'tag', '-a', 'v1.0.1', '-m', 'new')
    commit = git(tmp_path, 'rev-parse', 'HEAD'); git(tmp_path, 'update-ref', 'refs/remotes/origin/main', commit)
    with pytest.raises(ValueError, match='Increase android_version_code'):
        validate_tag(tmp_path, 'v1.0.1', commit)
