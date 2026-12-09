"""Lazy-load directory entity grids (paginated catalog + load_more metadata)."""

from __future__ import annotations

import copy
from types import SimpleNamespace
from typing import Any

from cms.pages.kinds import (
    DIRECTORY_ARTISTS,
    DIRECTORY_CITIES,
    DIRECTORY_COUNTRIES,
    DIRECTORY_FOOTBALL_TEAMS,
    DIRECTORY_FOOTBALL_TOURNAMENTS,
    DIRECTORY_VENUES,
)

DIRECTORY_LAZY_SLUGS = frozenset(
    {
        DIRECTORY_FOOTBALL_TEAMS,
        DIRECTORY_FOOTBALL_TOURNAMENTS,
        DIRECTORY_ARTISTS,
        DIRECTORY_VENUES,
        DIRECTORY_CITIES,
        DIRECTORY_COUNTRIES,
    }
)

DIRECTORY_PER_PAGE = 20
DIRECTORY_MAX_PER_PAGE = 100
LOAD_MORE_LABEL = 'See more'

PLACE_DIRECTORY_SLUGS = frozenset({DIRECTORY_VENUES, DIRECTORY_CITIES, DIRECTORY_COUNTRIES})
PLACE_SORT_OPTIONS = (
    {'value': 'name', 'label': 'A to Z'},
    {'value': 'name_desc', 'label': 'Z to A'},
)
PLACE_SEARCH_CONFIG = {
    DIRECTORY_VENUES: ('/api/cms/venues/', 'Search by venue, city or country…'),
    DIRECTORY_CITIES: ('/api/cms/cities/', 'Search by city name...'),
    DIRECTORY_COUNTRIES: ('/api/cms/countries/', 'Search by Country...'),
}
NAME_DESC_SORTS = frozenset({'name_desc', 'z-a', 'desc'})


def _clamp_positive_int(value, default: int, *, minimum: int = 1, maximum: int | None = None) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    if parsed < minimum:
        return default
    if maximum is not None:
        return min(parsed, maximum)
    return parsed


def pagination_slice(request, total: int) -> tuple[int, int, int, int]:
    from rest_framework.exceptions import ValidationError, NotFound
    try:
        page = int(request.query_params.get('page', 1))
        per_page = int(request.query_params.get('per_page') or request.query_params.get('limit') or DIRECTORY_PER_PAGE)
        if page < 1 or not 1 <= per_page <= DIRECTORY_MAX_PER_PAGE:
            raise ValueError
    except (TypeError, ValueError):
        raise ValidationError('Use a positive page and a page size between 1 and 100.')
    if page > 1 and (page - 1) * per_page >= total:
        raise NotFound('This results page does not exist.')
    start = (page - 1) * per_page
    end = min(start + per_page, total)
    return page, per_page, start, end


def _title_sort_key(row: dict[str, Any]) -> str:
    return (row.get('title') or '').casefold()


def _place_title_sort_key(row: dict[str, Any]) -> tuple[str, str]:
    return (_title_sort_key(row).strip(), str(row.get('id') or ''))


def _is_name_desc(sort: str) -> bool:
    return (sort or '').lower() in NAME_DESC_SORTS


def _letter_of(title: str) -> str:
    ch = (title or '').strip()[:1].upper()
    return ch if ch.isalpha() else '#'


def letter_groups(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for row in rows:
        letter = _letter_of(str(row.get('title') or ''))
        if current is None or current['letter'] != letter:
            current = {'letter': letter, 'items': []}
            groups.append(current)
        current['items'].append(row)
    return groups


def _filter_catalog(slug: str, catalog: list[dict[str, Any]], request) -> list[dict[str, Any]]:
    from cms.pages.directory_filter import directory_filter_params, directory_list_query, entity_matches_query
    from cms.pages.teams_directory import filter_team_entities
    from cms.pages.tournament_directory import filter_tournament_entities

    params = directory_filter_params(request)
    query = directory_list_query(request)
    rows = catalog
    sort = (params.get('sort') or '').lower()
    if slug == DIRECTORY_FOOTBALL_TOURNAMENTS:
        params['q'] = query
        rows = filter_tournament_entities(rows, params)
        if sort in ('name', 'name_asc', 'a-z'):
            rows = sorted(rows, key=_title_sort_key)
    elif slug == DIRECTORY_FOOTBALL_TEAMS:
        if any(params.get(k) for k in ('country', 'tournament', 'team_type')):
            rows = filter_team_entities(rows, params)
        if sort in ('name', 'name_asc', 'a-z'):
            rows = sorted(rows, key=_title_sort_key)
    elif slug in PLACE_DIRECTORY_SLUGS:
        if slug == DIRECTORY_CITIES and sort in ('event_count', 'events', 'popular'):
            rows = sorted(
                rows,
                key=lambda row: (-int(row.get('event_count') or 0), _title_sort_key(row)),
            )
        else:
            rows = sorted(rows, key=_place_title_sort_key, reverse=_is_name_desc(sort))
    if query:
        rows = [row for row in rows if entity_matches_query(row, query)]
    return rows


def _filter_meta(slug: str, catalog: list[dict[str, Any]]) -> dict[str, Any]:
    from cms.pages.teams_directory import attach_teams_directory_meta
    from cms.pages.tournament_directory import tournament_directory_filter_meta

    if slug == DIRECTORY_FOOTBALL_TOURNAMENTS:
        return tournament_directory_filter_meta(catalog)
    if slug == DIRECTORY_FOOTBALL_TEAMS:
        payload: dict[str, Any] = {'entities': catalog, 'meta': {}}
        attach_teams_directory_meta(payload)
        return payload.get('meta') or {}
    if slug in PLACE_DIRECTORY_SLUGS:
        endpoint, placeholder = PLACE_SEARCH_CONFIG[slug]
        return {
            'total': len(catalog),
            'default_sort': 'name',
            'filters': {'sort': [dict(option) for option in PLACE_SORT_OPTIONS]},
            'search_config': {
                'query_param': 'q',
                'aliases': ['search'],
                'endpoint': endpoint,
                'placeholder': placeholder,
            },
        }
    return {'total': len(catalog)}


def _section_dict(
    key: str,
    sort_order: int,
    *,
    heading: str = '',
    subheading: str = '',
    body: str = '',
    extra: dict[str, Any] | None = None,
    items: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        'key': key,
        'sort_order': sort_order,
        'heading': heading,
        'subheading': subheading,
        'body': body,
        'cta_label': '',
        'cta_href': '',
        'is_visible': True,
        'extra': dict(extra or {}),
        'items': list(items or []),
    }


def _ensure_cities_directory_sections(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from cms.content.cities_content_sections import CITIES_CONTENT_SECTIONS
    from cms.content.cities_related_pages import (
        CITY_RELATED_PAGES_HEADING,
        CITY_RELATED_PAGES_ITEMS,
        CITY_RELATED_PAGES_SORT_ORDER,
        CITY_RELATED_PAGES_SUBHEADING,
    )
    from cms.content.place_directories import CITIES_INTRO_BODY, CITY_DIRECTORY_IMAGE

    out = [section for section in sections if str(section.get('key') or '') != 'how-to-browse']
    keys = {str(section.get('key') or '') for section in out}
    if 'content-intro' not in keys:
        out.append(
            _section_dict(
                'content-intro',
                40,
                heading='City directory',
                subheading='City breaks',
                body=CITIES_INTRO_BODY,
                extra={
                    'source': 'cms',
                    'layout': 'split_image',
                    'image_url': CITY_DIRECTORY_IMAGE,
                    'image_alt': 'City breaks',
                    'badge': 'City breaks',
                },
            )
        )
    for spec in CITIES_CONTENT_SECTIONS:
        key = str(spec.get('key') or '')
        if key and key not in keys:
            out.append(
                _section_dict(
                    key,
                    int(spec['sort_order']),
                    heading=str(spec.get('heading') or ''),
                    subheading=str(spec.get('subheading') or ''),
                    body=str(spec.get('body') or ''),
                    extra=dict(spec.get('extra') or {'source': 'cms'}),
                )
            )
            keys.add(key)
    if 'related-pages' not in keys:
        out.append(
            _section_dict(
                'related-pages',
                CITY_RELATED_PAGES_SORT_ORDER,
                heading=CITY_RELATED_PAGES_HEADING,
                subheading=CITY_RELATED_PAGES_SUBHEADING,
                extra={'source': 'cms', 'layout': 'related_pages'},
                items=[
                    {
                        'title': title,
                        'body': body,
                        'href': href,
                        'sort_order': index * 10,
                        'is_visible': True,
                        'extra': {'cta_label': 'Explore', 'cta_href': href},
                    }
                    for index, (title, body, href) in enumerate(CITY_RELATED_PAGES_ITEMS, start=1)
                ],
            )
        )
    return sorted(out, key=lambda section: (int(section.get('sort_order') or 0), str(section.get('key') or '')))


def apply_directory_lazy_api(payload: dict[str, Any], request) -> dict[str, Any]:
    """Hydrate entity-grid + entities from cached catalog indexes (paginated)."""
    from cms.pages.directory import directory_entities, entity_rows_to_grid_items
    from cms.pages.directory_filter import directory_filter_params, directory_list_query

    slug = str(payload.get('slug') or '')
    if slug not in DIRECTORY_LAZY_SLUGS:
        return payload

    catalog = directory_entities(SimpleNamespace(slug=slug, extra=payload.get('extra') or {}))
    filtered = _filter_catalog(slug, catalog, request)
    total = len(filtered)
    page, per_page, start, end = pagination_slice(request, total)
    page_rows = filtered[start:end]
    total_pages = (total + per_page - 1) // per_page if per_page else 0
    has_next = page < total_pages

    out = copy.copy(payload)
    sections = [copy.copy(section) for section in (payload.get('sections') or [])]
    if slug == DIRECTORY_CITIES:
        sections = _ensure_cities_directory_sections(sections)
    out['entities'] = page_rows
    if slug == DIRECTORY_FOOTBALL_TOURNAMENTS:
        out['storefront_path'] = '/football-tournaments'
    elif slug == DIRECTORY_FOOTBALL_TEAMS:
        out['storefront_path'] = '/teams'

    meta = dict(out.get('meta') or {})
    meta.update(_filter_meta(slug, catalog))
    if slug == DIRECTORY_FOOTBALL_TOURNAMENTS:
        meta['total_tournaments'] = total
    elif slug == DIRECTORY_FOOTBALL_TEAMS:
        meta['total_teams'] = total
    else:
        meta['total'] = total
    if slug in PLACE_DIRECTORY_SLUGS:
        descending = _is_name_desc(request.query_params.get('sort') or '')
        meta['sort'] = 'name_desc' if descending else 'name'
        meta['sort_label'] = 'Z to A' if descending else 'A to Z'
        if slug == DIRECTORY_CITIES:
            groups = letter_groups(filtered)
            meta['letter_groups'] = [
                {'letter': group['letter'], 'count': len(group['items'])} for group in groups
            ]
            meta['entities_by_letter'] = {group['letter']: group['items'] for group in groups}
    params = directory_filter_params(request)
    query = directory_list_query(request)
    if query:
        params['q'] = query
    if any(params.values()):
        meta['active_filters'] = {k: v for k, v in params.items() if v}
    if query:
        meta['search'] = {'query': query, 'total': total}
        if total == 1 and page_rows:
            row = page_rows[0]
            meta['search']['match'] = {
                'id': row.get('id'),
                'slug': row.get('slug') or row.get('cms_page_slug'),
                'cms_page_slug': row.get('cms_page_slug'),
                'api_href': row.get('api_href'),
                'title': row.get('title'),
            }
    meta['pagination'] = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': total_pages,
        'has_next': has_next,
        'has_previous': page > 1,
    }
    out['meta'] = meta

    load_more = {
        'label': LOAD_MORE_LABEL,
        'per_page': per_page,
        'page': page,
        'next_page': page + 1 if has_next else None,
        'has_more': has_next,
        'total': total,
        'query_param': 'page',
    }
    grid_items = entity_rows_to_grid_items(page_rows)
    for index, section in enumerate(sections):
        if section.get('key') != 'entity-grid':
            continue
        extra = dict(section.get('extra') or {})
        extra['per_page'] = per_page
        extra['load_more'] = load_more
        if slug in PLACE_DIRECTORY_SLUGS:
            search_config = meta.get('search_config') or {}
            extra.update(
                default_sort='name',
                sort=meta.get('sort') or 'name',
                sort_label=meta.get('sort_label') or 'A to Z',
                sort_options=meta.get('filters', {}).get('sort') or [dict(option) for option in PLACE_SORT_OPTIONS],
                sort_query_param='sort',
                search_placeholder=extra.get('search_placeholder') or search_config.get('placeholder') or '',
                search_endpoint=search_config.get('endpoint') or PLACE_SEARCH_CONFIG[slug][0],
                search_query_param='q',
                group_by='letter',
            )
            extra['letter_groups'] = [
                {
                    'letter': group['letter'],
                    'items': entity_rows_to_grid_items(group['items']),
                }
                for group in letter_groups(page_rows)
            ]
        sections[index] = {**section, 'items': grid_items, 'extra': extra}
        break
    out['sections'] = sections
    return out
