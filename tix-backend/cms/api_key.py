from __future__ import annotations

from django.conf import settings
from django.core.cache import cache
import logging

logger = logging.getLogger(__name__)

CACHE_KEY = 'cms:site_configuration:api_key_v1'
CACHE_EMPTY = '__empty__'
CACHE_TTL_SECONDS = 60


def invalidate_api_key_cache() -> None:
    cache.delete(CACHE_KEY)


def get_effective_api_key() -> str:
    """
    Active catalog API secret: database ``SiteConfiguration`` first, then ``settings.API_KEY``.
    Cached for 60s to avoid a query on every API request.
    """
    # Every API request passes through here (ApiKeyMiddleware). If Redis is unreachable or slow,
    # read the key from the database / settings instead of failing the request: an unreachable
    # cache must never turn every API call into a 500 (SEO task 11).
    cached = _cache_call(cache.get, CACHE_KEY)
    if cached is not None:
        return '' if cached == CACHE_EMPTY else cached

    db_key = _load_api_key_from_db()
    if db_key:
        _cache_call(cache.set, CACHE_KEY, db_key, CACHE_TTL_SECONDS)
        return db_key

    env_key = (getattr(settings, 'API_KEY', '') or '').strip()
    _cache_call(cache.set, CACHE_KEY, env_key or CACHE_EMPTY, CACHE_TTL_SECONDS)
    return env_key


def _cache_call(method, *args):
    try:
        return method(*args)
    except Exception:  # redis.exceptions.ConnectionError / TimeoutError, OSError …
        logger.warning('API key cache unavailable; reading the key without it', exc_info=True)
        return None


def _load_api_key_from_db() -> str:
    try:
        from cms.models import SiteConfiguration

        return (SiteConfiguration.load().api_key or '').strip()
    except Exception:
        # Table missing during early migrate, or DB unavailable in some tooling.
        return ''
