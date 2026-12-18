"""Build the phone-only APK and bind its checked package/signature to this commit."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile
import shutil
import subprocess
import sys

from release_check import ROOT, metadata
from package_phone import package, validate_archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', action='store_true')
    args = parser.parse_args()
    config = json.loads((ROOT / 'packaging/application.json').read_text())
    info = metadata()
    if json.loads((ROOT / 'frontend/dist/phone/manifest.webmanifest').read_text())['version'] != info['version']:
        raise ValueError('Frontend build is stale; rebuild before packaging Android')
    kind = 'release' if args.release else 'debug'
    if args.release:
        for name in ['ANDROID_KEYSTORE_PATH', 'ANDROID_KEYSTORE_PASSWORD', 'ANDROID_KEY_ALIAS', 'ANDROID_KEY_PASSWORD']:
            if not os.environ.get(name):
                raise ValueError(f'Missing Android signing configuration: {name}')
    phone = ROOT / 'output/phone-app.zip'
    package(ROOT / 'frontend/dist', phone)
    validate_archive(phone)
    wrapper = ROOT / ('android/gradlew.bat' if sys.platform == 'win32' else 'android/gradlew')
    command = [str(wrapper), '--no-daemon', ':app:lint' + kind.title(), ':app:test' + kind.title() + 'UnitTest', ':app:assemble' + kind.title()]
    subprocess.run(command, cwd=ROOT / 'android', check=True)
    sdk = Path(os.environ.get('ANDROID_HOME') or os.environ['ANDROID_SDK_ROOT'])
    tools = sdk / 'build-tools/35.0.0'
    aapt = tools / ('aapt.exe' if sys.platform == 'win32' else 'aapt')
    signer = tools / ('apksigner.bat' if sys.platform == 'win32' else 'apksigner')
    source = ROOT / f'android/app/build/outputs/apk/{kind}/app-{kind}.apk'
    with ZipFile(phone) as public, ZipFile(source) as apk:
        allowed = {'assets/' + name for name in public.namelist() if name.startswith(('phone/', 'assets/', 'icons/'))}
        actual = {name for name in apk.namelist() if name.startswith('assets/') and not name.endswith('/')}
        # Release builds may add Android's own baseline compilation profiles.
        if actual - {'assets/dexopt/baseline.prof', 'assets/dexopt/baseline.profm'} != allowed:
            raise ValueError('APK contains unexpected or missing phone assets')
    badging = subprocess.check_output([str(aapt), 'dump', 'badging', str(source)], text=True)
    package_id = config['android_package_id'] + ('' if args.release else '.preview')
    version_name = info['version'] + ('' if args.release else '-preview')
    for expected in [f"name='{package_id}'", f"versionCode='{config['android_version_code']}'", f"versionName='{version_name}'"]:
        if expected not in badging.splitlines()[0]:
            raise ValueError('APK metadata does not match the selected phone build')
    signature = subprocess.check_output([str(signer), 'verify', '--verbose', '--print-certs', str(source)], text=True)
    import re
    certificate = re.search(r'Signer #1 certificate SHA-256 digest: ([0-9a-f]{64})', signature)
    oauth_certificate = re.search(r'Signer #1 certificate SHA-1 digest: ([0-9a-f]{40})', signature)
    if not certificate:
        raise ValueError('APK signature verification failed')
    output = ROOT / '.run'
    output.mkdir(exist_ok=True)
    prefix = f'ApplicationTracker-{info["version"]}-android-universal' + ('' if args.release else '-preview')
    destination = output / (prefix + '.apk')
    shutil.copyfile(source, destination)
    receipt = {**info, 'client': 'android', 'os': 'android', 'architecture': 'universal',
        'package_id': package_id, 'version_code': config['android_version_code'],
        'signed_release': args.release, 'certificate_sha256': certificate.group(1),
        'oauth_certificate_sha1': oauth_certificate.group(1) if oauth_certificate else None,
        'artifact_sha256': hashlib.sha256(destination.read_bytes()).hexdigest()}
    (output / (prefix + '.build.json')).write_text(json.dumps(receipt, indent=2) + '\n')
    print(f'Verified {destination.name}, package {package_id}, code {config["android_version_code"]}; private signing material is not included.')


if __name__ == '__main__':
    main()
