"""Cache successful public CMS reads after DRF authentication and permissions."""
from functools import wraps
import hashlib
import json
from time import perf_counter, time

from django.core.cache import cache
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.renderers import JSONRenderer
from rest_framework.views import APIView as DRFAPIView

from cms.cache_observability import record, request_url, outcomes
from cms.http import cms_json_response, RenderedNavigationResponse
from cms.public_cache import PAGE_PAYLOAD_VERSION, cache_version, with_cms_request_memo, memoize_catalog_rows, public_cache_ttl


def _snapshot_response(snapshot, request):
    body, headers = snapshot
    etag = headers.get('ETag', '')
    unchanged = bool(etag) and request.META.get('HTTP_IF_NONE_MATCH', '').strip() == etag
    response = RenderedNavigationResponse(b'' if unchanged else body, status=304 if unchanged else 200,
                            content_type='application/json')
    for name, value in headers.items():
        response[name] = value
    # Forward only the remaining lifetime, never a new 15s allowance per hit.
    # Old cache entries without a deadline remain usable here but are not reused
    # by the storefront. Subtracting transit time there is conservative.
    deadline = float(headers.get('X-CMS-Wire-Expires', 0))
    response['X-CMS-Cache-Remaining-Ms'] = str(max(0, min(15000, int((deadline - time()) * 1000))))
    state = (outcomes.get() or {}).get('wire', 'rebuild')
    response['X-CMS-Cache'] = 'HIT' if state in ('hit', 'wait_hit') else 'STALE' if state == 'stale' else 'BUILD'
    return response


@memoize_catalog_rows
def _next_catalogue_start():
    from api.models import Event
    return Event.objects.filter(match_date__gt=timezone.now()).order_by('match_date').values_list('match_date', flat=True).first()


def _catalogue_ttl(limit):
    now = timezone.now()
    next_date = _next_catalogue_start()
    return min(limit, int((next_date - now).total_seconds())) if next_date else limit


def _listed_events_ttl(limit, payload):
    """Seconds a cached payload may be kept: at most `limit`, and not past the start of any event
    it lists. Started events also leave every response as it is served (upcoming_payload), so
    this keeps counts and pagination exact, and covers the menu, whose cached bytes are served
    as they are."""
    from cms.catalog.public_events import next_listed_start
    start = next_listed_start(payload)
    return min(limit, int((start - timezone.now()).total_seconds())) if start else limit


def _structure_revision():
    """Stable structures follow content edits; wire hydration follows inventory."""
    from cms.public_cache import content_cache_version
    return f'c{content_cache_version()}', max(600, public_cache_ttl())


def _store_snapshot(key, response):
    if response.status_code != 200 or not isinstance(getattr(response, 'data', None), dict):
        return
    # Inventory still has a maximum 15-second wire-cache window.
    ttl = _catalogue_ttl(15)
    if ttl < 1:
        return
    headers = {name: response[name] for name in ('ETag', 'Cache-Control', 'X-CMS-Cache-Version') if response.has_header(name)}
    cache.set(key, (JSONRenderer().render(response.data), headers), ttl)


class APIView(DRFAPIView):
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        handler = cls.__dict__.get('get')
        if handler is None:
            return

        @wraps(handler)
        def cached_get(self, request, *args, **kwargs):
            # DRF dispatch performs authentication/permissions before calling get.
            # Never reuse authenticated or preview responses across visitors.
            if request.user and request.user.is_authenticated:
                return handler(self, request, *args, **kwargs)
            if any(k in request.query_params for k in ('preview', 'admin_preview', 'include_hidden')):
                return handler(self, request, *args, **kwargs)
            if (getattr(self, 'rendered_menu_cache', False) and self.cacheable_menu_request(request)
                    and request.query_params.get('view') == 'menu'):
                # The menu handler caches negotiated JSON bytes directly. Running the generic
                # pipeline as well decodes and serializes the same menu a second time.
                return handler(self, request, *args, **kwargs)
            from cms.cache_runtime import get_or_build
            identity = [request.build_absolute_uri(), getattr(request, 'locale', 'en')]
            digest = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
            structure_version, structure_ttl = _structure_revision()
            key = f'cms:read:v3:{PAGE_PAYLOAD_VERSION}:{structure_version}:{digest}'
            snapshot_key = key + ':wire:' + str(cache.get('cms:inventory:wire-version', 0))

            class Uncacheable(Exception):
                def __init__(self, response):
                    self.response = response

            def build_structure():
                from api.services.event_listing_price import event_card_prices_catalog_only
                with event_card_prices_catalog_only():
                    response = handler(self, request, *args, **kwargs)
                if (response.status_code != 200 or not response.get('X-CMS-Cache-Version')
                        or not isinstance(getattr(response, 'data', None), dict)
                        or set(response.data) != {'data'}):
                    raise Uncacheable(response)
                return response.data['data']

            def build_wire():
                payload = get_or_build(key, build_structure, layer='response',
                    fresh=structure_ttl, stale=1800)
                hydration_started = time()
                # Never serve raw stale bytes older than 15 seconds. Even stale
                # structures pass through the live clock/inventory overlay.
                response = cms_json_response(payload, request, prepared=True)
                if response.status_code != 200:
                    raise Uncacheable(response)
                headers = {name: response[name] for name in
                    ('ETag', 'Cache-Control', 'X-CMS-Cache-Version') if response.has_header(name)}
                headers['X-CMS-Wire-Expires'] = str(hydration_started + 15)
                return JSONRenderer().render(response.data), headers

            try:
                snapshot = get_or_build(snapshot_key, build_wire, layer='wire',
                    fresh=10, stale=5, max_age=15)
                from cms.cache_runtime import local_set
                emergency_key = 'wire-emergency:' + hashlib.sha256(request.build_absolute_uri().encode()).hexdigest()
                local_set(emergency_key, snapshot_key + ':swr-v1', 15)
                return _snapshot_response(snapshot, request)
            except Uncacheable as exc:
                return exc.response

        @wraps(cached_get)
        def timed_get(self, request, *args, **kwargs):
            started = perf_counter()
            from config.cache_backend import cache_io
            from cms.cache_runtime import ERRORS, CacheBusy, error, local_get
            from cms.cache_observability import logger
            io = {'reads': 0, 'errors': 0}
            io_token = cache_io.set(io)
            emergency_key = 'wire-emergency:' + hashlib.sha256(request.build_absolute_uri().encode()).hexdigest()
            outcome_token = outcomes.set({})
            token = request_url.set(request.build_absolute_uri())
            try:
                try:
                    response = cached_get(self, request, *args, **kwargs)
                except ERRORS:
                    error('request', emergency_key)
                    anonymous = not (request.user and request.user.is_authenticated)
                    preview = any(k in request.query_params for k in ('preview', 'admin_preview', 'include_hidden'))
                    mapped = local_get(emergency_key) if anonymous and not preview else None
                    saved = local_get(mapped) if mapped else None
                    if saved and saved['expires'] > time():
                        record('wire', 'stale', mapped)
                        response = _snapshot_response(saved['value'], request)
                    else:
                        raise CacheBusy() from None

            finally:
                from django.conf import settings
                if getattr(settings, 'CMS_CACHE_OBSERVABILITY', False):
                    logger.info('cms_cache_io url_id=%s reads=%d errors=%d excessive=%s',
                        hashlib.sha256(request.build_absolute_uri().encode()).hexdigest(),
                        io['reads'], io['errors'], io['reads'] > 10)
                states = outcomes.get() or {}
                outcomes.reset(outcome_token)
                cache_io.reset(io_token)
                request_url.reset(token)
            response['X-CMS-Cache-Layers'] = ','.join(f'{k}={v}' for k, v in sorted(states.items()))
            response['Server-Timing'] = f'cms;dur={(perf_counter() - started) * 1000:.1f}'
            if not response.has_header('X-CMS-Cache'):
                response['X-CMS-Cache'] = 'BUILD'
            return response

        cls.get = with_cms_request_memo(timed_get)
