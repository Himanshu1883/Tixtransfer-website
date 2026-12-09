"""Sports tickets hub catalog (non-football sports under Sports parent)."""

from __future__ import annotations

from typing import Any

from cms.catalog.navigation import category_filter_from_extra
from cms.pages.catalogs.category_hub import resolve_category_hub_catalog_extra
from cms.catalog.popular_competitions import build_shared_popular_competitions_catalog
from cms.pages.catalogs.football import build_major_leagues_items
from cms.pages.catalogs.homepage import (
    _event_to_section_item,
    _section_limit,
    _team_keys_from_events,
    _tournament_keys_from_events,
    _upcoming_events,
    _years_experience_value,
    build_catalog_stats_items,
)
from cms.models import PageSection, SitePage

SPORTS_HUB_SLUG = 'sports-tickets'

SPORTS_CATALOG_SECTION_KEYS = frozenset(
    {
        'upcoming-fixtures',
        'featured-fixtures',
        'popular-competitions',
        'teams',
        'stats',
        'tournaments',
    }
)


def build_sports_stats_items(section_extra: dict[str, Any], extra: dict[str, Any]) -> list[dict[str, Any]]:
    filt = category_filter_from_extra(extra)
    qs = _upcoming_events().filter(filt)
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


def _sports_href_prefix(merged: dict[str, Any]) -> str:
    prefix = str(merged.get('href_prefix') or '/sports-tickets').rstrip('/')
    return prefix


def build_sports_major_leagues_items(section_extra: dict[str, Any], merged: dict[str, Any]) -> list[dict[str, Any]]:
    prefix = _sports_href_prefix(merged)
    items = build_major_leagues_items(section_extra, merged)
    for row in items:
        slug = row.get('slug') or ''
        if slug and not str(row.get('href') or '').startswith(prefix):
            row['href'] = f'{prefix}/{slug}-tickets'
    return items


def section_uses_sports_catalog(section: PageSection, page: SitePage) -> bool:
    if page.page_type != SitePage.TYPE_CATEGORY_HUB:
        return False
    nav_slug = (page.extra or {}).get('catalog_nav_slug') or page.slug
    if nav_slug != SPORTS_HUB_SLUG:
        return False
    extra = section.extra or {}
    if extra.get('source') == 'cms':
        return False
    if extra.get('source') == 'catalog':
        return True
    return section.key in SPORTS_CATALOG_SECTION_KEYS


def _sports_events(limit: int, merged: dict[str, Any]):
    filt = category_filter_from_extra(merged)
    return list(_upcoming_events().filter(filt).order_by('match_date', 'match_name')[:limit])


def build_upcoming_sports_items(section_extra: dict[str, Any], merged: dict[str, Any]) -> list[dict[str, Any]]:
    limit = _section_limit(section_extra, 30)
    return [
        _event_to_section_item(event, '', (index + 1) * 10)
        for index, event in enumerate(_sports_events(limit, merged))
    ]


def build_featured_sports_items(section_extra: dict[str, Any], merged: dict[str, Any]) -> list[dict[str, Any]]:
    limit = _section_limit(section_extra, 8)
    return [
        _event_to_section_item(event, 'Featured', (index + 1) * 10)
        for index, event in enumerate(_sports_events(limit, merged))
    ]


def build_sports_teams_items(section_extra: dict[str, Any], merged: dict[str, Any]) -> list[dict[str, Any]]:
    from django.utils.text import slugify

    limit = _section_limit(section_extra, 32)
    filt = category_filter_from_extra(merged)
    buckets: dict[str, dict[str, Any]] = {}
    for event in _upcoming_events().filter(filt):
        for name, team_id, image in (
            (event.team_name_a, event.team_id_a, event.team_image_a),
            (event.team_name_b, event.team_id_b, event.team_image_b),
        ):
            if not name:
                continue
            key = team_id or slugify(name) or name
            row = buckets.get(key)
            if row is None:
                row = {'name': name, 'team_id': key, 'image': image or '', 'count': 0}
                buckets[key] = row
            row['count'] += 1
            if image and not row['image']:
                row['image'] = image
    ordered = sorted(buckets.values(), key=lambda row: (-row['count'], row['name'].lower()))[:limit]
    items: list[dict[str, Any]] = []
    for index, row in enumerate(ordered, start=1):
        slug = slugify(row['name'])[:70] or row['team_id']
        items.append(
            {
                'title': row['name'],
                'subtitle': f"{row['count']} events",
                'slug': slug,
                'href': f'/sports-tickets/{slug}-tickets',
                'image_url': row['image'],
                'sort_order': index * 10,
                'extra': {'source': 'catalog', 'entity_type': 'team', 'entity_id': row['team_id']},
            }
        )
    return items


def build_sports_category_hub_section_items(
    section_key: str,
    page: SitePage,
    section: PageSection,
    *,
    apply_hidden: bool = True,
    admin_preview: bool = False,
) -> list[dict[str, Any]] | None:
    from cms.catalog.curation import apply_catalog_hidden

    if not section_uses_sports_catalog(section, page):
        return None
    merged = resolve_category_hub_catalog_extra(page, section)
    section_extra = dict(section.extra or {})
    if admin_preview:
        preview_extra = {**section_extra, 'catalog_limit': min(_section_limit(section_extra, 30), 4)}
        builders = {
            'upcoming-fixtures': lambda: build_upcoming_sports_items(preview_extra, merged),
            'featured-fixtures': lambda: build_featured_sports_items(preview_extra, merged),
            'popular-competitions': lambda: build_shared_popular_competitions_catalog(preview_extra),
            'teams': lambda: build_sports_teams_items(preview_extra, merged),
            'stats': lambda: build_sports_stats_items(preview_extra, merged),
            'major-leagues': lambda: build_sports_major_leagues_items(preview_extra, merged),
        }
    else:
        builders = {
        'upcoming-fixtures': lambda: build_upcoming_sports_items(section_extra, merged),
        'featured-fixtures': lambda: build_featured_sports_items(section_extra, merged),
        'popular-competitions': lambda: build_shared_popular_competitions_catalog(section_extra),
        'teams': lambda: build_sports_teams_items(section_extra, merged),
        'stats': lambda: build_sports_stats_items(section_extra, merged),
        'major-leagues': lambda: build_sports_major_leagues_items(section_extra, merged),
        }
    builder = builders.get(section_key)
    if not builder:
        return None
    items = builder()
    return apply_catalog_hidden(items, section_extra) if apply_hidden else items
