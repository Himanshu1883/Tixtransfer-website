"""Public route registry for SEO. Read-only; never seeds pages during crawling."""
import threading
from urllib.parse import unquote, urlsplit
from uuid import UUID

from django.core.cache import cache

from cms.derived_cache import cached_model_metadata
from cms.models import SitePage
from cms.public_cache import catalog_index_ttl, content_cache_version

PUBLIC_TYPES = ('homepage', 'content', 'category_hub', 'directory', 'entity_detail')
PAGE_PATHS = {
    'about-us': '/about', 'contact-us': '/contact', 'music-show-tickets': '/music-and-show-tickets',
    'more-tickets': '/categories/more', 'more': '/categories/more', 'football-teams': '/football-teams',
    'football-tournaments': '/football-tournaments',
    # /artists has no page of its own (SEO tasks 19 and 28): artists are listed on the music hub, so
    # the directory's canonical is the hub and it leaves the sitemap (one entry per URL).
    'artists': '/music-and-show-tickets',
}
PRIVATE_PREFIXES = ('/admin', '/api', '/checkout', '/confirmation', '/login', '/reset-password', '/go-to-cart',
                    '/profile', '/my-account', '/account', '/cart', '/orders', '/payment-methods',
                    '/track-order', '/auth', '/register', '/forgot-password', '/verify-email')


def normalize_path(value):
    path = unquote(urlsplit(str(value or '/')).path)
    for language in ('en', 'ar'):
        if path == '/' + language or path.startswith('/' + language + '/'):
            path = path[len(language) + 1:]
            break
    from cms.pages.entity_storefront_href import normalize_storefront_href
    return normalize_storefront_href('/' + path.strip('/')) if path.strip('/') else '/'


def is_private_path(path):
    path = normalize_path(path)
    return any(path == prefix or path.startswith(prefix + '/') for prefix in PRIVATE_PREFIXES)


@cached_model_metadata('page-path')
def page_path(page, catalog=None):
    """Resolve catalog overrides in bounded queries when building the registry."""
    extra = page.extra or {}
    if page.page_type not in PUBLIC_TYPES:
        return ''
    if extra.get('entity_kind') == 'venue' and extra.get('venue_view', 'detail') == 'detail':
        from cms.venue_pages import venue_ticket_href
        return venue_ticket_href(extra.get('venue_slug') or page.slug)
    if extra.get('entity_kind') == 'venue' and extra.get('venue_view') == 'seating-plan':
        from cms.venue_pages import venue_seating_href
        return venue_seating_href(extra.get('venue_slug') or page.slug)
    if extra.get('blog_id'):
        from cms.models import BlogPost
        try:UUID(str(extra['blog_id']))
        except (ValueError,TypeError,AttributeError):return ''
        post=catalog.get(('blog',str(extra['blog_id']))) if catalog is not None else BlogPost.objects.filter(pk=extra['blog_id']).first()
        return '/blog/'+post.slug if post and post.is_published else ''
    if page.page_type == SitePage.TYPE_ENTITY_DETAIL and extra.get('entity_kind') == 'city':
        from api.models import City
        from cms.pages.catalogs.places import city_public_href
        identifier = str(extra.get('catalog_id') or '')
        city = catalog.get(('city', identifier)) if catalog is not None else City.objects.filter(pk=identifier).first() if identifier else None
        if city:
            return city_public_href(city)
    explicit = (extra.get('seo') or {}).get('public_path')
    if explicit:
        return normalize_path(explicit)
    if page.page_type == SitePage.TYPE_HOMEPAGE:
        return '/'
    if page.page_type != SitePage.TYPE_ENTITY_DETAIL:
        return PAGE_PATHS.get(page.slug) or normalize_path(extra.get('storefront_path') or page.slug)
    kind = extra.get('entity_kind')
    if kind == 'music_show_category' and extra.get('category_slug'):
        # The public URL is the category slug (/festivals-tickets); the page row may be stored as
        # music-show-festivals-tickets when the plain slug was taken.
        return normalize_path(str(extra['category_slug']))
    identifier = str(extra.get('catalog_id') or extra.get('entity_id') or extra.get('event_id') or '')
    if catalog is None:
        from api.models import City, Event, Performer, Tournament
        model = {'team': Performer, 'tournament': Tournament, 'event': Event}.get(kind)
        row = model.objects.filter(pk=identifier).first() if model else None
    else:
        row = catalog.get((kind, identifier))
    custom = (extra.get('storefront_href') if extra.get('competition_scope') else '') or getattr(row, 'storefront_href', '') or extra.get('storefront_href')
    if custom:
        return normalize_path(custom)
    slug = extra.get('storefront_slug') or page.slug
    if kind == 'team':
        # Use the same default as team cards. Bare country names are reserved
        # by the storefront's country redirects, not national-team routes.
        from cms.pages.entity_storefront_href import resolve_team_storefront_href
        return resolve_team_storefront_href(slug=slug)
    if kind == 'event':
        if row:
            from cms.pages.event_slug import event_public_href
            # SEO discovery uses the evergreen overview; ticket cards still use
            # event_public_href unchanged to open the seat map directly.
            return event_public_href(row, slug).split('/event/', 1)[0]
        return ''  # Removed catalog events must not produce dead sitemap URLs.
    if kind == 'city':
        # Live address /<country>/<city> when the city's country is known (SEO task 01).
        from cms.pages.catalogs.places import city_country_slug
        country = city_country_slug(str(extra.get('title') or getattr(row, 'name', '') or slug))
        if country:
            return f'/{country}/{slug}'
    prefix = {'team': '', 'tournament': '', 'artist': '/music-and-show-tickets',
              'venue': '/venues', 'city': '/cities', 'country': '/countries'}.get(kind, '')
    return f'{prefix}/{slug}'


def route_catalog(pages):
    """Load the catalogue needed for routing in bounded queries."""
    from api.models import City, Event, Performer, Tournament
    from cms.models import BlogPost
    ids, blog_ids = {}, []
    for page in pages:
        extra = page.extra or {}
        ids.setdefault(extra.get('entity_kind'), []).append(str(extra.get('catalog_id') or extra.get('entity_id') or extra.get('event_id') or ''))
        try:blog_ids.append(str(UUID(str(extra.get('blog_id')))))
        except (ValueError,TypeError,AttributeError):pass
    catalog = {('blog',str(post.pk)):post for post in BlogPost.objects.filter(pk__in=blog_ids).only('id', 'slug', 'is_published')}
    for kind, model in (('team', Performer), ('tournament', Tournament), ('event', Event), ('city', City)):
        if ids.get(kind):
            # Routing needs identities and URL overrides, not catalogue images or stadium data.
            fields = ('event_id', 'match_name', 'tournament_name', 'external_numeric_id') if kind == 'event' else ('pk', 'slug', 'name') if kind == 'city' else ('pk', 'storefront_href')
            catalog.update({(kind, str(row.pk)): row for row in model.objects.filter(pk__in=[identifier for identifier in ids[kind] if identifier]).only(*fields)})
    return catalog


def all_page_paths(pages=None):
    """{page pk: public path} for every page (or the given pages), using one prebuilt catalogue."""
    pages = list(SitePage.objects.only('id', 'slug', 'page_type', 'extra')) if pages is None else list(pages)
    catalog = route_catalog(pages)
    return {page.pk: page_path(page, catalog) for page in pages}


# The routing table (~3,600 pages) is needed by almost every public request (seo/page, media/page).
# Each worker keeps the current one in memory, and only one rebuild runs at a time: after a cache
# version change everyone else keeps using the previous table for the few seconds the rebuild
# takes. Before this, every thread of every worker rebuilt it at once on each version change.
_registry_memo: dict = {'key': None, 'value': None}
_registry_lock = threading.Lock()
_REGISTRY_BUILD_LOCK_SECONDS = 60


def route_registry():
    # Paths only, never stock or prices: keyed on the content revision, which ticket checks don't
    # rotate (CMS and catalogue edits do).
    key = f'cms:seo:routes:v10:{content_cache_version()}'
    marker = key + ':ok'  # tiny companion key: the in-memory copy is used only while it exists
    # Redis I/O releases the GIL: another request can replace the memo while
    # this request checks its marker. Keep the matching key/value together.
    memo = _registry_memo.copy()
    if memo['key'] == key and cache.get(marker):
        return memo['value']
    saved = cache.get(key)
    if saved is not None:
        _registry_memo.update(key=key, value=saved)
        if not cache.get(marker):
            cache.set(marker, 1, catalog_index_ttl())
        return saved
    stale = _registry_memo['value']
    # Another thread of this worker is rebuilding: keep serving the previous table meanwhile.
    if not _registry_lock.acquire(blocking=stale is None):
        return stale
    try:
        saved = cache.get(key)
        if saved is not None:
            _registry_memo.update(key=key, value=saved)
            return saved
        building = key + ':building'
        claimed = cache.add(building, 1, _REGISTRY_BUILD_LOCK_SECONDS)
        # Another worker is rebuilding: keep serving the previous table meanwhile. (With no previous
        # table at all, just after start, this worker builds its own rather than serve nothing.)
        if not claimed and stale is not None:
            return stale
        try:
            result = _build_route_registry()
            cache.set(key, result, catalog_index_ttl())
            cache.set(marker, 1, catalog_index_ttl())
            _registry_memo.update(key=key, value=result)
            return result
        finally:
            if claimed:
                cache.delete(building)
    finally:
        _registry_lock.release()


def _build_route_registry():
    pages = list(SitePage.objects.filter(page_type__in=PUBLIC_TYPES).only('id', 'slug', 'page_type', 'extra').order_by('pk'))
    catalog = route_catalog(pages)
    by_path, paths = {}, {}
    for page in pages:
        path = page_path(page, catalog)
        if not path or is_private_path(path):
            continue
        paths[page.pk] = path
        aliases = {path, '/' + page.slug}
        extra = page.extra or {}
        kind = extra.get('entity_kind')
        if kind == 'tournament':
            aliases.update('/' + prefix + '/' + page.slug for prefix in ('football-tickets', 'tournaments', 'competitions', 'sports-tickets'))
        elif kind == 'event':
            aliases.add('/events/' + str(extra.get('catalog_id') or extra.get('event_id') or page.slug))
        elif kind == 'venue' and extra.get('venue_view', 'detail') == 'detail':
            venue = extra.get('venue_slug') or page.slug.removesuffix('-tickets')
            aliases.update({'/' + venue, '/venues/' + venue, '/' + venue + '-tickets'})
        for alias in aliases:
            by_path.setdefault(normalize_path(alias), page.pk)
        # An explicitly mapped route takes precedence over an alias.
        by_path[path] = page.pk
    # Routes are version-invalidated by CMS/catalogue edits; no live prices are stored here.
    return {'by_path': by_path, 'paths': paths, 'entities': _entity_page_index()}


def _entity_page_index():
    """Published pages by catalogue identity: (kind, 'catalog'|'entity', id) -> [(pk, page_type, slug,
    storefront_href)], lowest pk first. Event pages used to find their team, tournament and performer
    pages with JSON-field queries, which MySQL cannot index: every lookup scanned every page.

    Only the small JSON fields are read. Like the query filters it replaces (extra__catalog_id=<str>),
    only string ids are matched."""
    index = {}
    rows = SitePage.objects.filter(is_published=True).order_by('pk').values_list(
        'id', 'page_type', 'slug', 'extra__entity_kind', 'extra__catalog_id', 'extra__entity_id',
        'extra__storefront_href')
    for pk, page_type, slug, kind, catalog_id, entity_id, href in rows:
        if not kind or not isinstance(kind, str):
            continue
        ref = (pk, page_type, slug, str(href) if href else '')
        for field, value in (('catalog', catalog_id), ('entity', entity_id)):
            if value and isinstance(value, str):
                index.setdefault((kind, field, value), []).append(ref)
    return index


def entity_page_refs(kinds, catalog_id, *, entity_id=True, page_type=None):
    """Published pages for a catalogue entity, lowest pk first: [(pk, page_type, slug, storefront_href)].

    Matches extra.catalog_id (and extra.entity_id unless entity_id=False) exactly, as the
    JSON-field filters it replaces did, from the route table instead of a scan of every page."""
    if not catalog_id:
        return []
    index = route_registry().get('entities') or {}
    key = str(catalog_id)
    found = {}
    for kind in kinds:
        for field in ('catalog', 'entity') if entity_id else ('catalog',):
            for ref in index.get((kind, field, key), ()):
                found[ref[0]] = ref
    return [ref for _, ref in sorted(found.items()) if page_type is None or ref[1] == page_type]


def entity_pages(kinds, catalog_id, **options):
    """The published pages for a catalogue entity, lowest pk first (one primary-key query).

    The map can lag a CMS edit for a moment (it is rebuilt after the commit), so each row is
    checked again: a page unpublished or re-pointed since is never returned.
    """
    refs = entity_page_refs(kinds, catalog_id, **options)
    if not refs:
        return []
    fields = ('catalog', 'entity') if options.get('entity_id', True) else ('catalog',)
    key = str(catalog_id)
    page_type = options.get('page_type')
    pages = SitePage.objects.filter(pk__in=[ref[0] for ref in refs], is_published=True).in_bulk()
    found = []
    for ref in refs:
        page = pages.get(ref[0])
        if page is None or page_type not in (None, page.page_type):
            continue
        extra = page.extra if isinstance(page.extra, dict) else {}
        if extra.get('entity_kind') in kinds and any(str(extra.get(f'{field}_id') or '') == key for field in fields):
            found.append(page)
    return found


def first_entity_page(kinds, catalog_id, **options):
    """The lowest-pk published page for a catalogue entity, or None."""
    return next(iter(entity_pages(kinds, catalog_id, **options)), None)


def page_for_path(path):
    if is_private_path(path):
        return None
    pk = route_registry()['by_path'].get(normalize_path(path))
    page=SitePage.objects.filter(pk=pk).first() if pk else None
    if page and (page.extra or {}).get('blog_id') and normalize_path(path)!=page_path(page):return None
    return page
