from __future__ import annotations

from cms.pages.catalogs.places import build_cities_index, build_countries_index, build_venues_index
from cms.pages.entity_catalog import build_artists_index, build_teams_index, build_tournaments_index
from cms.pages.kinds import (
    DIRECTORY_ARTISTS,
    DIRECTORY_CITIES,
    DIRECTORY_COUNTRIES,
    DIRECTORY_ENTITY_KIND,
    DIRECTORY_FOOTBALL_TEAMS,
    DIRECTORY_FOOTBALL_TOURNAMENTS,
    DIRECTORY_VENUES,
    ENTITY_ARTIST,
    ENTITY_CITY,
    ENTITY_COUNTRY,
    ENTITY_TEAM,
    ENTITY_TOURNAMENT,
    ENTITY_VENUE,
)
from cms.models import SitePage
from cms.public_cache import defer_directory_grid, directory_entities_context


def directory_entities(page: SitePage) -> list[dict]:
    ctx = directory_entities_context().get()
    if ctx is not None and page.slug in ctx:
        return ctx[page.slug]
    extra = page.extra or {}
    kind = extra.get('entity_kind') or DIRECTORY_ENTITY_KIND.get(page.slug, '')
    if kind == ENTITY_TEAM or page.slug == DIRECTORY_FOOTBALL_TEAMS:
        rows = build_teams_index()
    elif kind == ENTITY_TOURNAMENT or page.slug == DIRECTORY_FOOTBALL_TOURNAMENTS:
        rows = build_tournaments_index()
    elif kind == ENTITY_ARTIST or page.slug == DIRECTORY_ARTISTS:
        rows = build_artists_index()
    elif kind == ENTITY_VENUE or page.slug == DIRECTORY_VENUES:
        rows = build_venues_index()
    elif kind == ENTITY_CITY or page.slug == DIRECTORY_CITIES:
        rows = build_cities_index()
    elif kind == ENTITY_COUNTRY or page.slug == DIRECTORY_COUNTRIES:
        rows = build_countries_index()
    else:
        rows = []
    if ctx is not None:
        ctx[page.slug] = rows
    return rows


def entity_row_to_grid_item(row: dict, index: int) -> dict:
    return {
        'id': row['id'],
        'title': row['title'],
        'subtitle': row.get('subtitle') or '',
        'body': row.get('body') or f"{row.get('event_count', 0)} event{'' if row.get('event_count', 0) == 1 else 's'}",
        'slug': row['slug'],
        'href': row['href'],
        'api_href': row.get('api_href') or '',
        'image_url': row.get('image_url') or '',
        'badge': row.get('badge') or '',
        'is_visible': True,
        'sort_order': (index + 1) * 10,
        'bg_image': row.get('bg_image') or '',
        'extra': {
            'source': 'catalog',
            'entity_type': row['kind'],
            'entity_kind': row['kind'],
            'entity_id': row['id'],
            'catalog_entity_id': row['id'],
            'cms_page_slug': row.get('cms_page_slug'),
            'event_count': row.get('event_count', 0),
            'ticket_count': row.get('ticket_count', 0),
            'api_href': row.get('api_href') or '',
            'city_name': row.get('city_name') or '',
            'country_name': row.get('country_name') or '',
            'tournament_name': row.get('tournament_name') or '',
            'category_name': row.get('category_name') or '',
            'team_type': row.get('team_type') or '',
            'venue_name': row.get('venue_name') or row.get('subtitle') or '',
            'bg_image': row.get('bg_image') or '',
        },
    }


def entity_rows_to_grid_items(entities: list[dict]) -> list[dict]:
    return [entity_row_to_grid_item(row, index) for index, row in enumerate(entities)]


def build_directory_section_items(section_key: str, page: SitePage) -> list[dict] | None:
    if section_key != 'entity-grid':
        return None
    if defer_directory_grid().get():
        return []
    entities = directory_entities(page)
    return entity_rows_to_grid_items(entities)
