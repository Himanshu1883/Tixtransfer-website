"""Encrypt provider tokens at rest using the application's stable secret key."""
import base64
import hashlib
from cryptography.fernet import Fernet
from django.conf import settings


def cipher():
    key = hashlib.sha256(('catalog-api-token:' + settings.SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))
