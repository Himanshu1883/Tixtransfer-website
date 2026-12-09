"""Serve final bytes only. Cache misses never trigger catalog queries/builds."""
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_safe
from redis.exceptions import RedisError
from .models import PageSnapshot


@require_safe
def snapshot(request, page):
    row = PageSnapshot.objects.filter(key=f'en/{page}').first()
    if row is None or not row.digest:
        response = JsonResponse({'error': {'status_code': 503,
            'message': 'Content is being prepared. Please try again shortly.',
            'details': {}}}, status=503)
        response['Cache-Control'] = 'no-store'
        response['Retry-After'] = '5'
        return response
    # Digest-addressed bytes cannot be overwritten by an older publisher.
    key = f'storefront:v1:{row.key}:{row.digest}'
    try:
        body = cache.get(key)
    except (RedisError, OSError):
        body = None
    if body is None:
        body = bytes(row.body)
        try:
            cache.set(key, body, timeout=86400)
        except (RedisError, OSError):
            pass
    response = HttpResponse(body, content_type='application/json; charset=utf-8')
    # No independent CDN/Next cache yet: each read sees the current snapshot revision.
    response['Cache-Control'] = 'no-store'
    response['X-Content-Revision'] = str(row.built_revision)
    response['X-Content-Stale'] = str(row.built_revision < row.requested_revision).lower()
    return response
