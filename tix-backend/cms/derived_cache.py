"""Versioned, bounded caches for public metadata and event windows."""
import hashlib
import json
from functools import wraps
from uuid import uuid4

from django.core.cache import cache
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection

from cms.public_cache import content_cache_version, public_cache_ttl, _version_cache


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, cls=DjangoJSONEncoder, sort_keys=True,
        separators=(',', ':')).encode()).hexdigest()


def model_identity(row):
    # Loaded fields only: constructing a key must not fetch deferred columns.
    return {key: value for key, value in row.__dict__.items() if not key.startswith('_')}


def event_revision_key(event_id):
    return 'cms:derived:event:' + hashlib.sha256(str(event_id).encode()).hexdigest()


def invalidate_event_derivatives(event_id):
    # Never reuse a token after eviction/restart; in-flight fills keep their old token.
    revision = _version_cache()
    revision.set('cms:derived:fill-fence', uuid4().hex, None)
    revision.set(event_revision_key(event_id), uuid4().hex, None)


def revisions(event_ids):
    keys = [event_revision_key(pk) for pk in sorted(set(map(str, event_ids)))]
    values = _version_cache().get_many(keys) if keys else {}
    return {key: values.get(key) for key in keys}


def cached_value(namespace, identity, build, *, event_ids=(), ttl=None):
    # Transactions must see their own uncommitted changes, and never publish them.
    if connection.in_atomic_block:
        return build()
    before = revisions(event_ids)
    key = 'cms:derived:v1:' + namespace + ':' + fingerprint(
        [content_cache_version(), identity, before])
    value = cache.get(key)
    if value is not None:
        return value[0]  # Tuple also caches a legitimate None result.
    value = build()
    cache.set(key, (value,), public_cache_ttl() if ttl is None else ttl)
    return value


def cached_model_metadata(namespace, *, ttl=None, event=False):
    def decorate(function):
        @wraps(function)
        def wrapped(row, *args, **kwargs):
            # Routing callers that already provide a batched catalogue need no cache.
            if args and isinstance(args[0], dict) or kwargs.get('catalog') is not None:
                return function(row, *args, **kwargs)
            return cached_value(namespace, [model_identity(row), args, kwargs],
                lambda: function(row, *args, **kwargs),
                event_ids=[row.pk] if event else (), ttl=ttl)
        return wrapped
    return decorate


def cached_event_projection(namespace, identity, build, *, ttl=15):
    """Build returns (value, event IDs). Validate individual event revisions on hits."""
    if connection.in_atomic_block:
        return build()[0]
    key = 'cms:derived:v1:' + namespace + ':' + fingerprint([content_cache_version(), identity])
    entry = cache.get(key)
    if entry is not None:
        value, ids, tokens = entry
        if revisions(ids) == tokens:
            return value
    # Guard invalidation while dependencies are being discovered. Inventory writes
    # advance this fence, but do not evict unrelated event projections on cache hits.
    revision = _version_cache()
    fence = revision.get('cms:derived:fill-fence')
    value, ids = build()
    tokens = revisions(ids)
    if revision.get('cms:derived:fill-fence') == fence:
        cache.set(key, (value, ids, tokens), ttl)
    return value
