from __future__ import annotations
from cms.event_lifecycle import upcoming_events as lifecycle_upcoming_events

from typing import Any

from django.core.cache import cache
from django.db.models import Q
from django.utils import timezone

from api.models import Event, Tournament
from cms.models import NavItem
from cms.catalog.navigation import MAX_TOURNAMENTS, category_filter_from_extra, effective_nav_extra

SORT_POPULARITY = 'popularity'
SORT_NAME = 'name'
SORT_MANUAL = 'manual'

SORT_CHOICES = (
    (SORT_POPULARITY, 'Popularity (most matches first)'),
    (SORT_NAME, 'Name (A–Z)'),
    (SORT_MANUAL, 'Manual (drag to reorder)'),
)


def tournament_sort_mode(extra: dict[str, Any]) -> str:
    mode = (extra.get('catalog_tournament_sort') or SORT_POPULARITY).strip()
    if mode not in {SORT_POPULARITY, SORT_NAME, SORT_MANUAL}:
        return SORT_POPULARITY
    return mode


def tournament_hidden_ids(extra: dict[str, Any]) -> set[str]:
    return {str(value) for value in (extra.get('catalog_tournament_hidden') or []) if value}


def tournament_manual_order(extra: dict[str, Any]) -> list[str]:
    return [str(value) for value in (extra.get('catalog_tournament_order') or []) if value]


def _upcoming_events():
    now = timezone.now()
    return lifecycle_upcoming_events(now=now)


def discover_tournaments(category_filter: Q) -> list[Tournament]:
    if not category_filter:
        return []
    events_qs = _upcoming_events().filter(category_filter).exclude(tournament_id__isnull=True)
    tournament_ids = list(events_qs.values_list('tournament_id', flat=True).distinct())
    if not tournament_ids:
        return []
    return list(Tournament.objects.filter(tournament_id__in=tournament_ids))


def _popularity_key(tournament: Tournament) -> tuple:
    return (-(tournament.total_match or 0), (tournament.tournament_name or tournament.tournament_id).lower())


def _name_key(tournament: Tournament) -> str:
    return (tournament.tournament_name or tournament.tournament_id).lower()


def _sync_manual_order(order: list[str], tournaments: list[Tournament]) -> list[str]:
    ids = {t.tournament_id for t in tournaments}
    cleaned = [tid for tid in order if tid in ids]
    for tournament in sorted(tournaments, key=_popularity_key):
        if tournament.tournament_id not in cleaned:
            cleaned.append(tournament.tournament_id)
    return cleaned


def sort_tournaments(
    tournaments: list[Tournament],
    extra: dict[str, Any],
    *,
    limit: int | None = MAX_TOURNAMENTS,
) -> list[Tournament]:
    hidden = tournament_hidden_ids(extra)
    visible = [row for row in tournaments if row.tournament_id not in hidden]
    mode = tournament_sort_mode(extra)

    if mode == SORT_NAME:
        ordered = sorted(visible, key=_name_key)
    elif mode == SORT_POPULARITY:
        ordered = sorted(visible, key=_popularity_key)
    else:
        rank = {tid: index for index, tid in enumerate(_sync_manual_order(tournament_manual_order(extra), tournaments))}
        ordered = sorted(
            visible,
            key=lambda row: (
                rank.get(row.tournament_id, 10_000),
                _popularity_key(row),
            ),
        )

    if limit is None:
        return ordered
    return ordered[:limit]


def apply_sort_mode(extra: dict[str, Any], mode: str, tournaments: list[Tournament]) -> dict[str, Any]:
    payload = dict(extra or {})
    if mode not in {SORT_POPULARITY, SORT_NAME, SORT_MANUAL}:
        return payload
    payload['catalog_tournament_sort'] = mode
    if mode == SORT_MANUAL and not tournament_manual_order(payload):
        payload['catalog_tournament_order'] = [
            row.tournament_id
            for row in sort_tournaments(
                tournaments,
                {**payload, 'catalog_tournament_sort': SORT_POPULARITY},
                limit=None,
            )
        ]
    if mode != SORT_MANUAL:
        payload.pop('catalog_tournament_order', None)
    return payload


def reorder_tournaments(
    extra: dict[str, Any],
    tournament_ids: list[str],
    tournaments: list[Tournament],
) -> dict[str, Any]:
    """Persist drag-and-drop order for all catalog tournaments in this mega menu."""
    payload = dict(extra or {})
    payload['catalog_tournament_sort'] = SORT_MANUAL
    ids = {row.tournament_id for row in tournaments}
    seen: set[str] = set()
    order: list[str] = []
    for tid in tournament_ids:
        tid = str(tid).strip()
        if tid in ids and tid not in seen:
            order.append(tid)
            seen.add(tid)
    for row in sorted(tournaments, key=_popularity_key):
        if row.tournament_id not in seen:
            order.append(row.tournament_id)
    payload['catalog_tournament_order'] = order
    return payload


def ensure_tournament_visible(
    extra: dict[str, Any],
    tournament_id: str,
    tournaments: list[Tournament],
    *,
    prepend: bool = True,
) -> dict[str, Any]:
    """Unhide a tournament and pin it in manual order (used when adding from catalog search)."""
    tournament_id = str(tournament_id).strip()
    payload = dict(extra or {})
    hidden = tournament_hidden_ids(payload)
    hidden.discard(tournament_id)
    payload['catalog_tournament_hidden'] = sorted(hidden)
    payload['catalog_tournament_sort'] = SORT_MANUAL
    order = _sync_manual_order(tournament_manual_order(payload), tournaments)
    if tournament_id in {row.tournament_id for row in tournaments}:
        if tournament_id in order:
            order.remove(tournament_id)
        if prepend:
            order.insert(0, tournament_id)
        else:
            order.append(tournament_id)
    payload['catalog_tournament_order'] = order
    return payload


def move_tournament(extra: dict[str, Any], tournament_id: str, direction: str, tournaments: list[Tournament]) -> dict[str, Any]:
    if direction not in {'up', 'down'}:
        return dict(extra or {})
    payload = dict(extra or {})
    payload['catalog_tournament_sort'] = SORT_MANUAL
    order = _sync_manual_order(tournament_manual_order(payload), tournaments)
    if tournament_id not in order:
        order.append(tournament_id)
    index = order.index(tournament_id)
    target = index - 1 if direction == 'up' else index + 1
    if target < 0 or target >= len(order):
        return payload
    order[index], order[target] = order[target], order[index]
    payload['catalog_tournament_order'] = order
    return payload


def toggle_tournament_hidden(extra: dict[str, Any], tournament_id: str) -> dict[str, Any]:
    payload = dict(extra or {})
    hidden = tournament_hidden_ids(payload)
    if tournament_id in hidden:
        hidden.remove(tournament_id)
    else:
        hidden.add(tournament_id)
    payload['catalog_tournament_hidden'] = sorted(hidden)
    return payload


def reset_tournament_order(extra: dict[str, Any]) -> dict[str, Any]:
    payload = dict(extra or {})
    payload.pop('catalog_tournament_order', None)
    payload['catalog_tournament_sort'] = SORT_POPULARITY
    return payload


def admin_tournament_rows(nav_item: NavItem) -> list[dict[str, Any]]:
    extra = effective_nav_extra(nav_item)
    tournaments = discover_tournaments(category_filter_from_extra(extra))
    ordered_visible = sort_tournaments(tournaments, extra, limit=None)
    hidden = tournament_hidden_ids(extra)
    api_ids = {row.tournament_id for row in sort_tournaments(tournaments, extra, limit=MAX_TOURNAMENTS)}
    rows: list[dict[str, Any]] = []
    for index, tournament in enumerate(ordered_visible):
        rows.append(
            {
                'tournament_id': tournament.tournament_id,
                'name': tournament.tournament_name or tournament.tournament_id,
                'total_match': tournament.total_match or 0,
                'is_hidden': tournament.tournament_id in hidden,
                'in_api_tree': tournament.tournament_id in api_ids,
                'position': index + 1,
            }
        )
    for tournament in tournaments:
        if tournament.tournament_id not in {row['tournament_id'] for row in rows}:
            rows.append(
                {
                    'tournament_id': tournament.tournament_id,
                    'name': tournament.tournament_name or tournament.tournament_id,
                    'total_match': tournament.total_match or 0,
                    'is_hidden': True,
                    'in_api_tree': False,
                    'position': None,
                }
            )
    rows.sort(
        key=lambda row: (
            0 if row['position'] is not None else 1,
            row['position'] or 10_000,
            row['name'].lower(),
        )
    )
    return rows


def catalog_order_panel(nav_item: NavItem) -> dict[str, Any]:
    cache_key = f'cms:catalog_order_panel:v1:{nav_item.pk}'
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    extra = effective_nav_extra(nav_item)
    payload = {
        'nav_item_id': nav_item.pk,
        'label': nav_item.label,
        'sort_mode': tournament_sort_mode(extra),
        'sort_choices': SORT_CHOICES,
        'rows': admin_tournament_rows(nav_item),
        'api_limit': MAX_TOURNAMENTS,
    }
    cache.set(cache_key, payload, 120)
    return payload


def invalidate_catalog_order_panel_cache(nav_item_id: int) -> None:
    cache.delete(f'cms:catalog_order_panel:v1:{nav_item_id}')
