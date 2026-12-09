"""Explicit staging-only instrumentation; never logs SQL, params or URLs."""
import logging
from contextlib import ExitStack
from contextvars import ContextVar
from time import perf_counter
from django.conf import settings
from django.db import connections

serialization_seconds = ContextVar('serialization_seconds', default=None)
logger = logging.getLogger('api.performance')


def timed_serialization(call):
    start = perf_counter()
    try:
        return call()
    finally:
        counter = serialization_seconds.get()
        if counter is not None:
            counter[0] += perf_counter() - start


class StagingProfilingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not (getattr(settings, 'PERFORMANCE_PROFILING', False) and
                getattr(settings, 'DEPLOYMENT_ENV', '') == 'staging'):
            return self.get_response(request)
        count = 0
        db_seconds = 0.0
        serialization = [0.0]
        token = serialization_seconds.set(serialization)
        start = perf_counter()

        def measure(execute, sql, params, many, context):
            nonlocal count, db_seconds
            tick = perf_counter()
            try:
                return execute(sql, params, many, context)
            finally:
                count += 1
                db_seconds += perf_counter() - tick
        try:
            with ExitStack() as stack:
                for connection in connections.all():
                    stack.enter_context(connection.execute_wrapper(measure))
                return self.get_response(request)
        finally:
            logger.info('request_profile queries=%d db_ms=%.2f serialization_ms=%.2f total_ms=%.2f',
                        count, db_seconds * 1000, serialization[0] * 1000,
                        (perf_counter() - start) * 1000)
            serialization_seconds.reset(token)
