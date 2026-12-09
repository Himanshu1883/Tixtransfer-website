"""Encrypt provider tokens at rest using the application's stable secret key."""
import base64
import hashlib
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


def cipher():
    key = hashlib.sha256(('catalog-api-token:' + settings.SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


class ConnectionSecretError(ValueError):
    """A saved credential belongs to a different encryption secret or is corrupted."""


def decrypt_token(encrypted):
    if not encrypted:
        return ''
    try:
        return cipher().decrypt(encrypted.encode()).decode()
    except (InvalidToken, UnicodeError, ValueError):
        raise ConnectionSecretError(
            'The saved API key cannot be decrypted with this project SECRET_KEY. '
            'Re-enter the provider API key in Admin > API & sync, save it, and restart '
            'the sync worker if SECRET_KEY changed. This is a local configuration error, not a supplier token rejection.'
        ) from None
