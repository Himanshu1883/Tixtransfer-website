"""Storefront URL redirects (the `url_redirects` table), shared by the admin page and the public API."""
import logging
import os
import time

from django.conf import settings
from django.core.cache import cache

from cms.models import UrlRedirect

logger = logging.getLogger(__name__)
CACHE_SECONDS = 60
_VERSION_KEY = 'cms:url-redirects:version'


def app_mode() -> str:
    return os.environ.get('APP_ENV', '').strip() or ('local' if settings.DEBUG else 'production')


def _query() -> list[dict]:
    return list(UrlRedirect.objects.filter(status=True)
                .order_by('id').values('source_url', 'target_url', 'status_code'))


def active_redirects() -> list[dict]:
    """Active redirects, oldest first, exactly as saved (cached for up to a minute)."""
    try:
        key = f'cms:url-redirects:{cache.get(_VERSION_KEY, 0)}'
        rows = cache.get(key)
        if rows is None:
            rows = _query()
            cache.set(key, rows, CACHE_SECONDS)
        return rows
    except Exception:  # A cache outage must not take the redirect list down.
        logger.warning('URL redirect cache unavailable; reading the database', exc_info=True)
        return _query()


def redirects_changed() -> None:
    """Call after adding, editing or removing a redirect so the API serves the change at once."""
    try:
        cache.set(_VERSION_KEY, time.time_ns(), None)
    except Exception:
        logger.warning('Could not clear the URL redirect cache; it refreshes within a minute', exc_info=True)
