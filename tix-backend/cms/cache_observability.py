"""Opt-in public-cache counters; never log credentials, cookies or query values."""
import hashlib
import json
import logging
from contextvars import ContextVar
from django.conf import settings
from django.core.cache import cache

outcomes = ContextVar('cms_cache_outcomes', default=None)
request_url = ContextVar('cms_cache_request_url', default=None)
logger = logging.getLogger('cms.cache_reads')


def record(layer, outcome, key, *, url=None):
    observed = outcomes.get()
    if observed is not None:
        observed[layer] = outcome
    if not getattr(settings, 'CMS_CACHE_OBSERVABILITY', False):
        return
    url = url or request_url.get() or '<non-request>'
    identity = hashlib.sha256(url.encode()).hexdigest()
    counter = f'cms:metrics:v1:{identity}:{layer}:{outcome}'
    # Error logging must not make another blocking Redis request during an outage.
    if outcome != 'error':
        try:
            for name in (counter, f'cms:metrics:aggregate:v1:{layer}:{outcome}'):
                if not cache.add(name, 1, 86400):
                    try:
                        cache.incr(name)
                    except ValueError:
                        cache.add(name, 1, 86400)
        except Exception:
            pass  # Still emit the log even when counters cannot be persisted.
    # Full URL variants are correlated by hash. Only the path is printed, avoiding
    # accidental disclosure of tokens or user-entered search terms.
    logger.info('cms_cache %s', json.dumps(dict(url_path=url.split('?', 1)[0],
        url_id=identity, layer=layer, outcome=outcome, cache_key=key), sort_keys=True))
