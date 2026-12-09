"""Browse-all-tournaments directory (/football-tournaments) — API aliases and meta."""

from __future__ import annotations

from typing import Any

from cms.pages.kinds import DIRECTORY_FOOTBALL_TOURNAMENTS, ENTITY_TOURNAMENT

DIRECTORY_TOURNAMENTS_STOREFRONT_SLUG = 'football-tournaments'

TOURNAMENT_DIRECTORY_SLUG_ALIASES: dict[str, str] = {
    'tournaments': DIRECTORY_FOOTBALL_TOURNAMENTS,
}

TOURNAMENT_DIRECTORY_PER_PAGE = 10
TOURNAMENT_DIRECTORY_MAX_PER_PAGE = 100
TOURNAMENT_DIRECTORY_LOAD_MORE_LABEL = 'See more'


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


def tournament_storefront_href(tournament_name: str, tournament_id: str, page_slug: str | None = None) -> str:
    from api.models import Tournament
    from cms.pages.entity_storefront_href import (
        default_tournament_storefront_href,
        resolve_tournament_storefront_href,
    )

    row = Tournament.objects.filter(tournament_id=tournament_id).only(
        'tournament_id',
        'tournament_name',
        'storefront_href',
    ).first()
    if row is not None:
        return resolve_tournament_storefront_href(row, slug=page_slug)
    return default_tournament_storefront_href(tournament_name, tournament_id, page_slug=page_slug)


def enrich_tournament_directory_row(row: dict[str, Any], tournament) -> dict[str, Any]:
    from cms.catalog.tournament_cards import apply_tournament_card_catalog_fields
    from cms.pages.entity_catalog import _entity_row
    from cms.pages.tournament_slug import tournament_page_slug

    tid = tournament.tournament_id
    name = tournament.tournament_name or tid
    page_slug = tournament_page_slug(tournament)
    cms_slug = row.get('cms_page_slug') or page_slug
    entity = _entity_row(
        kind=ENTITY_TOURNAMENT,
        entity_id=tid,
        title=name,
        slug=page_slug,
        href=tournament_storefront_href(name, tid, page_slug),
        image_url=tournament.tournament_image or '',
        subtitle=tournament.parent_category_name or tournament.category_name or '',
        event_count=row.get('event_count') or 0,
        ticket_count=row.get('ticket_count') or 0,
        cms_page_slug=cms_slug,
    )
    entity['country_name'] = (tournament.parent_category_name or '').strip()
    entity['category_name'] = (tournament.category_name or '').strip()
    enriched = apply_tournament_card_catalog_fields(entity, tournament)
    extra = dict(enriched.get('extra') or {})
    extra.setdefault('country_name', enriched.get('country_name') or '')
    extra.setdefault('category_name', enriched.get('category_name') or '')
    enriched['extra'] = extra
    return enriched


def filter_tournament_entities(entities: list[dict[str, Any]], params: dict[str, str]) -> list[dict[str, Any]]:
    country = (params.get('country') or '').strip().lower()
    category = (params.get('category') or params.get('competition') or '').strip().lower()
    query = (params.get('q') or params.get('search') or '').strip().lower()

    def _match(row: dict[str, Any]) -> bool:
        if query:
            blob = ' '.join(
                [
                    str(row.get('title') or ''),
                    str(row.get('slug') or ''),
                    str(row.get('category_name') or ''),
                    str(row.get('country_name') or ''),
                ]
            ).lower()
            if query not in blob:
                return False
        if country:
            row_country = str(row.get('country_name') or row.get('subtitle') or '').lower()
            if country not in row_country and row_country != country:
                return False
        if category:
            row_cat = str(row.get('category_name') or row.get('title') or '').lower()
            if category not in row_cat:
                return False
        return True

    return [row for row in entities if _match(row)]


def tournament_directory_filter_meta(rows: list[dict[str, Any]]) -> dict[str, Any]:
    countries = sorted({str(row.get('country_name') or '').strip() for row in rows if row.get('country_name')})
    categories = sorted(
        {str(row.get('category_name') or '').strip() for row in rows if row.get('category_name')}
    )
    return {
        'total_tournaments': len(rows),
        'filters': {
            'countries': countries,
            'categories': categories,
            'sort_options': [{'value': 'name_asc', 'label': 'Sort A to Z'}],
        },
    }


def attach_tournaments_directory_meta(payload: dict[str, Any]) -> dict[str, Any]:
    from cms.pages.entity_catalog import build_tournaments_index

    rows = build_tournaments_index()
    meta = dict(payload.get('meta') or {})
    meta.update(tournament_directory_filter_meta(rows))
    payload['meta'] = meta
    payload['storefront_path'] = f'/{DIRECTORY_TOURNAMENTS_STOREFRONT_SLUG}'
    payload['entities'] = []
    return payload


def _pagination_slice(
    request,
    total: int,
) -> tuple[int, int, int, int]:
    """Return page, per_page, start, end indices."""
    page = _clamp_positive_int(request.query_params.get('page'), 1)
    per_page = _clamp_positive_int(
        request.query_params.get('per_page') or request.query_params.get('limit'),
        TOURNAMENT_DIRECTORY_PER_PAGE,
        maximum=TOURNAMENT_DIRECTORY_MAX_PER_PAGE,
    )
    start = (page - 1) * per_page
    end = min(start + per_page, total)
    return page, per_page, start, end


def apply_tournaments_directory_api(payload: dict[str, Any], request) -> dict[str, Any]:
    from cms.pages.directory_lazy import apply_directory_lazy_api

    return apply_directory_lazy_api(payload, request)
