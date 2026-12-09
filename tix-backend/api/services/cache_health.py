"""Read-only cache diagnostics. Never returns Redis locations or credentials."""
from time import perf_counter

from django.conf import settings
from django.core.cache import caches
from django.core.cache.backends.redis import RedisCache


def cache_health():
    backend = caches['default']
    options = settings.CACHES['default'].get('OPTIONS', {})
    result = {
        'alias': 'default',
        'backend': type(backend).__module__ + '.' + type(backend).__name__,
        'shared_redis': isinstance(backend, RedisCache),
        'status': 'unverified',
        'ping_ms': None,
        'key_count': None,
        'hits': None,
        'misses': None,
        'cms_counters': None,
        'cms_observability_enabled': bool(getattr(settings, 'CMS_CACHE_OBSERVABILITY', False)),
        'stats_scope': 'Redis server cumulative hits/misses; selected database key count',
        'socket_connect_timeout': options.get('socket_connect_timeout'),
        'socket_timeout': options.get('socket_timeout'),
        'max_connections': None,
        'maxmemory': None,
        'maxmemory_policy': None,
        'used_memory': None,
        'evicted_keys': None,
    }
    if not result['shared_redis']:
        result['status'] = 'not_shared_redis'
        return result
    try:
        client = backend._cache.get_client(write=True)
        result['max_connections'] = client.connection_pool.max_connections
        started = perf_counter()
        client.ping()
        result['ping_ms'] = round((perf_counter() - started) * 1000, 3)
        result['status'] = 'ok'
    except Exception as exc:
        result['status'] = 'unavailable'
        result['error_type'] = type(exc).__name__
        return result
    # Managed Redis may allow PING while denying INFO/DBSIZE. Report incomplete
    # evidence explicitly; do not confuse an ACL restriction with Redis absence.
    try:
        if result['cms_observability_enabled']:
            keys = [f'cms:metrics:aggregate:v1:{layer}:{outcome}' for layer in ('page', 'response', 'wire')
                for outcome in ('hit', 'miss', 'rebuild', 'wait_hit', 'stale')]
            result['cms_counters'] = backend.get_many(keys)
        memory = client.info('memory')
        stats = client.info('stats')
        result.update(key_count=client.dbsize(), hits=stats.get('keyspace_hits'),
            misses=stats.get('keyspace_misses'), evicted_keys=stats.get('evicted_keys'),
            maxmemory=memory.get('maxmemory'), maxmemory_policy=memory.get('maxmemory_policy'),
            used_memory=memory.get('used_memory'))
    except Exception as exc:
        result['status'] = 'partial'
        result['error_type'] = type(exc).__name__
    return result
