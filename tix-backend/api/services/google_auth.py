"""Google ID token verification and customer identity linking."""
import os
import secrets
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed
from api.models import User


def verify_google_token(credential, audience):
    from google.auth.transport.requests import Request
    from google.oauth2 import id_token
    return id_token.verify_oauth2_token(credential, Request(), audience=audience)


def authenticate_google(credential, nonce):
    audience = getattr(settings, 'GOOGLE_CLIENT_ID', os.environ.get('GOOGLE_CLIENT_ID', ''))
    if not audience:
        raise AuthenticationFailed('Google sign-in is not configured.')
    if not isinstance(credential, str) or not 1 <= len(credential) <= 8192 or not isinstance(nonce, str) or not 20 <= len(nonce) <= 128:
        raise AuthenticationFailed('Invalid Google sign-in request.')
    try:
        claims = verify_google_token(credential, audience)
    except Exception as exc:
        # Network and verification failures are deliberately indistinguishable to callers.
        raise AuthenticationFailed('Google sign-in could not be verified.') from exc
    if claims.get('iss') not in ('accounts.google.com', 'https://accounts.google.com') or not secrets.compare_digest(str(claims.get('nonce', '')), nonce):
        raise AuthenticationFailed('Invalid Google sign-in request.')
    subject, email = claims.get('sub'), claims.get('email', '')
    if not isinstance(subject, str) or not subject or len(subject) > 255 or not isinstance(email, str) or claims.get('email_verified') is not True:
        raise AuthenticationFailed('A verified Google email address is required.')
    email = email.strip().lower()
    try:
        validate_email(email)
    except ValidationError as exc:
        raise AuthenticationFailed('A verified Google email address is required.') from exc
    try:
        with transaction.atomic():
            user = User.objects.select_for_update().filter(google_subject=subject).first()
            if user is None:
                user = User.objects.select_for_update().filter(email__iexact=email).first()
                if user:
                    if user.role != User.ROLE_USER or user.google_subject or not (email.endswith('@gmail.com') or claims.get('hd')):
                        raise AuthenticationFailed('Sign in with your existing account instead.')
                    user.google_subject = subject
                    if not user.email_verified_at: user.email_verified_at = timezone.now()
                    user.save(update_fields=['google_subject', 'email_verified_at', 'updated_at'])
                else:
                    user = User.objects.create(email=email, name=str(claims.get('name') or '')[:255], role=User.ROLE_USER, is_active=True, email_verified_at=timezone.now(), password=make_password(None), google_subject=subject)
            if not user.is_active or user.role != User.ROLE_USER:
                raise AuthenticationFailed('This account cannot use Google sign-in.')
            return user
    except IntegrityError as exc:
        raise AuthenticationFailed('Unable to sign in. Please try again.') from exc
