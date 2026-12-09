"""Redis-owned single-flight fills. Failure to coordinate never permits a herd."""
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import logging
import os
import pickle
import random
import threading
import time
import uuid

from django.conf import settings
from django.core.cache import cache, caches
from django.core.cache.backends.redis import RedisCache
from redis.exceptions import RedisError
from rest_framework.exceptions import APIException
from cms.cache_observability import record

ERRORS = (RedisError, OSError, TimeoutError)
log = logging.getLogger('cms.cache_reads')
_local = OrderedDict()
_local_guard = threading.Lock()
_test_guard = threading.Lock()
_active_lease = ContextVar('cms_active_fill_lease', default=None)
_local_bytes = 0
LOCAL_LIMIT = 8 * 1024 * 1024


class CacheBusy(APIException):
    status_code = 503
    default_detail = 'Content is refreshing. Please try again shortly.'
    default_code = 'cache_refreshing'


def local_get(key):
    with _local_guard:
        entry = _local.get(key)
        if entry and entry[0] > time.time():
            return pickle.loads(entry[1])
    return None


def local_set(key, value, ttl):
    global _local_bytes
    raw = pickle.dumps(value)
    if len(raw) > LOCAL_LIMIT:
        return
    with _local_guard:
        old = _local.pop(key, None)
        if old:
            _local_bytes -= len(old[1])
        while _local and (_local_bytes + len(raw) > LOCAL_LIMIT or len(_local) >= 64):
            _, old = _local.popitem(last=False)
            _local_bytes -= len(old[1])
        _local[key] = (time.time() + ttl, raw)
        _local_bytes += len(raw)


def error(layer, key):
    # Always log even if Redis cannot store the optional counters.
    log.warning('cms_cache_error layer=%s key=%s', layer, key)
    record(layer, 'error', key)


def read(key, layer):
    try:
        return cache.get(key), False
    except ERRORS:
        error(layer, key)
        return local_get(key), True


def lease_ms():
    timeout = float(os.environ.get('GUNICORN_TIMEOUT', '120'))
    duration = float(getattr(settings, 'CMS_FILL_LOCK_SECONDS', 30))
    if timeout <= 0 or not 0 < duration < timeout:
        raise CacheBusy('CMS fill lease must be positive and below Gunicorn timeout.')
    return int(duration * 1000)


@contextmanager
def lease(key):
    backend = caches['default']
    token = uuid.uuid4().hex
    name = 'cms:fill:v2:' + hashlib.sha256(key.encode()).hexdigest()
    client = None
    acquired = False
    stopped = threading.Event()
    heartbeat = None
    context_token = None
    try:
        if isinstance(backend, RedisCache):
            client = backend._cache.get_client(write=True)
            name = backend.make_key(name)
            duration = lease_ms()
            acquired = bool(client.set(name, token, nx=True, px=duration))
            if acquired:
                def renew():
                    while not stopped.wait(duration / 3000):
                        try:
                            renewed = client.eval("if redis.call('get',KEYS[1]) == ARGV[1] then return redis.call('pexpire',KEYS[1],ARGV[2]) else return 0 end", 1, name, token, duration)
                            if not renewed:
                                return
                        except ERRORS:
                            error('lock_renew', key)
                            return
                heartbeat = threading.Thread(target=renew, daemon=True, name='cms-fill-lease')
                heartbeat.start()
        elif getattr(settings, 'CMS_ALLOW_LOCAL_FILL_LOCKS', False):
            with _test_guard:
                acquired = cache.add(name, token, timeout=lease_ms() / 1000)
        else:
            raise CacheBusy('A shared Redis cache is required for CMS fills.')
        context_token = _active_lease.set((client, name, token) if acquired else None)
        yield acquired
    except ERRORS:
        error('lock', key)
        raise CacheBusy() from None
    finally:
        stopped.set()
        if context_token is not None:
            _active_lease.reset(context_token)
        if acquired:
            try:
                if client is not None:
                    client.eval("if redis.call('get',KEYS[1]) == ARGV[1] then return redis.call('del',KEYS[1]) else return 0 end", 1, name, token)
                else:
                    with _test_guard:
                        if cache.get(name) == token:
                            cache.delete(name)
            except ERRORS:
                error('lock_release', key)


def publish_owned(key, value, lifetime):
    """Publish atomically only while still owning the lease, including renewed fills."""
    ownership = _active_lease.get()
    if ownership is None:
        return False
    client, name, token = ownership
    backend = caches['default']
    if client is not None:
        encoded = backend._cache._serializer.dumps(value)
        return bool(client.eval(
            "if redis.call('get',KEYS[1]) == ARGV[1] then redis.call('set',KEYS[2],ARGV[2],'PX',ARGV[3]); return 1 else return 0 end",
            2, name, backend.make_key(key), token, encoded, max(1, int(lifetime * 1000))))
    with _test_guard:
        if cache.get(name) != token:
            return False
        cache.set(key, value, max(1, int(lifetime)))
        return True


def get_or_build(key, build, *, layer, fresh=600, stale=1800, wait=8, max_age=None, min_fresh=0):
    key += ':swr-v1'
    entry, failed = read(key, layer)
    now = time.time()
    if entry and entry['until'] > now:
        record(layer, 'hit', key)
        return entry['value']
    if not failed:
        record(layer, 'miss', key)
    deadline = time.monotonic() + wait
    while True:
        try:
            with lease(key) as owner:
                if owner:
                    again, _ = read(key, layer)
                    if again and again['until'] > time.time():
                        record(layer, 'wait_hit', key)
                        return again['value']
                    record(layer, 'rebuild', key)
                    started = time.monotonic()
                    try:
                        value = build()
                    except Exception:
                        if entry and entry['expires'] > time.time():
                            record(layer, 'stale', key)
                            return entry['value']
                        raise
                    ttl = max(.1, min_fresh, fresh * random.uniform(.9, 1.1))
                    lifetime = ttl + stale
                    if max_age is not None:
                        # A slow hydration/render is part of the age of its
                        # inventory, not permission to start a second lifetime.
                        lifetime = min(lifetime, max_age - (time.monotonic() - started))
                        if lifetime <= 0:
                            return value
                        ttl = min(ttl, lifetime)
                    saved = {'until': time.time() + ttl, 'expires': time.time() + lifetime, 'value': value}
                    # A long fill may publish after renewal, but a replaced owner
                    # can never overwrite a newer holder's cache value.
                    try:
                        if publish_owned(key, saved, lifetime):
                            local_set(key, saved, lifetime)
                    except ERRORS:
                        error(layer, key)
                        # Keep the completed result only in bounded process-local
                        # fallback; no unlocked shared-cache write is attempted.
                        local_set(key, saved, min(lifetime, 15))
                    if getattr(settings, 'CMS_CACHE_OBSERVABILITY', False):
                        size = len(pickle.dumps(saved))
                        log.info('cms_cache_payload layer=%s key=%s bytes=%d oversized=%s', layer, key, size, size > 500_000)
                    return value
                if entry and entry['expires'] > time.time():
                    record(layer, 'stale', key)
                    return entry['value']
        except CacheBusy:
            if entry and entry['expires'] > time.time():
                record(layer, 'stale', key)
                return entry['value']
            raise
        if time.monotonic() >= deadline:
            # Rebuilding without a lease contradicts the no-parallel-rebuild guarantee.
            raise CacheBusy()
        time.sleep(.05)
        polled, _ = read(key, layer)
        entry = polled or entry
        if entry and entry['until'] > time.time():
            record(layer, 'wait_hit', key)
            return entry['value']


def metadata_fail_soft(function):
    """Bounded, at-most-15s fallback for standalone SEO/media response views."""
    from functools import wraps
    from rest_framework.response import Response
    @wraps(function)
    def wrapped(self, request, *args, **kwargs):
        public = not (request.user and request.user.is_authenticated) and not any(
            name in request.query_params for name in ('preview', 'admin_preview', 'include_hidden'))
        key = 'cms:metadata-emergency:' + hashlib.sha256(request.build_absolute_uri().encode()).hexdigest()
        try:
            response = function(self, request, *args, **kwargs)
        except ERRORS + (CacheBusy,):
            error('metadata', key)
            saved = local_get(key) if public else None
            if saved is not None:
                return Response(saved, headers={'Cache-Control': 'no-store', 'X-CMS-Cache': 'STALE'})
            raise CacheBusy() from None
        # Never extend lifetime on HIT: that would extend an already-aged price snapshot.
        if public and response.status_code == 200 and response.get('X-CMS-Cache') == 'BUILD':
            local_set(key, response.data, 15)
        return response
    return wrapped
