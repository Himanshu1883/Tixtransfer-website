"""Short-lived cache keys for public, locale-specific catalogue reads."""
from __future__ import annotations

import hashlib
import json

from cms.public_cache import cache_version


def public_read_key(request, namespace: str) -> str | None:
    # DRF has already checked permissions. Never share signed-in or preview data.
    if request.user and request.user.is_authenticated:
        return None
    if any(key in request.query_params for key in ('preview', 'admin_preview', 'include_hidden')):
        return None
    identity = [request.build_absolute_uri(), getattr(request, 'locale', 'en')]
    digest = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    return f'api:public:{namespace}:v{cache_version()}:{digest}'


def cached_public_response(key, build, *, fresh=120, stale=300, wait_seconds=8):
    """One synchronous refresh leader; concurrent readers receive stale data.

    Cold followers wait up to eight seconds, then compute independently to preserve the API's
    response contract. Lease expiry bounds recovery after a killed worker. Never
    delete a lease: an expired owner's cleanup must not delete a newer lease.
    """
    from django.conf import settings
    if not getattr(settings, 'PUBLIC_READ_LONG_CACHE_ENABLED', False):
        fresh, stale = 13, 0  # ±10% jitter stays below 15 seconds
    import random
    import time
    from django.core.cache import cache
    from rest_framework.response import Response

    if key is None:
        return build()
    key = f'{key}:swr3'
    entry = cache.get(key)
    if entry is not None and entry['fresh_until'] > time.time():
        return Response(entry['data'])
    leader = cache.add(key + ':lease', 1, timeout=30)
    if not leader:
        if entry is not None:
            return Response(entry['data'])
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            time.sleep(.05)
            entry = cache.get(key)
            if entry is not None:
                return Response(entry['data'])
    try:
        response = build()
    except Exception:
        if entry is not None:
            return Response(entry['data'])
        raise
    if response.status_code == 200 and leader:
        ttl = max(1, int(fresh * random.uniform(.9, 1.1)))
        cache.set(key, {'data': response.data, 'fresh_until': time.time() + ttl}, ttl + stale)
    return response
