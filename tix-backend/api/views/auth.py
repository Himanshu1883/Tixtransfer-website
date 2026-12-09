import ipaddress
import secrets

from django.conf import settings
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from api.authentication import JWTAuthentication
from cms.api_key import get_effective_api_key

from api.services.email_otp import complete_signup_with_otp, send_signup_otp
from api.services.jwt_auth import (
    authenticate,
    issue_tokens,
    public_user,
    request_password_reset,
    reset_password,
    revoke_refresh,
    rotate_refresh,
)


class _AuthThrottle(ScopedRateThrottle):
    """Limits each visitor, not the storefront server. The storefront proxies every auth call
    (login, refresh on each page load…), so without this all visitors share one IP's budget and a
    busy minute turns into 429s — which the storefront showed as being signed out. It sends the
    visitor's IP in ``X-Client-IP``; trusted only with our API key (or in DEBUG without one)."""

    def get_ident(self, request):
        client_ip = request.META.get('HTTP_X_CLIENT_IP', '').strip()
        if client_ip and self._trusted(request):
            try:
                return str(ipaddress.ip_address(client_ip))
            except ValueError:
                pass
        return super().get_ident(request)

    @staticmethod
    def _trusted(request) -> bool:
        expected = get_effective_api_key()
        if not expected:
            return settings.DEBUG
        provided = request.META.get('HTTP_X_API_KEY', '').strip()
        return bool(provided) and secrets.compare_digest(provided, expected)


def _session(user, tokens):
    return Response({'data': {'user': public_user(user), 'tokens': tokens}})


class SignupView(APIView):
    """Step 1: validate details and email a signup OTP."""

    authentication_classes = [JWTAuthentication]
    throttle_classes = [_AuthThrottle]
    throttle_scope = 'auth_signup'

    def post(self, request):
        body = request.data
        password = body.get('password') or ''
        confirm = body.get('confirm_password')
        if confirm is not None and confirm != password:
            return Response(
                {'error': {'status_code': 400, 'message': 'Passwords do not match.', 'details': {'confirm_password': ['Passwords do not match.']}}},
                status=400,
            )
        raw = send_signup_otp(
            email=body.get('email') or '',
            name=body.get('name') or body.get('full_name') or '',
            password=password,
        )
        payload = {
            'detail': 'A verification code has been sent to your email. Enter it to complete registration.',
        }
        if settings.DEBUG and raw:
            payload['debug'] = {'otp': raw}
        return Response({'data': payload})


class SignupVerifyView(APIView):
    """Step 2: verify OTP, create account, welcome email, return session tokens."""

    authentication_classes = [JWTAuthentication]
    throttle_classes = [_AuthThrottle]
    throttle_scope = 'auth_signup'

    def post(self, request):
        body = request.data
        user = complete_signup_with_otp(
            email=body.get('email') or '',
            otp=body.get('otp') or body.get('code') or '',
        )
        return _session(user, issue_tokens(user))


class LoginView(APIView):
    authentication_classes = [JWTAuthentication]
    throttle_classes = [_AuthThrottle]
    throttle_scope = 'auth_login'

    def post(self, request):
        user = authenticate(email=request.data.get('email') or '', password=request.data.get('password') or '')
        return _session(user, issue_tokens(user))


class GoogleLoginView(APIView):
    authentication_classes = [JWTAuthentication]
    throttle_classes = [_AuthThrottle]
    throttle_scope = 'auth_login'

    def post(self, request):
        from api.services.google_auth import authenticate_google
        user = authenticate_google(request.data.get('credential'), request.data.get('nonce'))
        return _session(user, issue_tokens(user))


class RefreshView(APIView):
    authentication_classes = [JWTAuthentication]
    throttle_classes = [_AuthThrottle]
    throttle_scope = 'auth_refresh'

    def post(self, request):
        raw = request.data.get('refresh') or ''
        if not raw:
            return Response(
                {'error': {'status_code': 400, 'message': 'Refresh token is required.', 'details': {'refresh': ['This field is required.']}}},
                status=400,
            )
        tokens = rotate_refresh(raw)
        return Response({'data': {'tokens': tokens}})


class LogoutView(APIView):
    authentication_classes = [JWTAuthentication]
    throttle_classes = [_AuthThrottle]
    throttle_scope = 'auth_login'

    def post(self, request):
        raw = request.data.get('refresh') or ''
        if raw:
            revoke_refresh(raw)
        return Response({'data': {'detail': 'Signed out.'}})


class MeView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({'data': {'user': public_user(request.user)}})


class ForgotPasswordView(APIView):
    authentication_classes = [JWTAuthentication]
    throttle_classes = [_AuthThrottle]
    throttle_scope = 'auth_forgot'

    def post(self, request):
        raw = request_password_reset(request.data.get('email') or '')
        payload = {
            'detail': 'If an account exists for that email, a verification code has been sent.',
        }
        if settings.DEBUG and raw:
            payload['debug'] = {'otp': raw}
        return Response({'data': payload})


class ResetPasswordView(APIView):
    authentication_classes = [JWTAuthentication]
    throttle_classes = [_AuthThrottle]
    throttle_scope = 'auth_forgot'

    def post(self, request):
        password = request.data.get('password') or ''
        confirm = request.data.get('confirm_password')
        if confirm is not None and confirm != password:
            return Response(
                {'error': {'status_code': 400, 'message': 'Passwords do not match.', 'details': {'confirm_password': ['Passwords do not match.']}}},
                status=400,
            )
        user = reset_password(
            email=request.data.get('email') or '',
            otp=request.data.get('otp') or request.data.get('code') or '',
            password=password,
        )
        return _session(user, issue_tokens(user))
