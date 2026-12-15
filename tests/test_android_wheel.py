import csv
import base64
import hashlib
import importlib.util
import io
from pathlib import Path
from zipfile import ZipFile

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'android/backend-probe/normalize-wheel.py'
spec = importlib.util.spec_from_file_location('android_wheel_normalizer', SCRIPT)
normalizer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(normalizer)


def test_normalized_wheel_has_importable_name_and_valid_record(tmp_path):
    source, result = tmp_path / 'input.whl', tmp_path / 'result.whl'
    binary = b'example binary bytes'
    with ZipFile(source, 'w') as archive:
        archive.writestr('package/_core.cpython-312-aarch64-android-android.so', binary)
        archive.writestr('package/__init__.py', 'from . import _core')
        archive.writestr('package-1.dist-info/RECORD', '')
    assert normalizer.normalize(source, result) == 1
    with ZipFile(result) as archive:
        assert archive.read('package/_core.so') == binary
        assert not any('cpython-' in name for name in archive.namelist())
        rows = list(csv.reader(io.StringIO(archive.read('package-1.dist-info/RECORD').decode())))
        assert {row[0] for row in rows} == set(archive.namelist())
        for name, digest, length in rows:
            if name.endswith('/RECORD'):
                continue
            data = archive.read(name)
            expected = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()
            assert digest == 'sha256=' + expected and int(length) == len(data)
    with pytest.raises(ValueError):
        normalizer.normalize(source, source)
