"""More tickets cross-category hub catalog builders."""

from __future__ import annotations

from typing import Any

from cms.catalog.curation import apply_catalog_hidden
from cms.pages.catalogs.category_hub import resolve_category_hub_catalog_extra
from cms.pages.catalogs.homepage import (
    _event_to_section_item,
    _section_limit,
    _team_keys_from_events,
    _tournament_keys_from_events,
    _upcoming_events,
    _years_experience_value,
    build_catalog_stats_items,
)
from cms.catalog.popular_competitions import build_shared_popular_competitions_catalog
from cms.models import PageSection, SitePage

MORE_HUB_SLUG = 'more-tickets'

MORE_CATALOG_SECTION_KEYS = frozenset(
    {
        'popular-events',
        'upcoming-fixtures',
        'featured-events',
        'popular-competitions',
        'stats',
        'featured-artists',
    }
)


def section_uses_more_tickets_catalog(section: PageSection, page: SitePage) -> bool:
    if page.page_type != SitePage.TYPE_CATEGORY_HUB:
        return False
    nav_slug = (page.extra or {}).get('catalog_nav_slug') or page.slug
    if nav_slug != MORE_HUB_SLUG:
        return False
    extra = section.extra or {}
    if extra.get('source') == 'cms':
        return False
    if extra.get('source') == 'catalog':
        return True
    return section.key in MORE_CATALOG_SECTION_KEYS


def _scoped_events(limit: int, section_extra: dict[str, Any], merged: dict[str, Any]):
    from cms.catalog.event_filters import apply_catalog_extra_to_event_qs

    qs = apply_catalog_extra_to_event_qs(_upcoming_events(), merged, section_extra)
    return list(qs.order_by('match_date', 'match_name')[:limit])


def build_more_stats_items(section_extra: dict[str, Any], merged: dict[str, Any]) -> list[dict[str, Any]]:
    from cms.catalog.event_filters import apply_catalog_extra_to_event_qs
    qs = apply_catalog_extra_to_event_qs(_upcoming_events(), merged, section_extra)
    rows = [
        (str(qs.count()), 'Live events listed', ''),
        (str(qs.exclude(stadium_name='').values('stadium_name').distinct().count()), 'Venues covered', ''),
        (str(qs.exclude(city_name='').values('city_name').distinct().count()), 'Cities worldwide', ''),
        (_years_experience_value(), 'Years experience', ''),
    ]
    items: list[dict[str, Any]] = []
    for index, (value, title, body) in enumerate(rows, start=1):
        items.append(
            {
                'id': f'more-stat-{index}',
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
                },
            }
        )
    return items


def build_more_why_us_stats_items(section_extra: dict[str, Any], merged: dict[str, Any]) -> list[dict[str, Any]]:
    qs = _upcoming_events()
    tournament_count = len(_tournament_keys_from_events(qs))
    team_count = len(_team_keys_from_events(qs))
    event_count = qs.count()
    rows = [
        ('Tournaments', str(tournament_count), ''),
        ('Teams', f'{team_count}+', ''),
        ('Events', f'{event_count}+', ''),
        ('Years Experience', _years_experience_value(), ''),
    ]
    return build_catalog_stats_items(
        qs,
        stat_rows=rows,
        tournament_total=tournament_count,
        team_total=team_count,
    )


def build_popular_events_items(section_extra: dict[str, Any], merged: dict[str, Any]) -> list[dict[str, Any]]:
    limit = _section_limit(section_extra, 8)
    return [
        _event_to_section_item(event, '', (index + 1) * 10)
        for index, event in enumerate(_scoped_events(limit, section_extra, merged))
    ]


def build_more_tickets_section_items(
    section_key: str,
    page: SitePage,
    section: PageSection,
    *,
    apply_hidden: bool = True,
) -> list[dict[str, Any]] | None:
    if not section_uses_more_tickets_catalog(section, page):
        return None
    merged = resolve_category_hub_catalog_extra(page, section)
    section_extra = dict(section.extra or {})
    if section_key in ('popular-events', 'upcoming-fixtures', 'featured-events'):
        items = build_popular_events_items(section_extra, merged)
    elif section_key == 'popular-competitions':
        items = build_shared_popular_competitions_catalog(section_extra)
    elif section_key == 'stats':
        items = build_more_stats_items(section_extra, merged)
    else:
        return None
    return apply_catalog_hidden(items, section_extra) if apply_hidden else items
