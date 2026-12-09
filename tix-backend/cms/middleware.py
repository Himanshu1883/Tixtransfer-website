from __future__ import annotations

from django.conf import settings
from django.utils.deprecation import MiddlewareMixin

from cms.locale import locale_switch_requested, resolve_locale


class LocaleMiddleware(MiddlewareMixin):
    """Attach resolved locale to each request; persist choice via cookie and Content-Language."""

    def process_request(self, request):
        request.locale = resolve_locale(request)

    def process_response(self, request, response):
        locale = getattr(request, 'locale', None)
        if locale:
            response.headers['Content-Language'] = locale
        if locale_switch_requested(request):
            cookie_name = getattr(settings, 'LOCALE_COOKIE_NAME', 'site_locale')
            max_age = getattr(settings, 'LOCALE_COOKIE_MAX_AGE', 60 * 60 * 24 * 365)
            response.set_cookie(
                cookie_name,
                locale,
                max_age=max_age,
                samesite=getattr(settings, 'LOCALE_COOKIE_SAMESITE', 'Lax'),
                secure=getattr(settings, 'LOCALE_COOKIE_SECURE', not settings.DEBUG),
                httponly=False,
            )
        return response


class AdminSaveCacheMiddleware:
    """Also cover dashboard bulk updates that bypass Django model signals."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith('/admin/'):
            return self.get_response(request)
        from time import perf_counter
        from cms.public_cache import batch_public_cache_invalidation, with_cms_request_memo
        start = perf_counter()
        with batch_public_cache_invalidation() as pending:
            response = with_cms_request_memo(self.get_response)(request)
            authenticated = bool(getattr(request, 'dashboard_user', None)) or getattr(getattr(request, 'user', None), 'is_authenticated', False)
            if (request.method in {'POST', 'PUT', 'PATCH', 'DELETE'}
                    and 200 <= response.status_code < 400 and authenticated
                    and pending['version'] is None
                    and getattr(getattr(request, 'resolver_match', None), 'view_name', '') != 'dashboard:reset-storefront-cache'):
                from cms.cache_invalidation import invalidate_public_cms_cache
                invalidate_public_cms_cache()
        if pending.get('publication_failed'):
            from django.contrib import messages
            messages.warning(request, 'Your changes were saved, but the storefront cache could not be refreshed. The storefront may temporarily show older content. Please try saving again shortly.', fail_silently=True)
            # MessageMiddleware has already processed the response at this point.
            storage = getattr(request, '_messages', None)
            if storage is not None:
                storage.update(response)
        elapsed = (perf_counter() - start) * 1000
        if elapsed >= 800:
            import logging
            logging.getLogger(__name__).warning(
                'Slow admin request: view=%s method=%s status=%s duration_ms=%.1f',
                getattr(getattr(request, 'resolver_match', None), 'view_name', 'unknown'),
                request.method, response.status_code, elapsed)
        timing = response.get('Server-Timing')
        response['Server-Timing'] = (timing + ', ' if timing else '') + f'admin;dur={elapsed:.1f}'
        return response
