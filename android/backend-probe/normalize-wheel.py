"""Normalize Android extension names for CPython and regenerate wheel RECORD.

Only use this on a locally built wheel, before signing or distributing it.
Renaming does not validate the native code: test imports on an Android device.
"""
import argparse
import base64
import csv
import hashlib
import io
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile


def normalize(source: Path, destination: Path) -> int:
    if source.resolve() == destination.resolve():
        raise ValueError('Use a separate output directory')
    with ZipFile(source) as archive:
        original = archive.infolist()
        if len(original) != len({item.filename for item in original}):
            raise ValueError('Wheel contains duplicate members')
        records = [item.filename for item in original if item.filename.endswith('.dist-info/RECORD')]
        if len(records) != 1:
            raise ValueError('Wheel must contain exactly one RECORD')
        record = records[0]
        if any(item.filename in {record + '.jws', record + '.p7s'} for item in original):
            raise ValueError('Normalize before signing the wheel')
        members: dict[str, bytes] = {}
        renamed = 0
        for item in original:
            if item.is_dir() or item.filename == record:
                continue
            # Untagged .so is a standard CPython extension suffix on Android.
            name = re.sub(r'\.(?:cpython-[^/]+|abi3)\.so$', '.so', item.filename)
            if name in members:
                raise ValueError('Normalization would overwrite a wheel member')
            renamed += name != item.filename
            members[name] = archive.read(item)
    if not renamed:
        raise ValueError('No tagged native extension found')
    rows = []
    for name, contents in sorted(members.items()):
        digest = base64.urlsafe_b64encode(hashlib.sha256(contents).digest()).rstrip(b'=').decode('ascii')
        rows.append((name, 'sha256=' + digest, str(len(contents))))
    rows.append((record, '', ''))
    stream = io.StringIO(newline='')
    csv.writer(stream, lineterminator='\n').writerows(rows)
    members[record] = stream.getvalue().encode('utf-8')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, 'x', compression=ZIP_DEFLATED) as output:
        for name, contents in sorted(members.items()):
            output.writestr(name, contents)
    return renamed


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    print(f'Normalized {normalize(args.source, args.destination)} native extension(s)')
