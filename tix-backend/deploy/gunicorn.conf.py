"""Gunicorn config for EC2 + systemd. Env vars override defaults."""

import os

bind = os.environ.get('GUNICORN_BIND', '127.0.0.1:8000')
# Keep process memory predictable; tune explicitly after measuring server headroom.
workers = int(os.environ.get('GUNICORN_WORKERS', '2'))
worker_class = os.environ.get('GUNICORN_WORKER_CLASS', 'gthread')
threads = int(os.environ.get('GUNICORN_THREADS', '4'))
# Recycling a worker costs several CPU-seconds of imports and empties its in-memory caches. One
# storefront page view makes several API calls, so 1000 recycled every worker within ~3 minutes
# of modest traffic (all 4 during a 4 page-views/s load test). Keep recycling as a memory safety
# net only; watch worker RSS before raising this further or setting 0 (never recycle).
max_requests = int(os.environ.get('GUNICORN_MAX_REQUESTS', '20000'))
max_requests_jitter = int(os.environ.get('GUNICORN_MAX_REQUESTS_JITTER', '2000'))
timeout = int(os.environ.get('GUNICORN_TIMEOUT', '120'))
keepalive = int(os.environ.get('GUNICORN_KEEPALIVE', '5'))
accesslog = '-'
errorlog = '-'
capture_output = True

wsgi_app = 'config.wsgi:application'


def post_worker_init(worker):
    # Import URL modules (including admin/payment SDKs) before accepting traffic,
    # rather than charging their initialization to the first public API request.
    from django.urls import get_resolver

    _ = get_resolver().url_patterns
