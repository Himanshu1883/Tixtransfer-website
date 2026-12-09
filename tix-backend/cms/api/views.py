import copy

from django.db.models import Q

from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from cms.api.base import APIView

from api.services.search import event_search_q
from cms.locale import DEFAULT_LOCALE, serialize_active_locales
from cms.pages.catalogs.entity_detail import _event_item
from cms.pages.catalogs.homepage import _upcoming_events
from cms.media_assets import asset_public_url, public_image_variants
from cms.models import CmsMediaAsset, SitePage
from cms.i18n import (
    CMS_PAGE_SECTION,
    CMS_SECTION_ITEM,
    fetch_catalog_name_map,
    fetch_translation_maps,
    localize_section,
)
from cms.section_tabs import apply_page_tab_filter
from cms.site_images import rewrite_image_urls
from cms.pages.resolve import (
    get_or_create_published_artist_page,
    get_or_create_published_entity_page,
    get_or_create_published_team_page,
    get_or_create_published_event_page,
    get_or_create_published_tournament_page,
)
from cms.pages.directory_filter import (
    apply_directory_entity_filters,
    directory_list_query,
    filter_directory_payload,
)
from cms.http import cms_json_response
from cms.pages.directory_lazy import DIRECTORY_LAZY_SLUGS, apply_directory_lazy_api
from cms.pages.teams_directory import resolve_directory_page_slug
from cms.public_cache import serialize_public_page
from cms.services import (
    get_or_ensure_published_category_hub,
    get_page_by_type,
    get_published_page,
    serialize_auth_modals,
    serialize_page,
    serialize_section,
)


def envelope(payload, request, *, cache_slug: str | None = None) -> Response:
    query_keys = set(request.query_params.keys())
    cache_variant_is_page = query_keys.issubset({'lang', 'locale'})
    if cache_slug and not cache_variant_is_page:
        return cms_json_response(payload, request)
    if cache_slug and cache_variant_is_page:
        cached = _cached_response(request, cache_slug)
        if cached is not None:
            return cached
    return cms_json_response(payload, request, cache_slug=cache_slug)


def _cached_response(request, cache_slug: str) -> Response | None:
    from cms.http import get_rewritten_page_for_version
    from cms.public_cache import cache_version

    version = cache_version()
    cached = get_rewritten_page_for_version(cache_slug, _request_locale(request), version)
    if cached is None:
        return None
    return cms_json_response(cached, request, cache_slug=cache_slug)


def _finalize_directory_payload(page: SitePage, payload: dict, request) -> dict:
    if page.page_type == SitePage.TYPE_DIRECTORY and page.slug in DIRECTORY_LAZY_SLUGS:
        return apply_directory_lazy_api(payload, request)
    return payload


def _envelope_published_page(request, page) -> Response:
    if request.query_params.get('events_only') in ('1', 'true'):
        from cms.event_pagination import events_only_payload
        return envelope(events_only_payload(page, request), request)
    cache_slug = None
    if set(request.query_params.keys()).issubset({'lang', 'locale'}):
        cache_slug = page.slug
    elif page.page_type == SitePage.TYPE_DIRECTORY and page.slug in DIRECTORY_LAZY_SLUGS:
        allowed = {'page', 'per_page', 'limit', 'q', 'search'}
        if set(request.query_params.keys()).issubset(allowed):
            cache_slug = page.slug
    # Only the complete unfiltered page response has a stable page cache key.
    if cache_slug and set(request.query_params.keys()).issubset({'lang', 'locale'}):
        cached = _cached_response(request, cache_slug)
        if cached is not None:
            return cached
    if request.query_params.get('view') == 'cards' and page.page_type == SitePage.TYPE_CATEGORY_HUB:
        from cms.catalog.navigation import _cards_only
        token = _cards_only.set(True)
        try:
            payload = serialize_page(page, locale=_request_locale(request))
        finally:
            _cards_only.reset(token)
    else:
        payload = serialize_public_page(page, locale=_request_locale(request), refresh_inventory=False)
    if page.page_type == SitePage.TYPE_DIRECTORY:
        payload = _finalize_directory_payload(page, payload, request)
    return envelope(payload, request, cache_slug=cache_slug)


def _request_locale(request) -> str:
    return getattr(request, 'locale', DEFAULT_LOCALE)


def _auth_section_payload(key: str, locale: str) -> dict | None:
    page = get_page_by_type(SitePage.TYPE_AUTH)
    if page is None or not page.is_published:
        return None
    section = page.sections.filter(key=key, is_visible=True).prefetch_related('items').first()
    if section is None:
        return None
    raw = serialize_section(section, include_hidden=False)
    if locale == DEFAULT_LOCALE:
        return raw
    specs = {
        CMS_PAGE_SECTION: [str(raw['id'])],
        CMS_SECTION_ITEM: [str(item['id']) for item in raw.get('items') or []],
    }
    cms_translations = fetch_translation_maps(specs, locale)
    return localize_section(
        raw,
        locale,
        cms_translations=cms_translations,
        catalog_name_map=fetch_catalog_name_map(locale),
        description_name_map=fetch_catalog_name_map(locale, field_name='description'),
    )


class CmsLocalesView(APIView):
    """Active storefront languages (from cms_site_locales)."""

    permission_classes = [AllowAny]

    def get(self, request):
        return envelope({'locales': serialize_active_locales(), 'locale': getattr(request, 'locale', DEFAULT_LOCALE)}, request)


class CmsPageDetailView(APIView):
    """Published CMS page by slug. Homepage sections or topbar menus depending on type."""

    permission_classes = [AllowAny]

    def get(self, request, slug: str):
        page = (
            get_published_page(slug)
            or get_or_create_published_event_page(slug)
            or get_or_create_published_tournament_page(slug)
            or get_or_create_published_entity_page(slug)
        )
        if page is None:
            return Response(
                {'error': {'status_code': 404, 'message': 'Page not found.', 'details': {}}},
                status=404,
            )
        return _envelope_published_page(request, page)


class CmsCurrenciesView(APIView):
    """The storefront currency menu and exchange rates (units per 1 GBP), api/services/currency.py.
    Event ticket pages show the event's own currency; everything else converts with these rates."""

    permission_classes = [AllowAny]

    def get(self, request):
        from rest_framework.response import Response
        from api.services.currency import public_currencies, refresh_if_stale

        refresh_if_stale()
        from cms.http import localize_response_display
        locale = _request_locale(request)
        payload = localize_response_display(public_currencies(), locale)
        return Response({'data': payload}, headers={
            'Cache-Control': 'public, max-age=60', 'Content-Language': locale,
        })


class CmsTrustpilotView(APIView):
    """Trustpilot's live rating and review count, for storefront components that show them
    outside CMS copy (cms/trustpilot_live.py)."""

    permission_classes = [AllowAny]

    def get(self, request):
        from rest_framework.response import Response
        from cms.trustpilot_live import public_stats

        return Response({'data': public_stats()}, headers={'Cache-Control': 'public, max-age=300'})


# One menu rebuild at a time per request variant; others serve the previous copy meanwhile.
MENU_BUILD_LOCK_SECONDS = 60
MENU_LATEST_TTL_SECONDS = 6 * 3600


class _CachedMenuView(APIView):
    """Cache the rendered public menu separately for each endpoint and locale."""

    permission_classes = [AllowAny]

    rendered_menu_cache = True
    wire_cache_prefix = 'cms:menu:json:v2:'

    @staticmethod
    def cacheable_menu_request(request):
        return (not request.user.is_authenticated and request.accepted_renderer.format == 'json'
                and set(request.query_params).issubset({'lang', 'locale', 'view'})
                and request.query_params.get('view', '') in ('', 'menu'))

    def get(self, request):
        from django.core.cache import cache
        from django.http import HttpResponse
        from django.utils.http import parse_etags
        from rest_framework.renderers import JSONRenderer
        from cms.public_cache import cache_version, public_cache_ttl
        import hashlib

        locale = _request_locale(request)
        # Cache the final JSON, including the live overlays, briefly. A CMS edit
        # changes the revision immediately. Query variants retain their own pipeline.
        if not self.cacheable_menu_request(request):
            return self._build(request, locale)
        compact = request.query_params.get('view') == 'menu'
        if not compact:
            # Expanded menus contain fixture prices. The base view's stable/wire
            # pipeline hydrates them and caps reuse; the long-lived menu cache is
            # only safe for the compact, event-free navigation structure.
            return self._build(request, locale)
        inventory_version = 0 if compact else cache.get('cms:inventory:wire-version', 0)
        identity = repr((cache_version(), inventory_version, locale, request.build_absolute_uri(request.path).rstrip('/'),
                         request.query_params.get('view', ''), request.accepted_media_type))
        key = self.wire_cache_prefix + hashlib.sha256(identity.encode()).hexdigest()
        # The same request without the revisions: the last menu built for it, served while one
        # thread rebuilds after a revision change. Every thread of every worker used to rebuild
        # the whole mega menu at once on each change, which pinned the CPUs.
        variant = repr((locale, request.build_absolute_uri(request.path).rstrip('/'),
                        request.query_params.get('view', ''), request.accepted_media_type))
        latest_key = self.wire_cache_prefix + 'latest:' + hashlib.sha256(variant.encode()).hexdigest()
        entry = cache.get(key)
        state = 'HIT' if entry is not None else 'BUILD'
        if entry is None:
            building = key + ':building'
            claimed = cache.add(building, 1, MENU_BUILD_LOCK_SECONDS)
            previous = None if claimed else cache.get(latest_key)
            if previous is not None:
                entry, state = previous, 'STALE'
            else:
                # This thread rebuilds (or nothing was ever built for this request: build it).
                try:
                    from cms.public_cache import cache_fill_lock
                    with cache_fill_lock(key):
                        entry = cache.get(key)
                        if entry is not None:
                            state = 'HIT'
                        else:
                            from api.services.event_listing_price import event_card_prices_catalog_only
                            with event_card_prices_catalog_only():
                                response = self._build(request, locale)
                            if response.status_code != 200:
                                return response
                            body = JSONRenderer().render(response.data, accepted_media_type=request.accepted_media_type)
                            headers = {name: response[name] for name in ('ETag', 'Cache-Control', 'X-CMS-Cache-Version')}
                            entry = body, headers
                            from cms.api.base import _listed_events_ttl
                            ttl = _listed_events_ttl(public_cache_ttl(), response.data)
                            if ttl > 0:
                                cache.set(key, entry, ttl)
                            cache.set(latest_key, entry, MENU_LATEST_TTL_SECONDS)
                finally:
                    if claimed:
                        cache.delete(building)
        body, headers = entry
        headers = {**headers, 'X-CMS-Cache': state}
        validators = parse_etags(request.headers.get('If-None-Match', ''))
        if '*' in validators or headers['ETag'] in [tag.removeprefix('W/') for tag in validators]:
            return HttpResponse(status=304, headers=headers)
        from cms.http import RenderedNavigationResponse
        return RenderedNavigationResponse(body, content_type='application/json', headers=headers)


class CmsNavigationView(_CachedMenuView):
    def _build(self, request, locale):
        page = get_page_by_type(SitePage.TYPE_TOPBAR)
        if page is None or not page.is_published:
            return Response(
                {'error': {'status_code': 404, 'message': 'Navigation is not published.', 'details': {}}},
                status=404,
            )
        if request.query_params.get('view') == 'menu':
            # Build only the initial menu contract. Never populate the full-page
            # cache with this projection; fixtures load separately on interaction.
            from cms.catalog.navigation import _menu_only
            token = _menu_only.set(True)
            try:
                return envelope(serialize_page(page, locale=locale), request)
            finally:
                _menu_only.reset(token)
        return _envelope_published_page(request, page)


class CmsFooterView(_CachedMenuView):
    """Convenience endpoint for the published site footer (menus + brand/guarantee sections)."""

    permission_classes = [AllowAny]

    def _build(self, request, locale):
        page = get_page_by_type(SitePage.TYPE_FOOTER)
        if page is None or not page.is_published:
            return Response(
                {'error': {'status_code': 404, 'message': 'Footer is not published.', 'details': {}}},
                status=404,
            )
        return _envelope_published_page(request, page)


class CmsLayoutView(_CachedMenuView):
    """Both published storefront menus, including event links, in one wire cache entry."""

    wire_cache_prefix = 'cms:layout:json:v3:'

    def _build(self, request, locale):
        from cms.http import _with_cache_headers, menu_payload, prepare_cms_payload

        compact = request.query_params.get('view') == 'menu'
        layout = {}
        for name, kind in (('navigation', SitePage.TYPE_TOPBAR), ('footer', SitePage.TYPE_FOOTER)):
            page = get_page_by_type(kind)
            if page is None or not page.is_published:
                layout[name] = None
                continue
            if compact:
                from cms.catalog.navigation import _menu_only
                token = _menu_only.set(True)
                try:
                    payload = serialize_page(page, locale=locale)
                finally:
                    _menu_only.reset(token)
            else:
                payload = serialize_public_page(page, locale=locale, refresh_inventory=False)
            # Page SEO graphs and the page-wide media index are served by the page API.
            menu = payload.copy()
            menu.pop('media', None)
            if isinstance(menu.get('seo'), dict):
                menu['seo'] = {key: value for key, value in menu['seo'].items() if key != 'structured_data'}
            data = prepare_cms_payload(menu, request, include_media_metadata=False)
            layout[name] = menu_payload(data, include_events=not compact)
        return _with_cache_headers(Response({'data': layout}), layout, request)


class CmsHomepageView(APIView):
    """Convenience endpoint for the published homepage, regardless of current slug."""

    permission_classes = [AllowAny]

    def get(self, request):
        page = get_page_by_type(SitePage.TYPE_HOMEPAGE)
        if page is None or not page.is_published:
            return Response(
                {'error': {'status_code': 404, 'message': 'Homepage is not published.', 'details': {}}},
                status=404,
            )
        if request.query_params.get('events_only') in ('1', 'true'):
            return _envelope_published_page(request, page)
        tab = (request.query_params.get('tab') or request.query_params.get('homepage_tab') or '').strip()
        if not tab and set(request.query_params.keys()).issubset({'lang', 'locale'}):
            cached = _cached_response(request, page.slug)
            if cached is not None:
                return cached
        payload = serialize_public_page(page, locale=_request_locale(request), refresh_inventory=False)
        if tab:
            payload = apply_page_tab_filter(copy.deepcopy(payload), tab)
            from cms.seo import attach_homepage_seo

            payload = attach_homepage_seo(page, payload)
            return envelope(payload, request)
        return envelope(payload, request, cache_slug=page.slug)


class CmsPopularTournamentsView(APIView):
    """Curated popular competitions / tournaments (canonical homepage section)."""

    permission_classes = [AllowAny]

    def get(self, request):
        if set(request.query_params.keys()).issubset({'lang', 'locale'}):
            cached = _cached_response(request, 'popular-tournaments')
            if cached is not None:
                return cached
        from cms.catalog.popular_tournaments_api import build_popular_tournaments_payload

        payload = build_popular_tournaments_payload(locale=_request_locale(request))
        return envelope(payload, request, cache_slug='popular-tournaments')


class CmsFootballCompetitionsView(APIView):
    """Same payload as popular-tournaments (storefront alias: football competitions)."""

    permission_classes = [AllowAny]

    def get(self, request):
        if set(request.query_params.keys()).issubset({'lang', 'locale'}):
            cached = _cached_response(request, 'football-competitions')
            if cached is not None:
                return cached
        from cms.catalog.popular_tournaments_api import build_popular_tournaments_payload

        payload = build_popular_tournaments_payload(locale=_request_locale(request))
        return envelope(payload, request, cache_slug='football-competitions')


class CmsPopularTeamsView(APIView):
    """Popular / browse-by-team cards (canonical homepage teams section)."""

    permission_classes = [AllowAny]

    def get(self, request):
        if set(request.query_params.keys()).issubset({'lang', 'locale'}):
            cached = _cached_response(request, 'popular-teams')
            if cached is not None:
                return cached
        from cms.catalog.popular_teams_api import build_popular_teams_payload

        payload = build_popular_teams_payload(locale=_request_locale(request))
        return envelope(payload, request, cache_slug='popular-teams')


class CmsFootballTicketsView(APIView):
    """Published football tickets category hub (/football-tickets)."""

    permission_classes = [AllowAny]

    def get(self, request):
        return _category_hub_response(request, 'football-tickets', 'Football tickets page is not published.')


class CmsFootballTeamsView(APIView):
    """Published football teams directory (/football-teams)."""

    permission_classes = [AllowAny]

    def get(self, request):
        return _directory_response(request, 'football-teams', 'Football teams page is not published.')


class CmsTeamsBrowseView(APIView):
    """Published browse-all-teams page (storefront /teams — same payload as football-teams)."""

    permission_classes = [AllowAny]

    def get(self, request):
        return _directory_response(request, 'teams', 'Teams browse page is not published.')


class CmsFootballTournamentsView(APIView):
    """Published football tournaments directory (/football-tournaments)."""

    permission_classes = [AllowAny]

    def get(self, request):
        return _directory_response(request, 'football-tournaments', 'Football tournaments page is not published.')


class CmsTournamentsBrowseView(APIView):
    """Browse all tournaments (storefront /football-tournaments — alias /api/cms/tournaments/)."""

    permission_classes = [AllowAny]

    def get(self, request):
        return _directory_response(request, 'tournaments', 'Football tournaments page is not published.')


class CmsArtistsView(APIView):
    """Published artists directory (/artists)."""

    permission_classes = [AllowAny]

    def get(self, request):
        return _directory_response(request, 'artists', 'Artists page is not published.')


class CmsArtistDetailView(APIView):
    """Published artist entity page by slug (e.g. taylor-swift-tickets)."""

    permission_classes = [AllowAny]

    def get(self, request, slug: str):
        return _entity_detail_response(request, slug, get_or_create_published_artist_page, 'Artist page not found.')


class CmsTeamDetailView(APIView):
    """Published team entity page by slug (e.g. arsenal-tickets)."""

    permission_classes = [AllowAny]

    def get(self, request, slug: str):
        return _entity_detail_response(request, slug, get_or_create_published_team_page, 'Team page not found.')


class CmsTournamentDetailView(APIView):
    """Published tournament entity page by slug (e.g. premier-league-tickets), plus ``hub`` when
    the page has tournament hub copy (see ``cms.api.tournament_hub``)."""

    permission_classes = [AllowAny]

    def get(self, request, slug: str):
        from urllib.parse import unquote
        from cms.api.tournament_hub import with_tournament_hub

        slug = unquote(unquote(slug))
        page = get_or_create_published_tournament_page(slug)
        return with_tournament_hub(request, page, lambda: _entity_detail_response(
            request,
            slug,
            lambda _slug: page,
            'Tournament page not found.',
        ))


class CmsPerformerDetailView(APIView):
    """Music/show performer CMS, backed by the existing editable entity page."""
    permission_classes = [AllowAny]

    def get(self, request, slug: str):
        from cms.pages.performer_pages import published_performer_page
        from cms.pages.performer_pages import performer_payload
        page = published_performer_page(slug)
        if page is None:
            return Response({'error': {'status_code': 404, 'message': 'Performer page not found.', 'details': {}}}, status=404)
        # Use a distinct response path: a tournament-shaped cache must never leak
        # football slots into a performer response.
        payload = serialize_public_page(page, locale=_request_locale(request), refresh_inventory=False)
        return envelope(performer_payload(payload, page), request)


class CmsSportsCategoryDetailView(APIView):
    """Published sports category page (/sports-tickets/<slug>, e.g. basketball-tickets). Same
    section keys and shapes as /sports-tickets/; created on first request for a Sports category."""

    permission_classes = [AllowAny]

    def get(self, request, slug: str):
        from cms.pages.sports_category_pages import get_or_create_published_sports_category_page

        return _entity_detail_response(
            request,
            slug,
            get_or_create_published_sports_category_page,
            'Sports category page not found.',
        )


class CmsSportsCategoriesView(APIView):
    """Published sports category pages: slug, title, image and storefront href."""

    permission_classes = [AllowAny]

    def get(self, request):
        from cms.pages.sports_category_pages import published_sports_category_pages

        rows = [
            {
                'slug': page.slug,
                'title': str((page.extra or {}).get('title') or page.title),
                'image_url': str((page.extra or {}).get('image_url') or ''),
                'href': f'/{page.slug}',
                'updated_at': page.updated_at.isoformat(),
            }
            for page in published_sports_category_pages()
        ]
        return envelope({'categories': rows}, request)


DEFAULT_EVENTS_PER_PAGE = 10
MAX_EVENTS_PER_PAGE = 100


def _clamp_page(value, default: int, *, minimum: int = 1, maximum: int | None = None) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    if parsed < minimum:
        return default
    if maximum is not None:
        return min(parsed, maximum)
    return parsed


def _category_filter(category: str) -> Q:
    return (
        Q(category_name__icontains=category)
        | Q(parent_category_name__icontains=category)
        | Q(subcategory_name__icontains=category)
        | Q(category__slug__iexact=category)
        | Q(category__name__iexact=category)
        | Q(category__parent__slug__iexact=category)
        | Q(category__parent__name__iexact=category)
    )


def _cms_events_category_q(category: str) -> Q:
    from cms.pages.catalogs.homepage import MUSIC_CATEGORY_ALIASES, music_events_filter_q

    key = (category or '').strip().lower().replace('_', '-')
    if key in MUSIC_CATEGORY_ALIASES:
        return music_events_filter_q()
    if key in ('football', 'soccer', 'football-tickets'):
        from cms.catalog.navigation import football_events_filter

        return football_events_filter()
    return _category_filter(category)


def _cms_events_search_q(search: str) -> Q:
    from cms.pages.catalogs.homepage import MUSIC_CATEGORY_ALIASES, music_events_filter_q

    key = (search or '').strip().lower().replace('_', '-')
    if key in MUSIC_CATEGORY_ALIASES:
        return music_events_filter_q()
    return event_search_q(search)


class CmsEventsView(APIView):
    """Upcoming catalog events as CMS storefront cards."""

    permission_classes = [AllowAny]

    def get(self, request):
        qs = _upcoming_events()
        cms_page = SitePage.objects.filter(slug='events', is_published=True).first()
        use_event_window = any(key in request.query_params for key in ('events_page', 'events_per_page', 'events_only', 'events_section'))
        event_section = cms_page.sections.filter(key='upcoming-events').first() if cms_page else None
        if cms_page and request.query_params.get('events_only') in ('1', 'true'):
            return _envelope_published_page(request, cms_page)
        if event_section and use_event_window:
            # Full and continuation responses share eligibility, curation and ordering.
            from api.models import Category
            from cms.event_pagination import _filter_queryset
            payload = copy.deepcopy(serialize_public_page(cms_page, locale=_request_locale(request), refresh_inventory=False))
            from cms.pages.catalogs.all_events import populate_tournament_sections
            populate_tournament_sections(payload, cms_page)
            # apply_event_pagination fills these existing page-number contract fields.
            payload.update(events=[], count=0, page=1, per_page=0)
            scoped = _filter_queryset(qs, request)
            payload['categories'] = [{'id': str(row.pk), 'label': row.name, 'value': row.name}
                                     for row in Category.objects.filter(events__in=scoped).distinct().order_by('name')]
            return envelope(payload, request)
        if event_section:
            from cms.catalog.curation import catalog_hidden_keys
            hidden = {key.split(':', 1)[1] for key in catalog_hidden_keys(event_section.extra) if key.startswith('event:')}
            hidden.update(str((item.extra or {}).get('entity_id')) for item in event_section.items.filter(is_visible=False) if (item.extra or {}).get('entity_type') == 'event')
            qs = qs.exclude(event_id__in=hidden)
            if not event_section.is_visible:
                qs = qs.none()
        search = (request.query_params.get('search') or request.query_params.get('q') or '').strip()
        if search:
            qs = qs.filter(_cms_events_search_q(search))
        category = (request.query_params.get('category') or '').strip()
        if category:
            qs = qs.filter(_cms_events_category_q(category))

        from api.filters.events import CmsEventFilterSet
        from rest_framework.exceptions import ValidationError
        # Search/category above retain their CMS-specific music and football aliases.
        filter_params = request.query_params.copy()
        filter_params.pop('search', None)
        filters = CmsEventFilterSet(filter_params, queryset=qs)
        if not filters.is_valid():
            raise ValidationError(filters.errors)
        start_date = filters.form.cleaned_data.get('date_from')
        end_date = filters.form.cleaned_data.get('date_to')
        if start_date and end_date and start_date > end_date:
            raise ValidationError({'date_to': 'Must be on or after date_from.'})
        qs = filters.qs

        page = _clamp_page(request.query_params.get('page'), 1)
        per_page = _clamp_page(
            request.query_params.get('per_page') or request.query_params.get('limit'),
            DEFAULT_EVENTS_PER_PAGE,
            maximum=MAX_EVENTS_PER_PAGE,
        )
        total = qs.count()
        start = (page - 1) * per_page
        pagination = None
        if use_event_window and cms_page is None:
            from cms.event_pagination import page_window
            rows, pagination = page_window(qs, {}, request)
            page, per_page = pagination['page'], pagination['per_page']
        else:
            rows = qs[start : start + per_page]
        events = [_event_item(event, index) for index, event in enumerate(rows)]
        if event_section:
            from cms.catalog.curation import merge_catalog_with_cms_items
            event_ids = {str(row['extra']['entity_id']) for row in events}
            events = [row for row in merge_catalog_with_cms_items(events, event_section, include_hidden=False) if str((row.get('extra') or {}).get('entity_id')) in event_ids]
        payload = copy.deepcopy(serialize_public_page(cms_page, locale=_request_locale(request), refresh_inventory=False)) if cms_page else {}
        from api.models import Category
        from cms.pages.catalogs.all_events import populate_tournament_sections
        if cms_page:
            populate_tournament_sections(payload, cms_page)
        for section in payload.get('sections', []):
            role = (section.get('extra') or {}).get('template_key') or section['key']
            if role == 'upcoming-events':
                section['items'] = events
        payload.update(events=events, count=total, page=page, per_page=per_page)
        if pagination is not None:
            payload['events_pagination'] = pagination
        request._cms_legacy_events_pagination = not use_event_window
        payload['categories'] = [{'id': str(row.pk), 'label': row.name, 'value': row.name} for row in Category.objects.filter(events__in=qs).distinct().order_by('name')]
        return envelope(payload, request)



class CmsEventDetailView(APIView):
    """Published event detail page — CMS sections plus full catalog event record."""

    permission_classes = [AllowAny]

    def get(self, request, slug: str):
        return _entity_detail_response(
            request,
            slug,
            get_or_create_published_event_page,
            'Event page not found.',
        )


def _entity_detail_response(request, slug: str, resolver, not_found_message: str) -> Response:
    page = resolver(slug)
    if page is None:
        return Response(
            {'error': {'status_code': 404, 'message': not_found_message, 'details': {}}},
            status=404,
        )
    return _envelope_published_page(request, page)


class CmsMusicShowTicketsView(APIView):
    """Published music & show tickets category hub (/categories/music on the storefront)."""

    permission_classes = [AllowAny]

    def get(self, request):
        return _category_hub_response(request, 'music-show-tickets', 'Music & show tickets page is not published.')


class CmsSportsTicketsView(APIView):
    """Published sports tickets category hub (/sports-tickets)."""

    permission_classes = [AllowAny]

    def get(self, request):
        return _category_hub_response(request, 'sports-tickets', 'Sports tickets page is not published.')


class CmsVenuesDirectoryView(APIView):
    """Published venues directory (/venues)."""

    permission_classes = [AllowAny]

    def get(self, request):
        return _directory_response(request, 'venues', 'Venues page is not published.')


class CmsCitiesDirectoryView(APIView):
    """Published cities directory (/cities)."""

    permission_classes = [AllowAny]

    def get(self, request):
        return _directory_response(request, 'cities', 'Cities page is not published.')


class CmsCountriesDirectoryView(APIView):
    """Published countries directory (/countries)."""

    permission_classes = [AllowAny]

    def get(self, request):
        return _directory_response(request, 'countries', 'Countries page is not published.')


class CmsMoreTicketsView(APIView):
    """Published more tickets hub (/categories/more on the storefront)."""

    permission_classes = [AllowAny]

    def get(self, request):
        return _category_hub_response(request, 'more-tickets', 'More tickets page is not published.')


def _category_hub_response(request, slug: str, not_published_message: str) -> Response:
    page = get_or_ensure_published_category_hub(slug)
    if page is None:
        return Response(
            {'error': {'status_code': 404, 'message': not_published_message, 'details': {}}},
            status=404,
        )
    return _envelope_published_page(request, page)


def _directory_response(request, slug: str, not_published_message: str) -> Response:
    slug = resolve_directory_page_slug(slug)
    page = get_published_page(slug)
    if page is None or page.page_type != SitePage.TYPE_DIRECTORY:
        return Response(
            {'error': {'status_code': 404, 'message': not_published_message, 'details': {}}},
            status=404,
        )
    payload = serialize_public_page(page, locale=_request_locale(request), refresh_inventory=False)
    payload = apply_directory_lazy_api(payload, request)
    return envelope(payload, request)


def _request_ticket_prefill(request) -> dict[str, str]:
    keys = (
        'event_id',
        'event_name',
        'event',
        'event_date',
        'venue',
        'quantity',
        'entity_kind',
        'entity_id',
        'team',
        'artist',
        'tournament',
    )
    prefill: dict[str, str] = {}
    for key in keys:
        value = (request.query_params.get(key) or '').strip()
        if not value:
            continue
        prefill[key] = value
    if 'event' in prefill and 'event_name' not in prefill:
        prefill['event_name'] = prefill['event']
    if 'team' in prefill and 'event_name' not in prefill:
        prefill['event_name'] = prefill['team']
    if 'artist' in prefill and 'event_name' not in prefill:
        prefill['event_name'] = prefill['artist']
    if 'tournament' in prefill and 'event_name' not in prefill:
        prefill['event_name'] = prefill['tournament']
    return prefill


class CmsRequestTicketView(APIView):
    """Request-ticket page copy, form labels, and optional query prefill for the storefront."""

    permission_classes = [AllowAny]

    def get(self, request):
        page = get_page_by_type(SitePage.TYPE_REQUEST_TICKET)
        if page is None or not page.is_published:
            return Response(
                {
                    'error': {
                        'status_code': 404,
                        'message': 'Request ticket page is not published.',
                        'details': {},
                    }
                },
                status=404,
            )
        payload = copy.deepcopy(serialize_public_page(page, locale=_request_locale(request), refresh_inventory=False))
        prefill = _request_ticket_prefill(request)
        if prefill:
            payload['prefill'] = prefill
        return envelope(payload, request)


class CmsAuthView(APIView):
    """Login, signup, forgot-password, and reset-password modal copy for the storefront."""

    permission_classes = [AllowAny]

    def get(self, request):
        page = get_page_by_type(SitePage.TYPE_AUTH)
        if page is None or not page.is_published:
            return Response(
                {'error': {'status_code': 404, 'message': 'Auth content is not published.', 'details': {}}},
                status=404,
            )
        return _envelope_published_page(request, page)


class CmsAuthModalView(APIView):
    """Single auth modal section: login, signup, forgot-password, or reset-password."""

    permission_classes = [AllowAny]

    def get(self, request, key: str):
        payload = _auth_section_payload(key, getattr(request, 'locale', DEFAULT_LOCALE))
        if payload is None:
            return Response(
                {'error': {'status_code': 404, 'message': 'Auth modal not found.', 'details': {}}},
                status=404,
            )
        return envelope(payload, request)


class CmsMediaAssetView(APIView):
    """Public metadata for an uploaded CMS image (URL, SEO name, alt text)."""

    permission_classes = [AllowAny]

    def get(self, request, pk):
        asset = CmsMediaAsset.objects.filter(pk=pk).first()
        if asset is None or not asset.file:
            return Response(
                {'error': {'status_code': 404, 'message': 'Media not found.', 'details': {}}},
                status=404,
            )
        from cms.media_metadata import serialize_media
        # Already a media record; avoid enriching it recursively as a page.
        return Response({'data': serialize_media(asset, request)})
