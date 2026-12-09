"""Redis backend with request-scoped operation counts; never converts errors to misses."""
from contextvars import ContextVar
from django.core.cache.backends.redis import RedisCache

cache_io = ContextVar('cms_cache_io', default=None)


class ObservableRedisCache(RedisCache):
    def _read(self, operation, function, *args, **kwargs):
        state = cache_io.get()
        if state is not None:
            state['reads'] += 1
        try:
            return function(*args, **kwargs)
        except Exception:
            if state is not None:
                state['errors'] += 1
            raise

    def get(self, *args, **kwargs):
        return self._read('get', super().get, *args, **kwargs)

    def get_many(self, *args, **kwargs):
        return self._read('get_many', super().get_many, *args, **kwargs)
