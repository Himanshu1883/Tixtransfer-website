"""Fast CMS HTTP responses: ETag, Cache-Control, rewritten-payload cache."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from django.conf import settings
from django.http import HttpResponse
from django.utils.functional import cached_property
from rest_framework.response import Response

from cms.public_cache import PAGE_PAYLOAD_VERSION, cache_version, get_cached_catalog_blob, set_cached_catalog_blob
from cms.site_images import rewrite_image_urls

CMS_CACHE_CONTROL = getattr(
    settings,
    'CMS_HTTP_CACHE_CONTROL',
    'no-store, no-cache, must-revalidate, max-age=0',
)



class RenderedNavigationResponse(HttpResponse):
    """Serve cached JSON bytes; decode only for callers inspecting response.data."""

    @cached_property
    def data(self):
        return json.loads(self.content)


def _etag_for(payload: Any) -> str:
    raw = json.dumps(payload, separators=(',', ':'), default=str, ensure_ascii=False)
    digest = hashlib.md5(raw.encode('utf-8')).hexdigest()
    return f'{cache_version()}-{digest}'


def _rewritten_cache_key(slug: str, locale: str, host: str) -> str:
    # Host-agnostic: same JSON for localhost vs 127.0.0.1 (Postman/browser).
    return f'rewritten:{PAGE_PAYLOAD_VERSION}:{cache_version()}:{slug}:{locale}'


def get_rewritten_page(slug: str, locale: str, host: str) -> Any | None:
    return get_cached_catalog_blob(_rewritten_cache_key(slug, locale, host))


def get_rewritten_page_for_version(slug: str, locale: str, version: int) -> Any | None:
    return get_cached_catalog_blob(f'rewritten:{PAGE_PAYLOAD_VERSION}:{version}:{slug}:{locale}')


def set_rewritten_page(slug: str, locale: str, host: str, payload: Any) -> None:
    set_cached_catalog_blob(_rewritten_cache_key(slug, locale, host), payload)


def omit_source_page(value: Any) -> Any:
    """Keep import provenance internal, including in previously cached payloads."""
    if isinstance(value, dict):
        return {key: omit_source_page(child) for key, child in value.items() if key != 'source_page'}
    if isinstance(value, (list, tuple)):
        return [omit_source_page(child) for child in value]
    return value


def cms_json_response(payload: Any, request, *, cache_slug: str | None = None, prepared: bool = False) -> Response:
    data = prepare_cms_payload(payload, request, cache_slug=cache_slug, prepared=prepared)
    return _with_cache_headers(Response({'data': data}), data, request)


def prepare_cms_payload(payload: Any, request, *, cache_slug: str | None = None, prepared: bool = False,
                        include_media_metadata: bool = True):
    # The initial storefront shell needs links, not every event's inventory and
    # stadium data. Keep the full endpoint for the menu's lazy event request.
    compact_menu = (request.GET.get('view') == 'menu' and
                    request.path.rstrip('/').endswith(('/cms/navigation', '/cms/footer')))
    if compact_menu:
        payload = menu_payload(payload)
        cache_slug = None  # Never replace the complete page's shared cache.
    locale = getattr(request, 'locale', 'en')
    host = request.get_host()
    version = cache_version()
    rewritten = payload if prepared else None
    if cache_slug:
        cached = get_rewritten_page_for_version(cache_slug, locale, version)
        if cached is not None:
            rewritten = cached
    from cms.catalog.catalog_entity_bg import enrich_catalog_backgrounds

    from django.core.cache import caches
    from django.core.cache.backends.redis import RedisCache
    shared_cache = isinstance(caches['default'], RedisCache)
    # With shared invalidation, unchanged cached images need no database refresh/rewrite.
    # LocMem keeps its compatibility refresh because other workers cannot invalidate it.
    if not prepared and (rewritten is None or not shared_cache):
        rewritten = rewrite_image_urls(
            enrich_catalog_backgrounds(payload if rewritten is None else rewritten), request)
        from cms.catalog.music_hrefs import normalize_music_catalog_cards
        rewritten = normalize_music_catalog_cards(omit_source_page(rewritten))
        if cache_slug:
            set_rewritten_page(cache_slug, locale, host, rewritten)
    from cms.event_pagination import apply_event_pagination
    # A prepared response is already paginated for this exact URL/locale.
    # Rebuilding every section here duplicated counts, cards and filter queries.
    paginated = rewritten if prepared else apply_event_pagination(rewritten, request)
    if paginated is not rewritten:
        rewritten = rewrite_image_urls(paginated, request)
    from cms.inventory_snapshots import refresh_cms_inventory
    from cms.catalog.public_events import upcoming_payload
    from cms.seo import ensure_section_heading_tags
    from cms.dynamic_pricing import refresh_fixture_tables
    # upcoming_payload returns a fresh tree; inventory can update it without a second deep copy.
    fixture_prices = any(part in request.path.split('/') for part in (
        'tournaments', 'teams', 'football-teams', 'artists', 'performers', 'sports-categories',
        'music-show-categories', 'categories', 'pages', 'sports-tickets', 'more-tickets',
        'football-tickets', 'music-show-tickets'))
    rewritten = refresh_fixture_tables(refresh_cms_inventory(
        upcoming_payload(rewritten), copy_payload=False, fixture_prices=fixture_prices))
    if not prepared:
        rewritten = ensure_section_heading_tags(rewritten)
        from cms.event_controls import attach_event_controls
        rewritten = attach_event_controls(rewritten, locale)
    from cms.team_market import attach_team_market
    rewritten = attach_team_market(rewritten, locale)
    from cms.seo import refresh_volatile_page_copy
    rewritten = refresh_volatile_page_copy(rewritten, locale)
    rewritten = localize_response_display(rewritten, locale)
    from cms.event_lifecycle import localize_lifecycle_payload
    rewritten=localize_lifecycle_payload(rewritten,locale)
    from cms.media_metadata import attach_media_metadata
    # Media/rights and control settings are already present in prepared responses;
    # editing them invalidates the response version. Only live fields need work.
    if not prepared and include_media_metadata:
        rewritten = attach_media_metadata(rewritten, request)
    return rewritten


def menu_payload(payload, *, include_events=False):
    """Match the storefront's slim menu contract without mutating cached pages."""
    if not isinstance(payload, dict):
        return payload
    unused = {'seat_categories', 'background_image', 'bg_image', 'admin_edit_url',
              'country_name', 'category_name', 'category_id', 'city_name',
              'availability', 'request_ticket', 'is_group_match', 'match_time', 'source', 'tab'}
    footer = payload.get('page_type') == 'footer'

    def item(row):
        extra = row.get('extra') or {}
        result = {key: row[key] for key in ('id', 'label', 'slug', 'href', 'icon', 'badge',
                  'open_in_new_tab', 'is_visible', 'sort_order') if key in row}
        result.update(description='', image_url='',
                      extra={key: value for key, value in extra.items() if key not in unused},
                      children=[] if footer else [item(child) for child in row.get('children', [])
                          if include_events or (child.get('extra') or {}).get('entity_type') != 'event'])
        return result

    return {**payload, 'menus': [{**menu, 'items': [item(row) for row in menu.get('items', [])]}
                               for menu in payload.get('menus', [])]}


def _with_cache_headers(response: Response, data: Any, request, *, version: int | None = None) -> Response:
    # The hub's generation clock is diagnostic, not a content change. A weak
    # validator can ignore that timestamp while still covering every live value.
    weak = isinstance(data, dict) and isinstance(data.get('hub'), dict) and 'generated_at' in data['hub']
    semantic_data = {**data, 'hub': {key: value for key, value in data['hub'].items() if key != 'generated_at'}} if weak else data
    etag = _etag_for(semantic_data)
    quoted = ('W/' if weak else '') + f'"{etag}"'
    version = str(version if version is not None else cache_version())
    inm = (request.META.get('HTTP_IF_NONE_MATCH') or '').strip()
    validators = [value.strip().removeprefix('W/') for value in inm.split(',')]
    if '*' in validators or f'"{etag}"' in validators or etag in validators:
        response = Response(status=304)
        response['ETag'] = quoted
        response['Cache-Control'] = CMS_CACHE_CONTROL
        response['X-CMS-Cache-Version'] = version
        return response
    response['ETag'] = quoted
    response['Cache-Control'] = CMS_CACHE_CONTROL
    response['X-CMS-Cache-Version'] = version
    return response


def localize_response_display(payload, locale, *, live_stats=True):
    """Shared final display pass for page, SEO and live-module API projections.

    Trustpilot's current rating and review count replace the figures stored in CMS copy
    (cms/trustpilot_live.py). That runs last, after the Arabic dictionary has matched the stored text.
    """
    if locale == 'ar':
        from cms.arabic_display import localize_public_display, fetch_payload_names, fetch_payload_exact_translations
        from cms.dynamic_pricing import localize_price_tables
        names = fetch_payload_names(payload)
        payload = localize_price_tables(payload, names)
        payload = localize_public_display(payload, names, fetch_payload_exact_translations(payload))
    if live_stats:
        from cms.trustpilot_live import apply_live_trustpilot
        payload = apply_live_trustpilot(payload, locale)
    return payload
