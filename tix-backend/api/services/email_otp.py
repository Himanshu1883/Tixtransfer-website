"""Email OTP for signup and password reset."""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone
from rest_framework.exceptions import ValidationError as DRFValidationError

from api.models import EmailOtp, User
from api.services.auth_emails import (
    send_password_reset_otp_email,
    send_signup_otp_email,
)
from api.services.jwt_auth import normalize_email

logger = logging.getLogger(__name__)


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.strip().encode('utf-8')).hexdigest()


def _generate_code() -> str:
    length = max(4, min(int(settings.OTP_LENGTH), 8))
    upper = 10**length
    return str(secrets.randbelow(upper)).zfill(length)


def _invalidate_active(email: str, purpose: str) -> None:
    EmailOtp.objects.filter(
        email=email,
        purpose=purpose,
        used_at__isnull=True,
        expires_at__gt=timezone.now(),
    ).update(used_at=timezone.now())


def _create_otp(email: str, purpose: str, payload: dict) -> str:
    raw = _generate_code()
    EmailOtp.objects.create(
        email=email,
        purpose=purpose,
        code_hash=_hash_code(raw),
        payload=payload,
        expires_at=timezone.now() + timedelta(minutes=settings.OTP_EXPIRE_MINUTES),
    )
    return raw


def send_signup_otp(*, email: str, name: str, password: str) -> str:
    email = normalize_email(email)
    if User.objects.filter(email=email).exists():
        raise DRFValidationError({'email': ['An account with this email already exists.']})
    try:
        validate_password(password, user=None)
    except ValidationError as exc:
        raise DRFValidationError({'password': list(exc.messages)}) from exc

    _invalidate_active(email, EmailOtp.PURPOSE_SIGNUP)
    raw = _create_otp(
        email,
        EmailOtp.PURPOSE_SIGNUP,
        {'name': (name or '').strip(), 'password': password},
    )
    send_signup_otp_email(email, name, raw)
    return raw


def send_password_reset_otp(email: str) -> str | None:
    email = normalize_email(email)
    user = User.objects.filter(email=email, is_active=True).first()
    if user is None:
        return None
    _invalidate_active(email, EmailOtp.PURPOSE_PASSWORD_RESET)
    raw = _create_otp(email, EmailOtp.PURPOSE_PASSWORD_RESET, {'user_id': user.pk})
    send_password_reset_otp_email(email, user.name, raw)
    return raw


def _verify_otp(email: str, purpose: str, otp: str) -> EmailOtp:
    email = normalize_email(email)
    code = (otp or '').strip()
    if not code:
        raise DRFValidationError({'otp': ['This field is required.']})

    record = (
        EmailOtp.objects.filter(email=email, purpose=purpose, used_at__isnull=True)
        .order_by('-created_at')
        .first()
    )
    if record is None or not record.is_active:
        raise DRFValidationError({'otp': ['This code is invalid or has expired.']})

    if record.attempts >= settings.OTP_MAX_ATTEMPTS:
        record.used_at = timezone.now()
        record.save(update_fields=['used_at'])
        raise DRFValidationError({'otp': ['Too many attempts. Request a new code.']})

    if record.code_hash != _hash_code(code):
        record.attempts += 1
        record.save(update_fields=['attempts'])
        raise DRFValidationError({'otp': ['Invalid verification code.']})

    record.used_at = timezone.now()
    record.save(update_fields=['used_at', 'attempts'])
    return record


def complete_signup_with_otp(*, email: str, otp: str) -> User:
    from api.services.auth_emails import send_welcome_email
    from api.services.jwt_auth import signup

    record = _verify_otp(email, EmailOtp.PURPOSE_SIGNUP, otp)
    payload = record.payload or {}
    user = signup(
        email=record.email,
        name=str(payload.get('name') or ''),
        password=str(payload.get('password') or ''),
    )
    user.email_verified_at = timezone.now()
    user.save(update_fields=['email_verified_at'])
    try:
        send_welcome_email(user.email, user.name)
    except Exception:
        logger.exception('Welcome email failed for user %s', user.pk)
    return user


def complete_password_reset_with_otp(*, email: str, otp: str, password: str) -> User:
    from api.services.auth_emails import send_password_changed_email
    from api.services.jwt_auth import _validate_new_password

    record = _verify_otp(email, EmailOtp.PURPOSE_PASSWORD_RESET, otp)
    user_id = (record.payload or {}).get('user_id')
    user = User.objects.filter(pk=user_id, email=record.email, is_active=True).first()
    if user is None:
        raise DRFValidationError({'otp': ['This code is invalid or has expired.']})
    _validate_new_password(password, user)
    user.set_password(password)
    user.email_verified_at = timezone.now()
    user.save(update_fields=['password', 'email_verified_at', 'updated_at'])
    user.refresh_tokens.filter(revoked_at__isnull=True).update(revoked_at=timezone.now())
    try:
        send_password_changed_email(user.email, user.name)
    except Exception:
        logger.exception('Password changed email failed for user %s', user.pk)
    return user
