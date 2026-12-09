"""Single source of truth for tournament / team storefront URLs (set in catalog admin)."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from django.db.models import Q

from api.models import Performer, Tournament
from cms.models import SitePage
from cms.pages.kinds import ENTITY_TEAM, ENTITY_TOURNAMENT
from cms.public_cache import memoize_catalog_rows


@memoize_catalog_rows
def performer_navigation_index() -> dict[str, Performer]:
    """Read lightweight performer navigation fields once per CMS request."""
    return {row.performer_id: row for row in Performer.objects.only(
        'performer_id', 'name', 'storefront_href', 'bg_image',
    ).order_by()}


def navigation_performer(team_id: str) -> Performer | None:
    from cms.public_cache import _request_memo
    if _request_memo.get() is not None:
        return performer_navigation_index().get(team_id)
    return Performer.objects.filter(pk=team_id).only('name', 'storefront_href', 'bg_image').first()


@lru_cache(maxsize=4096)
def normalize_storefront_href(path: str) -> str:
    value = (path or '').strip()
    if not value:
        return ''
    # Old homepage cards may store either relative or absolute competition URLs.
    # Rewrite only this known redirect, retaining tracking parameters/fragments.
    from urllib.parse import urlsplit, urlunsplit
    parts = urlsplit(value)
    if not parts.netloc or parts.hostname in ('1boxoffice.com', 'www.1boxoffice.com',
                                               'uat.1boxoffice.com', 'sandbox.1boxoffice.com'):
        route = parts.path
        for language in ('en', 'ar'):
            if route.startswith('/' + language + '/'):
                route = route[len(language) + 1:]
                break
        if route.rstrip('/') == '/competitions/europa-league':
            return urlunsplit(('', '', '/europa-league-tickets', parts.query, parts.fragment))
        if route.rstrip('/') in ('/faq', '/faqs'):
            return urlunsplit(('', '', '/faq', parts.query, parts.fragment))
    if value.startswith(('http://', 'https://', 'mailto:', 'tel:', '#')):
        return value
    value = value if value.startswith('/') else f'/{value}'
    for locale in ('en', 'ar'):
        if value == f'/{locale}':
            return '/'
        if value.startswith(f'/{locale}/'):
            value = value[len(locale) + 1:]
            break
    if value.startswith('/cities/'):
        from urllib.parse import urlsplit, urlunsplit
        from api.models import City
        from cms.pages.catalogs.places import city_public_href, city_source_routes
        parts = urlsplit(value)
        slug = parts.path.removeprefix('/cities/').strip('/')
        canonical_slug = 'milano' if slug == 'milan' else slug
        country = city_source_routes().get(canonical_slug)
        if country:
            return urlunsplit(parts._replace(path=f'/{country}/{canonical_slug}'))
        if slug and '/' not in slug:
            city = City.objects.filter(slug=slug, is_published=True).first()
            if city:
                return urlunsplit(parts._replace(path=city_public_href(city)))
    if value.startswith('/venues/'):
        from urllib.parse import urlsplit, urlunsplit
        from cms.venue_pages import venue_ticket_href
        parts = urlsplit(value)
        venue = parts.path.removeprefix('/venues/').rstrip('/')
        if venue and '/' not in venue and not venue.endswith('-seating-plan'):
            return urlunsplit(parts._replace(path=venue_ticket_href(venue)))
    if value.rstrip('/') in ('/more', '/categories/more'):
        return '/categories/more'
    for prefix in ('/teams/', '/categories/'):
        if value.startswith(prefix):
            value = '/' + value[len(prefix):]
            break
    if value.startswith('/sports-tickets/'):
        suffix = value[len('/sports-tickets/'):]
        # Tournaments and sports category pages both live at /<slug> (e.g. /basketball-tickets).
        if suffix.split('/', 1)[0].endswith('-tickets'):
            value = '/' + suffix
    prefix = '/football-tickets/'
    if value.startswith(prefix):
        suffix = value[len(prefix):]
        slug, separator, rest = suffix.partition('/')
        if slug.endswith('-tickets'):
            value = f'/{slug}{separator}{rest}'
    return value


def _page_extra_href(page: SitePage | None) -> str:
    if page is None:
        return ''
    extra = page.extra or {}
    return normalize_storefront_href(str(extra.get('storefront_href') or ''))


@lru_cache(maxsize=1)
def _entity_page_href_index() -> dict[tuple[str, str], str]:
    """entity_kind, catalog_id -> storefront_href from CMS entity pages."""
    index: dict[tuple[str, str], str] = {}
    # Page extra contains large imported content packs; fetch only URL identity fields.
    rows = SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL).values_list(
        'extra__entity_kind', 'extra__catalog_id', 'extra__entity_id', 'extra__storefront_href', 'extra__competition_scope',
    )
    for kind, catalog_id, entity_id, stored_href, competition_scope in rows:
        if competition_scope:
            continue
        kind = str(kind or '').strip()
        if kind not in (ENTITY_TEAM, ENTITY_TOURNAMENT):
            continue
        catalog_id = str(catalog_id or entity_id or '').strip()
        if not catalog_id:
            continue
        href = normalize_storefront_href(str(stored_href or ''))
        if href:
            index[(kind, catalog_id)] = href
    return index


def clear_entity_page_href_index_cache() -> None:
    _entity_page_href_index.cache_clear()


def default_tournament_storefront_href(
    tournament_name: str,
    tournament_id: str,
    *,
    page_slug: str | None = None,
) -> str:
    """Computed fallback path (no DB); safe to call from directory helpers."""
    from cms.pages.factory import entity_page_slug
    from cms.content.tournament_catalog_sync import storefront_href_for_slug

    slug = page_slug or entity_page_slug(tournament_name, tournament_id)
    return storefront_href_for_slug(tournament_name, slug)


def resolve_tournament_storefront_href(
    tournament: Tournament,
    *,
    slug: str | None = None,
) -> str:
    custom = normalize_storefront_href(getattr(tournament, 'storefront_href', '') or '')
    if custom:
        return custom
    page_href = _entity_page_href_index().get((ENTITY_TOURNAMENT, tournament.tournament_id), '')
    if page_href:
        return page_href
    from cms.pages.tournament_slug import tournament_page_slug

    page_slug = slug or tournament_page_slug(tournament)
    return default_tournament_storefront_href(
        tournament.tournament_name or '',
        tournament.tournament_id,
        page_slug=page_slug,
    )


def resolve_team_storefront_href(
    *,
    team_id: str = '',
    team_name: str = '',
    slug: str | None = None,
) -> str:
    tid = (team_id or '').strip()
    if tid:
        performer = navigation_performer(tid)
        if performer is not None:
            custom = normalize_storefront_href(performer.storefront_href or '')
            if custom:
                return custom
        page_href = _entity_page_href_index().get((ENTITY_TEAM, tid), '')
        if page_href:
            return page_href
    from cms.pages.teams_directory import team_storefront_slug

    team_slug = slug or team_storefront_slug(team_name)
    return f'/{team_slug}' if team_slug.endswith('-tickets') else f'/{team_slug}-tickets'


def batch_tournament_storefront_hrefs(tournament_ids: list[str]) -> dict[str, str]:
    ids = [str(t).strip() for t in tournament_ids if str(t).strip()]
    if not ids:
        return {}
    index = _entity_page_href_index()
    out: dict[str, str] = {}
    for row in Tournament.objects.filter(tournament_id__in=ids).only(
        'tournament_id',
        'tournament_name',
        'storefront_href',
    ):
        href = normalize_storefront_href(row.storefront_href or '')
        if not href:
            href = index.get((ENTITY_TOURNAMENT, row.tournament_id), '')
        if not href:
            from cms.pages.tournament_slug import tournament_page_slug

            href = default_tournament_storefront_href(
                row.tournament_name or '',
                row.tournament_id,
                page_slug=tournament_page_slug(row),
            )
        out[row.tournament_id] = href
    return out


def batch_team_storefront_hrefs(team_ids: list[str]) -> dict[str, str]:
    ids = [str(t).strip() for t in team_ids if str(t).strip()]
    if not ids:
        return {}
    index = _entity_page_href_index()
    performers = {
        row.performer_id: row
        for row in Performer.objects.filter(performer_id__in=ids).only('performer_id', 'name', 'storefront_href')
    }
    out: dict[str, str] = {}
    for tid in ids:
        performer = performers.get(tid)
        href = ''
        if performer is not None:
            href = normalize_storefront_href(performer.storefront_href or '')
        if not href:
            href = index.get((ENTITY_TEAM, tid), '')
        if not href:
            from cms.pages.teams_directory import team_storefront_slug
            team_slug = team_storefront_slug(performer.name if performer else '')
            href = f'/{team_slug}' if team_slug.endswith('-tickets') else f'/{team_slug}-tickets'
        out[tid] = href
    return out


def batch_tournament_hrefs_by_titles(titles: list[str]) -> dict[str, str]:
    """Match competitions/editorial cards to tournaments by display name."""
    needles = {str(t).strip().lower() for t in titles if str(t).strip()}
    if not needles:
        return {}
    rows = Tournament.objects.filter(tournament_name__in=list({t for t in titles if str(t).strip()})).only(
        'tournament_id',
        'tournament_name',
        'storefront_href',
    )
    index = _entity_page_href_index()
    out: dict[str, str] = {}
    for row in rows:
        key = (row.tournament_name or '').strip().lower()
        if key not in needles:
            continue
        href = normalize_storefront_href(row.storefront_href or '')
        if not href:
            href = index.get((ENTITY_TOURNAMENT, row.tournament_id), '')
        if not href:
            from cms.pages.tournament_slug import tournament_page_slug

            href = default_tournament_storefront_href(
                row.tournament_name or '',
                row.tournament_id,
                page_slug=tournament_page_slug(row),
            )
        out[key] = href
    return out


def apply_canonical_hrefs_to_cards(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Populate ``href`` on CMS card dicts from catalog storefront_href settings."""
    if not items:
        return items
    tournament_ids: list[str] = []
    team_ids: list[str] = []
    competition_titles: list[str] = []
    from cms.catalog.curation import item_entity_ref

    for item in items:
        ref = item_entity_ref(item)
        extra = item.get('extra') or {}
        if ref and ref[0] == 'tournament':
            tournament_ids.append(ref[1])
        elif ref and ref[0] == 'team':
            team_ids.append(ref[1])
        elif str(extra.get('entity_type') or '') == 'competition':
            title = str(item.get('title') or '').strip()
            if title:
                competition_titles.append(title)

    href_by_tid = batch_tournament_storefront_hrefs(tournament_ids)
    href_by_team = batch_team_storefront_hrefs(team_ids)
    href_by_title = batch_tournament_hrefs_by_titles(competition_titles)

    patched: list[dict[str, Any]] = []
    for item in items:
        row = dict(item)
        ref = item_entity_ref(row)
        extra = dict(row.get('extra') or {})
        href = ''
        if ref and ref[0] == 'tournament':
            href = href_by_tid.get(ref[1], '')
        elif ref and ref[0] == 'team':
            href = href_by_team.get(ref[1], '')
        elif str(extra.get('entity_type') or '') == 'competition':
            title_key = str(row.get('title') or '').strip().lower()
            href = href_by_title.get(title_key, '')
        if href:
            row['href'] = href
        patched.append(row)
    return patched


def sync_storefront_href_to_catalog_row(
    *,
    entity_kind: str,
    catalog_id: str,
    storefront_href: str,
) -> None:
    """Persist one editable storefront path on the catalog and its entity pages."""
    cid = (catalog_id or '').strip()
    href = normalize_storefront_href(storefront_href)
    if not cid:
        return
    if entity_kind == ENTITY_TOURNAMENT:
        Tournament.objects.filter(tournament_id=cid).update(storefront_href=href)
    elif entity_kind in (ENTITY_TEAM, 'artist'):
        Performer.objects.filter(performer_id=cid).update(storefront_href=href)
    pages = SitePage.objects.filter(
        page_type=SitePage.TYPE_ENTITY_DETAIL,
        extra__entity_kind=entity_kind,
    ).filter(Q(extra__catalog_id=cid) | Q(extra__entity_id=cid))
    for page in pages:
        extra = dict(page.extra or {})
        if href:
            extra['storefront_href'] = href
        else:
            extra.pop('storefront_href', None)
        page.extra = extra
        from cms.preserve import mark_cms_preserved

        page.extra = mark_cms_preserved(page.extra)
        page.save(update_fields=['extra', 'updated_at'])
    clear_entity_page_href_index_cache()
    from cms.public_cache import bump_public_cache

    bump_public_cache()
