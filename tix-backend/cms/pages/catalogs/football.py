from __future__ import annotations

from typing import Any

from django.db.models import Q

from api.models import Event, Tournament
from cms.catalog.curation import apply_catalog_hidden
from cms.pages.catalogs.category_hub import resolve_category_hub_catalog_extra
from cms.pages.catalogs.homepage import (
    ADMIN_PREVIEW_EVENT_SCAN_CAP,
    _event_to_section_item,
    _is_concert_tournament,
    _limit_per_tab,
    _section_limit,
    _tournament_slug,
    _tournament_to_section_item,
    _upcoming_events,
    upcoming_events_list_cached,
    build_teams_section_items,
)
from cms.section_tabs import section_tab_labels
from cms.models import PageSection, SitePage
from cms.catalog.navigation import FOOTBALL_CATEGORY_FILTER, category_filter_from_extra, football_events_filter

FOOTBALL_CATALOG_SECTION_KEYS = frozenset(
    {
        'upcoming-fixtures',
        'featured-fixtures',
        'popular-competitions',
        'teams',
        'stats',
        'major-leagues',
    }
)


def section_uses_football_catalog(section: PageSection, page: SitePage) -> bool:
    if page.page_type == SitePage.TYPE_DIRECTORY:
        from cms.pages.catalogs.directory_hub import directory_uses_football_catalog

        return directory_uses_football_catalog(section, page)
    if page.page_type != SitePage.TYPE_CATEGORY_HUB:
        return False
    nav_slug = (page.extra or {}).get('catalog_nav_slug') or page.slug
    if nav_slug != 'football-tickets':
        return False
    extra = section.extra or {}
    if extra.get('source') == 'cms':
        return False
    if extra.get('source') == 'catalog':
        return True
    return section.key in FOOTBALL_CATALOG_SECTION_KEYS


def _football_events(limit: int, *, scan_cap: int | None = None) -> list[Event]:
    # Filter before limiting: broad Sports event labels must not hide football.
    count = min(limit, scan_cap) if scan_cap is not None else limit
    return list(_upcoming_events().filter(football_events_filter())[:count])


def _football_tournaments(limit: int, extra: dict[str, Any]) -> list[Tournament]:
    category_filter = category_filter_from_extra(extra) or FOOTBALL_CATEGORY_FILTER
    events_qs = _upcoming_events().filter(category_filter).exclude(tournament_id__isnull=True)
    tournament_ids = list(events_qs.values_list('tournament_id', flat=True).distinct())
    if not tournament_ids:
        return list(Tournament.objects.filter(FOOTBALL_CATEGORY_FILTER).order_by('-total_match')[:limit])
    from cms.catalog.tournament_order import sort_tournaments

    rows = list(Tournament.objects.filter(tournament_id__in=tournament_ids))
    return sort_tournaments(rows, extra, limit=limit)


def build_upcoming_fixtures_items(section_extra: dict[str, Any], extra: dict[str, Any]) -> list[dict[str, Any]]:
    # The storefront exposes 25 rows before Show more; include them in SSR.
    limit = max(25, _section_limit(section_extra, 25))
    items: list[dict[str, Any]] = []
    for index, event in enumerate(_football_events(limit)):
        items.append(_event_to_section_item(event, '', (index + 1) * 10))
    return items


def build_featured_fixtures_items(section_extra: dict[str, Any], extra: dict[str, Any]) -> list[dict[str, Any]]:
    limit = _section_limit(section_extra, 7)
    items: list[dict[str, Any]] = []
    for index, event in enumerate(_football_events(limit)):
        items.append(_event_to_section_item(event, 'Featured', (index + 1) * 10))
    return items


def build_football_popular_competitions_items(
    section_extra: dict[str, Any],
    extra: dict[str, Any],
    *,
    admin_preview: bool = False,
) -> list[dict[str, Any]]:
    from cms.catalog.popular_competitions import build_shared_popular_competitions_catalog

    return build_shared_popular_competitions_catalog(section_extra)


def build_major_leagues_items(section_extra: dict[str, Any], extra: dict[str, Any]) -> list[dict[str, Any]]:
    limit = _section_limit(section_extra, 5)
    items: list[dict[str, Any]] = []
    from cms.catalog.tournament_cards import tournament_bg_image

    from cms.pages.entity_storefront_href import resolve_tournament_storefront_href

    for index, tournament in enumerate(_football_tournaments(limit, extra)):
        slug = _tournament_slug(tournament.tournament_name or tournament.tournament_id)
        from cms.catalog.event_counts import batch_tournament_event_counts, format_upcoming_events_label

        body = tournament.category_name or tournament.parent_category_name or 'Football'
        bg = tournament_bg_image(tournament)
        event_count = batch_tournament_event_counts([tournament.tournament_id]).get(
            tournament.tournament_id,
            tournament.total_match or 0,
        )
        row: dict[str, Any] = {
            'id': tournament.tournament_id,
            'title': tournament.tournament_name or tournament.tournament_id,
            'subtitle': body,
            'body': format_upcoming_events_label(event_count, unit='match'),
            'event_count': event_count,
            'slug': slug,
            'href': resolve_tournament_storefront_href(tournament, slug=slug),
            'image_url': tournament.tournament_image or '',
            'badge': '',
            'is_visible': True,
            'sort_order': (index + 1) * 10,
            'extra': {
                'source': 'catalog',
                'entity_type': 'tournament',
                'entity_id': tournament.tournament_id,
                'event_count': event_count,
                'bg_image': bg,
            },
        }
        if bg:
            row['bg_image'] = bg
        items.append(row)
    return items


def build_football_stats_items(
    section_extra: dict[str, Any],
    extra: dict[str, Any],
    *,
    admin_preview: bool = False,
) -> list[dict[str, Any]]:
    tournament_total = len(_football_tournaments(8 if admin_preview else 50, extra))
    team_ids: set[str] = set()
    if not admin_preview:
        upcoming = _upcoming_events().filter(football_events_filter())
        for team_id_a, team_id_b in upcoming.values_list('team_id_a', 'team_id_b'):
            if team_id_a:
                team_ids.add(team_id_a)
            if team_id_b:
                team_ids.add(team_id_b)
    rows = [
        ('2,400+', 'Verified sellers', ''),
        ('18,000+', 'Football events listed', ''),
        ('1M+', 'Fans served since 2006', ''),
        ('4.8/5', 'Average review score', ''),
    ]
    items: list[dict[str, Any]] = []
    for index, (value, title, body) in enumerate(rows, start=1):
        items.append(
            {
                'id': f'football-stat-{index}',
                'title': title,
                'subtitle': '',
                'body': body,
                'slug': f'stat-{index}',
                'href': '',
                'image_url': '',
                'badge': '',
                'is_visible': True,
                'sort_order': index * 10,
                'extra': {
                    'source': 'catalog',
                    'entity_type': 'stat',
                    'entity_id': str(index),
                    'value': value,
                    'tournament_count': tournament_total,
                },
            }
        )
    return items


def build_category_hub_catalog_section_items(
    section_key: str,
    page: SitePage,
    section: PageSection,
    *,
    apply_hidden: bool = True,
    admin_preview: bool = False,
) -> list[dict[str, Any]] | None:
    nav_slug = (page.extra or {}).get('catalog_nav_slug') or page.slug
    if nav_slug == 'music-show-tickets':
        from cms.pages.catalogs.music import build_music_category_hub_section_items

        return build_music_category_hub_section_items(
            section_key,
            page,
            section,
            apply_hidden=apply_hidden,
            admin_preview=admin_preview,
        )
    if nav_slug == 'sports-tickets':
        from cms.pages.catalogs.sports import build_sports_category_hub_section_items

        return build_sports_category_hub_section_items(
            section_key,
            page,
            section,
            apply_hidden=apply_hidden,
            admin_preview=admin_preview,
        )
    if nav_slug == 'more-tickets':
        from cms.pages.catalogs.more_tickets import build_more_tickets_section_items

        return build_more_tickets_section_items(
            section_key,
            page,
            section,
            apply_hidden=apply_hidden,
        )
    if not section_uses_football_catalog(section, page):
        return None
    merged = resolve_category_hub_catalog_extra(page, section)
    section_extra = dict(section.extra or {})
    scan_cap = ADMIN_PREVIEW_EVENT_SCAN_CAP if admin_preview else None
    preview_limit = min(_section_limit(section_extra, 8), 4) if admin_preview else None

    def _upcoming_preview():
        limit = preview_limit or _section_limit(section_extra, 8)
        items: list[dict[str, Any]] = []
        for index, event in enumerate(_football_events(limit, scan_cap=scan_cap)):
            items.append(_event_to_section_item(event, '', (index + 1) * 10))
        return items

    def _featured_preview():
        limit = preview_limit or _section_limit(section_extra, 7)
        items: list[dict[str, Any]] = []
        for index, event in enumerate(_football_events(limit, scan_cap=scan_cap)):
            items.append(_event_to_section_item(event, 'Featured', (index + 1) * 10))
        return items

    builders = {
        'upcoming-fixtures': _upcoming_preview if admin_preview else lambda: build_upcoming_fixtures_items(section_extra, merged),
        'featured-fixtures': _featured_preview if admin_preview else lambda: build_featured_fixtures_items(section_extra, merged),
        'popular-competitions': lambda: build_football_popular_competitions_items(
            section_extra,
            merged,
            admin_preview=admin_preview,
        ),
        'teams': lambda: build_teams_section_items(
            {**section_extra, 'source': 'catalog'},
            event_scan_cap=scan_cap,
        ),
        'stats': lambda: build_football_stats_items(section_extra, merged, admin_preview=admin_preview),
        'major-leagues': lambda: build_major_leagues_items(
            {**section_extra, **({'catalog_limit': 3} if admin_preview else {})},
            merged,
        ),
    }
    builder = builders.get(section_key)
    if not builder:
        return None
    items = builder()
    return apply_catalog_hidden(items, section_extra) if apply_hidden else items
