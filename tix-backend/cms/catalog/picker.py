from __future__ import annotations

from typing import Any

from django.db.models import Q

from api.models import Category, Event, Performer, Tournament
from api.services.search import event_search_q
from cms.catalog.navigation import (
    FOOTBALL_CATEGORY_FILTER,
    MUSIC_CATEGORY_FILTER,
    category_filter_from_extra,
    effective_nav_extra,
)
from cms.models import NavItem
from cms.models import PageSection, SitePage
from cms.pages.catalogs.category_hub import section_uses_music_categories_accordion, section_uses_tournaments_accordion
from cms.pages.catalogs.homepage import (
    _event_to_section_item,
    _tournament_to_section_item,
    _upcoming_events,
)
from cms.pages.catalogs.music import MUSIC_HUB_SLUG
from cms.pages.event_slug import event_page_slug, event_public_href
from cms.pages.kinds import (
    DIRECTORY_ARTISTS,
    DIRECTORY_CITIES,
    DIRECTORY_COUNTRIES,
    DIRECTORY_FOOTBALL_TEAMS,
    DIRECTORY_FOOTBALL_TOURNAMENTS,
    DIRECTORY_VENUES,
)

PICKER_LIMIT = 20
MIN_QUERY_LEN = 2


def attach_picker_bg(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from cms.catalog.catalog_entity_bg import resolve_entity_bg_image

    patched: list[dict[str, Any]] = []
    for row in rows:
        payload = dict(row)
        from cms.catalog.icons import catalog_icon
        payload['icon'] = catalog_icon(payload.get('entity_type'), payload.get('title', ''))
        bg = resolve_entity_bg_image(
            str(payload.get('entity_type') or ''),
            str(payload.get('entity_id') or ''),
            label=str(payload.get('title') or ''),
        )
        if bg:
            payload['bg_image'] = bg
        patched.append(payload)
    return patched


def catalog_picker_kinds(section: PageSection, page: SitePage) -> list[str]:
    """Entity types admins can search when adding a catalog-linked section item."""
    if section_uses_music_categories_accordion(section, page):
        return ['performer', 'event', 'tournament', 'category']
    if section_uses_tournaments_accordion(section, page):
        return ['tournament', 'event', 'team', 'performer', 'category']

    key = section.key
    if key == 'entity-grid':
        if page.slug == DIRECTORY_FOOTBALL_TOURNAMENTS:
            return ['tournament', 'event', 'team', 'performer', 'category']
        if page.slug == DIRECTORY_FOOTBALL_TEAMS:
            return ['team', 'event', 'tournament']
        if page.slug == DIRECTORY_ARTISTS:
            return ['performer', 'event']
        if page.slug in (DIRECTORY_VENUES, DIRECTORY_CITIES, DIRECTORY_COUNTRIES):
            return ['event', 'tournament']
        return ['tournament', 'event', 'team', 'performer', 'category']

    by_key: dict[str, list[str]] = {
        'hero': ['event', 'tournament', 'team'],
        'upcoming-fixtures': ['event'],
        'featured-fixtures': ['event'],
        'popular-fixtures': ['event'],
        'featured-events': ['event'],
        'related-events': ['event'],
        'upcoming-events': ['event'],
        'popular-competitions': ['tournament', 'event'],
        'major-leagues': ['tournament', 'event'],
        'teams': ['team', 'performer', 'event'],
        'tournaments': ['tournament', 'event', 'team', 'performer', 'category'],
    }
    kinds = list(by_key.get(key, []))
    if not kinds and page.page_type == SitePage.TYPE_ENTITY_DETAIL and key in (
        'upcoming-fixtures',
        'related-events',
        'upcoming-events',
    ):
        kinds = ['event']
    extra = section.extra or {}
    if not kinds and extra.get('source') == 'catalog':
        kinds = ['tournament', 'event', 'team', 'performer', 'category']
    if kinds and kinds != ['event']:
        kinds = list(dict.fromkeys([*kinds, 'performer', 'category']))
    return kinds


def _page_nav_slug(page: SitePage) -> str:
    return (page.extra or {}).get('catalog_nav_slug') or page.slug


def _scoped_events(page: SitePage, section: PageSection):
    qs = _upcoming_events().select_related('performer_a', 'performer_b', 'tournament', 'venue')
    if section.key == 'popular-fixtures' and (page.extra or {}).get('entity_kind') == 'team':
        from cms.dynamic_pricing import _scope_events
        return qs.filter(pk__in=_scope_events(page).values('pk'))
    nav = _page_nav_slug(page)
    extra = section.extra or {}
    if page.page_type == SitePage.TYPE_HOMEPAGE:
        return qs
    if nav == 'football-tickets':
        return qs.filter(category_filter_from_extra(extra) or FOOTBALL_CATEGORY_FILTER)
    if nav == MUSIC_HUB_SLUG:
        return qs.filter(category_filter_from_extra(extra) or MUSIC_CATEGORY_FILTER)
    category_filter = category_filter_from_extra(extra)
    if category_filter is not None:
        return qs.filter(category_filter)
    return qs


def _scoped_tournaments(page: SitePage, section: PageSection):
    qs = Tournament.objects.all()
    nav = _page_nav_slug(page)
    extra = section.extra or {}
    if nav == 'football-tickets':
        return qs.filter(category_filter_from_extra(extra) or FOOTBALL_CATEGORY_FILTER)
    if nav == MUSIC_HUB_SLUG:
        return qs.filter(category_filter_from_extra(extra) or MUSIC_CATEGORY_FILTER)
    category_filter = category_filter_from_extra(extra)
    if category_filter is not None:
        return qs.filter(category_filter)
    return qs


def search_catalog_picker(
    section: PageSection,
    page: SitePage,
    kind: str,
    query: str,
    *,
    limit: int = PICKER_LIMIT,
) -> list[dict[str, Any]]:
    query = (query or '').strip()
    if len(query) < MIN_QUERY_LEN:
        return []

    if kind == 'category':
        return [{'entity_type': 'category', 'entity_id': str(c.pk), 'title': c.name, 'subtitle': c.parent.name if c.parent else '', 'detail': c.slug} for c in Category.objects.select_related('parent').filter(name__icontains=query).order_by('name')[:limit]]

    if kind == 'event':
        qs = _scoped_events(page, section).filter(
            event_search_q(query)
            | Q(category_name__icontains=query)
            | Q(parent_category_name__icontains=query)
            | Q(subcategory_name__icontains=query)
        ).order_by(
            'match_date',
            'match_name',
        )[:limit]
        return [_picker_result_from_event(event) for event in qs]

    if kind == 'tournament':
        qs = _scoped_tournaments(page, section).filter(
            Q(tournament_name__icontains=query)
            | Q(tournament_id__icontains=query)
            | Q(category_name__icontains=query)
            | Q(parent_category_name__icontains=query)
        ).order_by('-total_match', 'tournament_name')[:limit]
        return [_picker_result_from_tournament(row) for row in qs]

    if kind == 'performer':
        qs = Performer.objects.filter(Q(name__icontains=query) | Q(performer_id__icontains=query)).order_by(
            'name'
        )[:limit]
        return [_picker_result_from_performer(row) for row in qs]

    if kind == 'team':
        return _search_teams(page, section, query, limit=limit)

    return []


def _search_teams(page: SitePage, section: PageSection, query: str, *, limit: int) -> list[dict[str, Any]]:
    q = query.lower()
    seen: set[str] = set()
    results: list[dict[str, Any]] = []
    for event in _scoped_events(page, section).filter(
        Q(team_name_a__icontains=query)
        | Q(team_name_b__icontains=query)
        | Q(team_id_a__icontains=query)
        | Q(team_id_b__icontains=query)
    )[:200]:
        for team_id, name in ((event.team_id_a, event.team_name_a), (event.team_id_b, event.team_name_b)):
            if not name:
                continue
            key = team_id or name
            if key in seen:
                continue
            if q not in name.lower() and q not in (team_id or '').lower():
                continue
            seen.add(key)
            results.append(
                {
                    'entity_type': 'team',
                    'entity_id': key,
                    'title': name,
                    'subtitle': event.tournament_name or event.parent_category_name or '',
                    'detail': team_id or '',
                }
            )
            if len(results) >= limit:
                return results
    return results


def _picker_result_from_event(event: Event) -> dict[str, Any]:
    from cms.catalog.event_cards import event_card_extra_fields
    from cms.pages.catalogs.homepage import _event_date_line

    slug = event_page_slug(event)
    extra_fields = event_card_extra_fields(event)
    badge = (extra_fields.get('badge') or extra_fields.get('category_name') or '').strip()
    subtitle = ' · '.join(
        part
        for part in (
            badge,
            event.stadium_name,
            event.city_name,
            _event_date_line(event) or event.event_date_formatted,
        )
        if part
    )
    return {
        'entity_type': 'event',
        'entity_id': event.event_id,
        'title': event.match_name or event.event_id,
        'subtitle': subtitle,
        'detail': event_public_href(event, slug),
        'badge': badge,
        **extra_fields,
    }


def _picker_result_from_tournament(tournament: Tournament) -> dict[str, Any]:
    subtitle = tournament.category_name or tournament.parent_category_name or ''
    return {
        'entity_type': 'tournament',
        'entity_id': tournament.tournament_id,
        'title': tournament.tournament_name or tournament.tournament_id,
        'subtitle': subtitle,
        'detail': f'{tournament.total_match or 0} matches',
    }


def _picker_result_from_performer(performer: Performer) -> dict[str, Any]:
    return {
        'entity_type': 'performer',
        'entity_id': performer.performer_id,
        'title': performer.name or performer.performer_id,
        'subtitle': '',
        'detail': performer.performer_id,
    }


def _nav_root_item(nav_item: NavItem) -> NavItem:
    current = nav_item
    while current.parent_id:
        current = current.parent
    return current


def nav_catalog_picker_kinds(nav_item: NavItem) -> list[str]:
    """Entity types searchable when curating topbar / mega menu content."""
    root = _nav_root_item(nav_item)
    mega = (effective_nav_extra(root).get('mega') or '').strip()
    role = ((nav_item.extra or {}).get('nav_role') or '').strip()

    if mega in ('tournament_cascade', 'football_cascade'):
        return ['tournament', 'event', 'team']
    if mega == 'music_category_cascade':
        if role == 'music_category':
            return ['performer', 'event']
        return ['performer', 'event', 'tournament', 'category']
    if mega == 'performer_cascade':
        return ['performer', 'event']
    if mega == 'column_mega':
        if nav_item.pk == root.pk:
            return ['tournament', 'event', 'team', 'performer', 'category']
        return ['tournament', 'event', 'team', 'performer', 'category']
    if role == 'music_category':
        return ['performer', 'event']
    return ['tournament', 'event', 'team', 'performer', 'category']


def _nav_scope_events(nav_item: NavItem):
    root = _nav_root_item(nav_item)
    extra = effective_nav_extra(root)
    qs = _upcoming_events().select_related('performer_a', 'performer_b', 'tournament', 'venue')
    category_filter = category_filter_from_extra(extra)
    if category_filter is not None:
        qs = qs.filter(category_filter)
    role = ((nav_item.extra or {}).get('nav_role') or '').strip()
    if role == 'music_category':
        from cms.catalog.navigation import _music_category_event_filter

        qs = qs.filter(
            _music_category_event_filter(
                category_filter or MUSIC_CATEGORY_FILTER,
                nav_item.label,
                dict(nav_item.extra or {}),
            )
        )
    return qs


def _nav_scope_tournaments(nav_item: NavItem):
    # Editors may add any catalog tournament, including one without events yet.
    return Tournament.objects.all()


def search_nav_catalog(
    nav_item: NavItem,
    kind: str,
    query: str,
    *,
    limit: int = PICKER_LIMIT,
) -> list[dict[str, Any]]:
    query = (query or '').strip()
    if len(query) < MIN_QUERY_LEN:
        return []

    if kind == 'category':
        return [{'entity_type': 'category', 'entity_id': str(c.pk), 'title': c.name, 'subtitle': c.parent.name if c.parent else '', 'detail': c.slug} for c in Category.objects.select_related('parent').filter(name__icontains=query).order_by('name')[:limit]]

    if kind == 'event':
        qs = _nav_scope_events(nav_item).filter(
            event_search_q(query)
            | Q(category_name__icontains=query)
            | Q(parent_category_name__icontains=query)
            | Q(subcategory_name__icontains=query)
        ).order_by('match_date', 'match_name')[:limit]
        return [_picker_result_from_event(event) for event in qs]

    if kind == 'tournament':
        qs = _nav_scope_tournaments(nav_item).filter(
            Q(tournament_name__icontains=query)
            | Q(tournament_id__icontains=query)
            | Q(category_name__icontains=query)
            | Q(parent_category_name__icontains=query)
        ).order_by('-total_match', 'tournament_name')[:limit]
        return [_picker_result_from_tournament(row) for row in qs]

    if kind == 'performer':
        qs = Performer.objects.filter(Q(name__icontains=query) | Q(performer_id__icontains=query)).order_by(
            'name'
        )[:limit]
        return [_picker_result_from_performer(row) for row in qs]

    if kind == 'team':
        return _search_teams_nav(nav_item, query, limit=limit)

    return []


def _search_teams_nav(nav_item: NavItem, query: str, *, limit: int) -> list[dict[str, Any]]:
    q = query.lower()
    seen: set[str] = set()
    results: list[dict[str, Any]] = []
    for event in _nav_scope_events(nav_item).filter(
        Q(team_name_a__icontains=query)
        | Q(team_name_b__icontains=query)
        | Q(team_id_a__icontains=query)
        | Q(team_id_b__icontains=query)
    )[:200]:
        for team_id, name in ((event.team_id_a, event.team_name_a), (event.team_id_b, event.team_name_b)):
            if not name:
                continue
            key = team_id or name
            if key in seen:
                continue
            if q not in name.lower() and q not in (team_id or '').lower():
                continue
            seen.add(key)
            results.append(
                {
                    'entity_type': 'team',
                    'entity_id': key,
                    'title': name,
                    'subtitle': event.tournament_name or event.parent_category_name or '',
                    'detail': team_id or '',
                }
            )
            if len(results) >= limit:
                return results
    return results


def catalog_row_for_entity(
    entity_type: str,
    entity_id: str,
    section: PageSection,
    page: SitePage,
) -> dict[str, Any] | None:
    """Build a section-item payload from catalog tables when the entity is not in the live section list."""
    entity_type = (entity_type or '').strip()
    entity_id = (entity_id or '').strip()
    if not entity_type or not entity_id:
        return None

    if entity_type == 'category':
        category = Category.objects.filter(pk=entity_id).first()
        if category:
            return {'title': category.name, 'slug': category.slug, 'href': category_storefront_href(category), 'image_url': category.bg_image, 'extra': {'source': 'catalog', 'entity_type': 'category', 'entity_id': str(category.pk)}}

    if entity_type == 'event':
        event = _scoped_events(page, section).filter(event_id=entity_id).first()
        if event is None and section.key != 'popular-fixtures':
            event = Event.objects.filter(event_id=entity_id).first()
        if event:
            return _event_to_section_item(event, '', 0)

    if entity_type == 'tournament':
        tournament = _scoped_tournaments(page, section).filter(tournament_id=entity_id).first()
        if tournament is None:
            tournament = Tournament.objects.filter(tournament_id=entity_id).first()
        if tournament:
            return _tournament_to_section_item(tournament, '', 0)

    if entity_type == 'performer':
        performer = Performer.objects.filter(performer_id=entity_id).first()
        if performer:
            from cms.pages.catalogs.music import _performer_slug

            slug = _performer_slug(performer)
            return {
                'title': performer.name or performer.performer_id,
                'subtitle': '',
                'slug': slug,
                'href': f'/{slug}',
                'image_url': performer.image or '',
                'badge': '',
                'extra': {
                    'source': 'catalog',
                    'entity_type': 'performer',
                    'entity_id': performer.performer_id,
                },
            }

    if entity_type == 'team':
        event = (
            _scoped_events(page, section)
            .filter(Q(team_id_a=entity_id) | Q(team_id_b=entity_id) | Q(team_name_a=entity_id) | Q(team_name_b=entity_id))
            .first()
        )
        if event:
            name = event.team_name_a if event.team_id_a == entity_id or event.team_name_a == entity_id else event.team_name_b
            from django.utils.text import slugify

            slug = slugify(name) or entity_id
            from cms.pages.entity_storefront_href import resolve_team_storefront_href
            return {
                'title': name or entity_id,
                'subtitle': event.tournament_name or '',
                'slug': slug,
                'href': resolve_team_storefront_href(team_id=entity_id, team_name=name),
                'image_url': event.team_image_a or event.team_image_b or '',
                'badge': '',
                'extra': {
                    'source': 'catalog',
                    'entity_type': 'team',
                    'entity_id': entity_id,
                },
            }

    return None


def category_storefront_href(category):
    from django.db import connection
    pages = SitePage.objects.filter(is_published=True).order_by('id')
    if connection.features.supports_json_field_contains:
        page = pages.filter(extra__category_ids__contains=[category.pk]).first()
    else:
        page = next((row for row in pages.only('slug', 'extra').iterator()
                     if isinstance((row.extra or {}).get('category_ids'), list)
                     and category.pk in row.extra['category_ids']), None)
    if page:
        extra = page.extra or {}
        return extra.get('storefront_href') or '/' + str(extra.get('category_slug') or page.slug)
    from cms.pages.sports_category_pages import page_slug_for_category
    return '/' + page_slug_for_category(category)
