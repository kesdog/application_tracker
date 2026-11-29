"""Shared Google signature verification and browser challenge validation."""
import hmac
import logging
from types import SimpleNamespace

import httpx
from google.auth.exceptions import TransportError
from google.oauth2.id_token import verify_oauth2_token

ISSUER = 'https://accounts.google.com'


def verify_identity(encoded, audience, *, request=None):
    # Use the same bounded transport as token exchange, including host proxy/TLS
    # configuration. A small clock tolerance handles freshly issued tokens on
    # machines whose clocks differ slightly; signatures/audience remain required.
    from app.google_connection import GoogleConnectionError
    def certificates(url, **kwargs):
        try:
            response = request('GET', url) if request else httpx.get(url, timeout=10, follow_redirects=False)
            if response.status_code != 200:
                raise TransportError('Signing certificates unavailable')
            return SimpleNamespace(status=response.status_code, data=response.content)
        except httpx.HTTPError:
            raise TransportError('Signing certificates unavailable') from None
    try:
        return verify_oauth2_token(encoded, certificates, audience=audience, clock_skew_in_seconds=60)
    except (TransportError, GoogleConnectionError):
        raise GoogleConnectionError('Google signing certificates could not be reached. Check your connection and try again.', kind='unavailable') from None
    except Exception as exc:
        # Never log the exception text: some JWT errors include the token/claims.
        logging.getLogger(__name__).warning('Google identity verification rejected (%s)', type(exc).__name__)
        message = 'Google identity verification failed. Start a new connection.'
        if isinstance(exc, ValueError) and any(term in str(exc).lower() for term in ('too early', 'expired', 'clock')):
            message = 'Google identity verification failed because the token time is invalid. Synchronize your computer clock, then reconnect Google.'
        raise GoogleConnectionError(message) from None


def validate_identity(identity, audience, nonce):
    """Both workspace login and optional mailbox consent use this claim policy."""
    if (not isinstance(identity, dict)
            or identity.get('iss') not in {ISSUER, 'accounts.google.com'}
            or identity.get('aud') != audience
            or not isinstance(identity.get('sub'), str) or not identity['sub']
            or identity.get('email_verified') is not True
            or not isinstance(identity.get('nonce'), str)
            or not hmac.compare_digest(identity['nonce'], nonce)):
        raise ValueError('Invalid Google identity challenge')
    return identity
