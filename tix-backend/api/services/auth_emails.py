"""Transactional auth emails (OTP, welcome, password changed), sent through the email outbox.
Wording: notifications/templates/notifications/emails/auth_*, editable in Admin → Emails."""

from __future__ import annotations

import logging

from django.conf import settings

from notifications.services import send

logger = logging.getLogger(__name__)


def send_signup_otp_email(email: str, name: str, otp_code: str) -> None:
    _send('auth.signup_code', email, {'display_name': name.strip() or email}, code=otp_code)


def send_password_reset_otp_email(email: str, name: str, otp_code: str) -> None:
    _send('auth.password_reset_code', email, {'display_name': name.strip() or email}, code=otp_code)


def send_account_verify_otp_email(email: str, otp_code: str) -> None:
    _send('auth.verify_email_code', email, {}, code=otp_code)


def send_welcome_email(email: str, name: str) -> None:
    _send('auth.welcome', email, {'display_name': name.strip() or 'there'})


def send_password_changed_email(email: str, name: str) -> None:
    _send('auth.password_changed', email, {'display_name': name.strip() or 'there'})


def _send(key: str, to_email: str, context: dict, *, code: str = '') -> None:
    """One-time codes are delivered while the customer waits: a failure raises. Other emails are
    retried by the outbox instead."""
    from api.models import User

    if code:
        context = {**context, 'code': code, 'expires_minutes': settings.OTP_EXPIRE_MINUTES}
    user = User.objects.filter(email__iexact=to_email).first()
    try:
        send(key, [to_email], context=context, secret=code, raise_errors=bool(code), user=user)
    except Exception:
        logger.exception('Auth email %s failed', key)
        raise
