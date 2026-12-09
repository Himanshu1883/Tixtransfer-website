"""Customer JWT sessions: access tokens, rotating refresh tokens, password reset."""

from __future__ import annotations

import hashlib
import logging
import secrets
import uuid
from datetime import timedelta

import jwt
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed, ValidationError as DRFValidationError

from api.models import PasswordResetToken, RefreshToken, User

logger = logging.getLogger(__name__)

ACCESS_TYP = 'access'
REFRESH_TYP = 'refresh'


def normalize_email(email: str) -> str:
    return (email or '').strip().lower()


def public_user(user: User) -> dict:
    return {
        'id': user.pk,
        'email': user.email,
        'name': user.name,
        'role': user.role_name,
    }


def signup(*, email: str, name: str, password: str) -> User:
    email = normalize_email(email)
    if User.objects.filter(email=email).exists():
        raise DRFValidationError({'email': ['An account with this email already exists.']})
    user = User(email=email, name=(name or '').strip(), role=User.ROLE_USER, is_active=True)
    _validate_new_password(password, user)
    user.set_password(password)
    user.save()
    return user


def authenticate(*, email: str, password: str) -> User:
    email = normalize_email(email)
    user = User.objects.filter(email=email).first()
    if user is None or not user.check_password(password):
        raise AuthenticationFailed('Invalid email or password.')
    if not user.is_active:
        raise AuthenticationFailed('This account is disabled.')
    return user


def issue_tokens(user: User) -> dict:
    access = _encode(user, ACCESS_TYP, _access_delta())
    refresh_raw, record = _issue_refresh(user)
    return _token_payload(access, refresh_raw, record)


def rotate_refresh(raw_refresh: str) -> dict:
    record, user = _load_refresh(raw_refresh)
    record.revoked_at = timezone.now()
    record.save(update_fields=['revoked_at'])
    return issue_tokens(user)


def revoke_refresh(raw_refresh: str) -> None:
    record, _user = _load_refresh(raw_refresh)
    if record.revoked_at is None:
        record.revoked_at = timezone.now()
        record.save(update_fields=['revoked_at'])


def user_from_access(raw_access: str) -> User:
    payload = _decode(raw_access, ACCESS_TYP)
    user = User.objects.filter(pk=payload['sub'], is_active=True).first()
    if user is None:
        raise AuthenticationFailed('Invalid or expired token.')
    return user


def request_password_reset(email: str) -> str | None:
    """Send password-reset OTP. Returns raw OTP only for DEBUG callers."""
    from api.services.email_otp import send_password_reset_otp

    return send_password_reset_otp(email)


def reset_password(*, email: str, otp: str, password: str) -> User:
    from api.services.email_otp import complete_password_reset_with_otp

    return complete_password_reset_with_otp(email=email, otp=otp, password=password)


def reset_password_legacy(*, token: str, password: str) -> User:
    record = PasswordResetToken.objects.select_related('user').filter(token_hash=_hash(token)).first()
    if record is None or not record.is_active:
        raise DRFValidationError({'token': ['This reset link is invalid or has expired.']})
    user = record.user
    if not user.is_active:
        raise DRFValidationError({'token': ['This reset link is invalid or has expired.']})
    _validate_new_password(password, user)
    user.set_password(password)
    user.save(update_fields=['password', 'updated_at'])
    record.used_at = timezone.now()
    record.save(update_fields=['used_at'])
    PasswordResetToken.objects.filter(user=user, used_at__isnull=True).update(used_at=timezone.now())
    user.refresh_tokens.filter(revoked_at__isnull=True).update(revoked_at=timezone.now())
    return user


def reset_link(raw_token: str) -> str:
    base = settings.FRONTEND_URL.rstrip('/')
    return f'{base}/reset-password?token={raw_token}'


def _issue_refresh(user: User) -> tuple[str, RefreshToken]:
    jti = uuid.uuid4().hex
    raw = _encode(user, REFRESH_TYP, timedelta(days=settings.JWT_REFRESH_DAYS), jti=jti)
    record = RefreshToken.objects.create(
        user=user,
        jti=jti,
        token_hash=_hash(raw),
        expires_at=timezone.now() + timedelta(days=settings.JWT_REFRESH_DAYS),
    )
    return raw, record


def _load_refresh(raw_refresh: str) -> tuple[RefreshToken, User]:
    payload = _decode(raw_refresh, REFRESH_TYP)
    record = (
        RefreshToken.objects.select_related('user')
        .filter(jti=payload.get('jti') or '', token_hash=_hash(raw_refresh))
        .first()
    )
    if record is None or not record.is_active or not record.user.is_active:
        raise AuthenticationFailed('Invalid or expired refresh token.')
    if str(record.user_id) != str(payload.get('sub')):
        raise AuthenticationFailed('Invalid or expired refresh token.')
    return record, record.user


def _token_payload(access: str, refresh: str, record: RefreshToken) -> dict:
    access_seconds = settings.JWT_ACCESS_MINUTES * 60
    refresh_seconds = int((record.expires_at - timezone.now()).total_seconds())
    return {
        'access': access,
        'refresh': refresh,
        'token_type': 'Bearer',
        'access_expires_in': access_seconds,
        'refresh_expires_in': max(refresh_seconds, 0),
    }


def _encode(user: User, typ: str, lifetime: timedelta, jti: str | None = None) -> str:
    now = timezone.now()
    payload = {
        'sub': str(user.pk),
        'email': user.email,
        'role': user.role_name,
        'typ': typ,
        'iat': int(now.timestamp()),
        'exp': int((now + lifetime).timestamp()),
        'jti': jti or uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.JWT_SIGNING_KEY, algorithm='HS256')


def _decode(token: str, expected_typ: str) -> dict:
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SIGNING_KEY,
            algorithms=['HS256'],
            options={'require': ['exp', 'sub', 'typ']},
        )
    except jwt.PyJWTError as exc:
        raise AuthenticationFailed('Invalid or expired token.') from exc
    if payload.get('typ') != expected_typ:
        raise AuthenticationFailed('Invalid or expired token.')
    return payload


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _access_delta() -> timedelta:
    return timedelta(minutes=settings.JWT_ACCESS_MINUTES)


def _validate_new_password(password: str, user: User) -> None:
    try:
        validate_password(password, user=None)
    except ValidationError as exc:
        raise DRFValidationError({'password': list(exc.messages)}) from exc


