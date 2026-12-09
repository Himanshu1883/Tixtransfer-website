from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from api.services.jwt_auth import user_from_access


class JWTAuthentication(BaseAuthentication):
    """Bearer access tokens issued by /api/auth/login/ and /api/auth/signup/verify/."""

    keyword = 'Bearer'

    def authenticate(self, request):
        header = request.META.get('HTTP_AUTHORIZATION', '')
        if not header:
            return None
        parts = header.split()
        if len(parts) != 2 or parts[0] != self.keyword:
            return None
        try:
            user = user_from_access(parts[1])
        except AuthenticationFailed:
            raise
        return (user, parts[1])

    def authenticate_header(self, request):
        return self.keyword
