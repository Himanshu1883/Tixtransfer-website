from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from api.models import Subscribe


def default_store_id() -> int:
    return int(getattr(settings, 'DEFAULT_STORE_ID', 1))


def normalize_subscribe_email(raw: str) -> str:
    return (raw or '').strip().lower()


def subscribe_email(email: str, store_id: int | None = None) -> Subscribe:
    """Record a newsletter signup; idempotent per email + store."""
    normalized = normalize_subscribe_email(email)
    if not normalized:
        raise ValidationError({'email': ['Enter a valid email address.']})
    try:
        validate_email(normalized)
    except ValidationError:
        raise ValidationError({'email': ['Enter a valid email address.']})

    sid = store_id if store_id is not None else default_store_id()
    subscribe, _ = Subscribe.objects.get_or_create(email=normalized, store_id=sid)
    return subscribe
