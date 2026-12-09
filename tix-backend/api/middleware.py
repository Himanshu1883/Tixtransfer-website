from __future__ import annotations

import secrets

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils.deprecation import MiddlewareMixin

from cms.api_key import get_effective_api_key


class ApiKeyMiddleware(MiddlewareMixin):
    """
    Require ``x-api-key`` on catalog/search JSON APIs (legacy 1BoxOffice / Postman convention).

    Protected: paths under ``settings.API_KEY_PROTECTED_PREFIX`` (default ``/api/``).
    Exempt (no key): ``settings.API_KEY_EXEMPT_PATH_PREFIXES`` — e.g. health probes.
    Skipped entirely when ``settings.API_KEY_ENFORCE`` is False (default off in DEBUG).
    Admin, static, and non-API routes are never checked.
    """

    def process_request(self, request: HttpRequest) -> HttpResponse | None:
        if request.method == 'OPTIONS':
            return None

        if not getattr(settings, 'API_KEY_ENFORCE', True):
            return None

        path = request.path
        protected_prefix = getattr(settings, 'API_KEY_PROTECTED_PREFIX', '/api/')
        exempt_prefixes = getattr(settings, 'API_KEY_EXEMPT_PATH_PREFIXES', ())

        if not get_effective_api_key():
            if _path_requires_api_key(path, protected_prefix, exempt_prefixes):
                return _misconfigured_response()
            return None

        if not path.startswith(protected_prefix):
            return None

        if any(path.startswith(prefix) for prefix in exempt_prefixes):
            return None

        provided = request.META.get('HTTP_X_API_KEY', '').strip()
        expected = get_effective_api_key()
        if provided and secrets.compare_digest(provided, expected):
            return None

        return _unauthorized_response(missing=not provided)


def _path_requires_api_key(path: str, protected_prefix: str, exempt_prefixes: tuple) -> bool:
    if not path.startswith(protected_prefix):
        return False
    return not any(path.startswith(prefix) for prefix in exempt_prefixes)


def _misconfigured_response() -> JsonResponse:
    message = (
        'API key enforcement is enabled but no API key is configured. '
        'Set admin Settings → API key or API_KEY in the environment.'
    )
    body = {
        'error': {
            'status_code': 503,
            'message': message,
            'details': {'detail': message},
        }
    }
    return JsonResponse(body, status=503, json_dumps_params={'ensure_ascii': False})


def _unauthorized_response(missing: bool) -> JsonResponse:
    message = (
        'Missing API key. Send the x-api-key header.'
        if missing
        else 'Invalid API key.'
    )
    body = {
        'error': {
            'status_code': 401,
            'message': message,
            'details': {'detail': message},
        }
    }
    return JsonResponse(body, status=401, json_dumps_params={'ensure_ascii': False})
