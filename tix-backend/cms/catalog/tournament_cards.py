"""Canonical CMS storefront tournament card fields (homepage / hub shape)."""

from __future__ import annotations

from typing import Any, Iterable

from api.models import Tournament
from cms.catalog.curation import item_entity_ref
from cms.pages.catalogs.homepage import _catalog_item_extra

_COMPETITION_IMG = '/images/competitions/{filename}'

# Storefront slugs for priority leagues (files served at /images/competitions/).
_PRIORITY_TOURNAMENT_BG_FILES: dict[str, str] = {
    'premier-league-tickets': 'premier-league.jpg',
    'champions-league-tickets': 'champions-league.jpg',
    'serie-a-tickets': 'serie-a.jpg',
    'la-liga-tickets': 'la-liga.jpg',
    'europa-league-tickets': 'europa-league.jpg',
    'conference-league-tickets': 'conference-league.jpg',
    'uefa-euro-tickets': 'uefa-euro.jpg',
    'uefa-nations-league-tickets': 'uefa-nations-league.jpg',
    'bundesliga-tickets': 'bundesliga.jpg',
    'efl-championship-tickets': 'efl-championship.jpg',
}

# Catalog ``tournament_name`` variants → curated competition card title keys.
_TOURNAMENT_NAME_BG_ALIASES: dict[str, str] = {
    'uefa champions league': 'champions league',
    'champions league': 'champions league',
    'ucl': 'champions league',
    'uefa europa league': 'europa league',
    'europa league': 'europa league',
    'uefa conference league': 'conference league',
    'conference league': 'conference league',
    'uefa nations league': 'nations league',
    'nations league': 'nations league',
    'uefa euro': 'uefa euro',
    'european championship': 'uefa euro',
    'euro 2028': 'uefa euro',
    'premier league': 'premier league',
    'serie a': 'serie a',
    'la liga': 'la liga',
    'laliga': 'la liga',
    'bundesliga': 'bundesliga',
}


def default_bg_image_for_tournament_slug(slug: str) -> str:
    filename = _PRIORITY_TOURNAMENT_BG_FILES.get((slug or '').strip().lower())
    if not filename:
        return ''
    from cms.image_urls import normalize_image_url
    return normalize_image_url(_COMPETITION_IMG.format(filename=filename))


def tournament_bg_image(tournament: Tournament) -> str:
    bg = (tournament.bg_image or '').strip()
    if bg:
        return bg
    from cms.pages.tournament_slug import tournament_page_slug

    page_slug = tournament_page_slug(tournament)
    bg = default_bg_image_for_tournament_slug(page_slug)
    if bg:
        return bg
    from cms.content.tournament_pack_registry import canonical_tournament_slug_for_name

    canonical = canonical_tournament_slug_for_name(tournament.tournament_name or '')
    if canonical:
        bg = default_bg_image_for_tournament_slug(canonical)
        if bg:
            return bg
    from cms.catalog.popular_competitions import competition_bg_image_for_name

    name = (tournament.tournament_name or '').strip()
    alias = _TOURNAMENT_NAME_BG_ALIASES.get(name.lower())
    if alias:
        bg = competition_bg_image_for_name(alias)
        if bg:
            return bg
    return competition_bg_image_for_name(name)


def apply_tournament_card_catalog_fields(item: dict[str, Any], tournament: Tournament, *, count: int | None = None) -> dict[str, Any]:
    from cms.catalog.event_counts import apply_card_event_count, batch_tournament_event_counts

    row = dict(item)
    extra = dict(row.get('extra') or {})
    extra['accent_color'] = tournament.accent_color
    bg = (row.get('bg_image') if extra.get('bg_image_source') == 'cms' else '') or tournament_bg_image(tournament)
    if bg:
        row['bg_image'] = bg
        extra['bg_image'] = bg
    row['extra'] = extra
    existing = int(extra.get('event_count') or row.get('event_count') or 0)
    if count is None:
        count = existing or batch_tournament_event_counts([tournament.tournament_id]).get(tournament.tournament_id, 0)
    if not count:
        from cms.catalog.event_counts import count_upcoming_events_for_tournament

        count = count_upcoming_events_for_tournament(
            tournament.tournament_id,
            tournament.tournament_name or '',
        )
    from cms.pages.entity_storefront_href import resolve_tournament_storefront_href

    row['href'] = resolve_tournament_storefront_href(tournament)
    return apply_card_event_count(row, count, unit='match')


def _collect_tournament_ids(items: Iterable[dict[str, Any]]) -> list[str]:
    ids: list[str] = []
    for item in items:
        ref = item_entity_ref(item)
        if ref and ref[0] == 'tournament':
            ids.append(ref[1])
    return ids


def _tournament_cards_fully_enriched(items: list[dict[str, Any]]) -> bool:
    for item in items:
        extra = item.get('extra') or {}
        if extra.get('entity_type') != 'tournament':
            continue
        if item.get('event_count') is None and extra.get('event_count') is None:
            return False
    return True


def enrich_tournament_card_list(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tournament_ids = _collect_tournament_ids(items)
    if not tournament_ids:
        return items
    if _tournament_cards_fully_enriched(items):
        return items
    tournaments_by_id = {
        row.tournament_id: row for row in Tournament.objects.filter(tournament_id__in=tournament_ids)
    }
    from cms.catalog.event_counts import batch_tournament_event_counts, enrich_cards_with_event_counts
    counts = batch_tournament_event_counts(tournament_ids)

    enriched: list[dict[str, Any]] = []
    for item in items:
        ref = item_entity_ref(item)
        if ref and ref[0] == 'tournament':
            tournament = tournaments_by_id.get(ref[1])
            if tournament is not None:
                existing = int((item.get('extra') or {}).get('event_count') or item.get('event_count') or 0)
                enriched.append(apply_tournament_card_catalog_fields(
                    item, tournament, count=existing or counts.get(tournament.pk, 0)))
                continue
        enriched.append(item)
    from cms.pages.entity_storefront_href import apply_canonical_hrefs_to_cards

    enriched = enrich_cards_with_event_counts(enriched, default_unit='match',
                                            tournaments_by_id=tournaments_by_id, tournament_counts=counts)
    return apply_canonical_hrefs_to_cards(enriched)


def enrich_section_tournament_cards(section_payload: dict[str, Any]) -> dict[str, Any]:
    payload = dict(section_payload)
    items = payload.get('items')
    if isinstance(items, list) and items:
        payload['items'] = enrich_tournament_card_list(items)
    extra = dict(payload.get('extra') or {})
    grouped = extra.get('items_by_tab')
    if isinstance(grouped, dict):
        extra['items_by_tab'] = {
            tab: enrich_tournament_card_list(list(rows or [])) for tab, rows in grouped.items()
        }
        payload['extra'] = extra
    children = payload.get('children')
    if isinstance(children, list) and children:
        payload['children'] = enrich_nav_tournament_tree(children)
    return payload


def enrich_nav_tournament_tree(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tournament_ids: list[str] = []

    def walk(tree: list[dict[str, Any]]) -> None:
        for node in tree:
            extra = node.get('extra') or {}
            if extra.get('entity_type') == 'tournament' and extra.get('entity_id'):
                tournament_ids.append(str(extra['entity_id']))
            children = node.get('children')
            if isinstance(children, list) and children:
                walk(children)

    walk(nodes)
    if not tournament_ids:
        return nodes
    tournaments_by_id = {
        row.tournament_id: row for row in Tournament.objects.filter(tournament_id__in=tournament_ids)
    }

    from cms.catalog.event_counts import batch_tournament_event_counts
    counts = batch_tournament_event_counts(tournament_ids)

    def patch(tree: list[dict[str, Any]]) -> list[dict[str, Any]]:
        patched: list[dict[str, Any]] = []
        for node in tree:
            row = dict(node)
            extra = row.get('extra') or {}
            if extra.get('entity_type') == 'tournament':
                tournament = tournaments_by_id.get(str(extra.get('entity_id') or ''))
                if tournament is not None:
                    row = apply_tournament_card_catalog_fields(row, tournament, count=counts.get(tournament.pk))
            children = row.get('children')
            if isinstance(children, list) and children:
                row['children'] = patch(children)
            patched.append(row)
        return patched

    return patch(nodes)


def tournament_section_item_extra(tournament: Tournament, *, tab: str = '', **fields: Any) -> dict[str, Any]:
    return _catalog_item_extra(
        'tournament',
        tournament.tournament_id,
        tab=tab,
        bg_image=tournament_bg_image(tournament),
        accent_color=tournament.accent_color,
        **fields,
    )
