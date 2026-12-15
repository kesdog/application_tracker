"""Synthetic device check; no account or workspace data is used."""


def run():
    import cffi
    import cryptography
    import greenlet
    import lxml.etree
    import pydantic_core
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from pydantic_core import SchemaValidator, core_schema

    assert SchemaValidator(core_schema.int_schema()).validate_python('42') == 42
    assert greenlet.greenlet(lambda: 'switched').switch() == 'switched'
    assert lxml.etree.fromstring(b'<example>ok</example>').text == 'ok'
    cipher = AESGCM(AESGCM.generate_key(bit_length=256))
    nonce = b'\x00' * 12  # Fixed nonce is safe here: the synthetic test uses a new random key.
    assert cipher.decrypt(nonce, cipher.encrypt(nonce, b'synthetic', b'test'), b'test') == b'synthetic'
    return f'Android checks passed: pydantic {pydantic_core.__version__}, cryptography {cryptography.__version__}, cffi {cffi.__version__}, greenlet {greenlet.__version__}, lxml {lxml.etree.LXML_VERSION}'
