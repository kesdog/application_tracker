"""Create a release update signing key without printing private material."""
import argparse
import base64
import json
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private-output', type=Path, required=True)
    parser.add_argument('--public-output', type=Path, required=True)
    args = parser.parse_args()
    if args.private_output.exists() or args.public_output.exists():
        raise ValueError('Signing keys already exist; do not rotate installed client trust implicitly')
    key = Ed25519PrivateKey.generate()
    args.private_output.parent.mkdir(parents=True, exist_ok=True)
    with args.private_output.open('xb') as handle:
        handle.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    args.private_output.chmod(0o600)
    args.public_output.parent.mkdir(parents=True, exist_ok=True)
    args.public_output.write_text(json.dumps({'public_key': base64.b64encode(key.public_key().public_bytes_raw()).decode()}, indent=2) + '\n')
    print(f'Created private key at {args.private_output}; embed {args.public_output} in clients and protect the private key in the release environment.')


if __name__ == '__main__':
    main()
