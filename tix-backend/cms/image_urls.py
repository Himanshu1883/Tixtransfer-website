"""Repair known supplier URL construction errors without replacing editorial images."""
import re
from urllib.parse import urlsplit

CHAMPIONSHIP_IMAGE = 'https://media.1boxoffice.com/backend-uploads/tournaments/55dc1c0672640d765a7a609b4dd3b362.jpg'
_MEDIA_PREFIX = re.compile(r'^https?://media\.(?:1boxoffice|seatsbrokers)\.com/backend-uploads/[^/]+/(https?://.+)$')
_EMPTY_UPLOAD = re.compile(r'^https?://media\.(?:1boxoffice|seatsbrokers)\.com/backend-uploads/[^/]+/?$')


def normalize_image_url(value):
    if not isinstance(value, str):
        return value
    if not value.strip().startswith(('http://', 'https://', '/images/')):
        return value
    value = value.strip()
    if value == '/images/competitions/efl-championship.jpg':
        return CHAMPIONSHIP_IMAGE
    if value.startswith(('http://', 'https://')):
        try:
            parsed = urlsplit(value)
        except ValueError:
            return value
        if parsed.hostname in {'www.1boxoffice.com', 'sandbox.1boxoffice.com', 'uat.1boxoffice.com'} and parsed.path == '/images/competitions/efl-championship.jpg':
            return CHAMPIONSHIP_IMAGE
    nested = _MEDIA_PREFIX.fullmatch(value)
    if nested:
        return nested.group(1)
    if _EMPTY_UPLOAD.fullmatch(value):
        return ''
    return value
