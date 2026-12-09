"""Persist admin drag-order for homepage popular competitions cards."""

from __future__ import annotations

from typing import Any

from cms.catalog.curation import catalog_entity_key, item_entity_ref

ORDER_EXTRA_KEY = 'popular_competitions_card_order'


def popular_competitions_position_key(item: dict[str, Any]) -> str:
    extra = item.get('extra') or {}
    ref = item_entity_ref(item)
    if ref:
        entity_type, entity_id = ref
    else:
        entity_type = str(extra.get('entity_type') or 'competition')
        entity_id = str(extra.get('entity_id') or item.get('id') or '')
    tab = str(extra.get('tab') or '')
    return f'{tab}|{entity_type}|{entity_id}'


def apply_popular_competitions_card_order(
    items: list[dict[str, Any]],
    section_extra: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    extra = section_extra or {}
    order = extra.get(ORDER_EXTRA_KEY)
    if not isinstance(order, list) or not order:
        return items
    rank = {str(key): index for index, key in enumerate(order)}
    return sorted(
        items,
        key=lambda row: (
            rank.get(popular_competitions_position_key(row), 10_000),
            int(row.get('sort_order') or 0),
            str(row.get('id') or ''),
        ),
    )


def cms_override_id_for_card(section, item: dict[str, Any]) -> int | None:
    from cms.catalog.admin import _cms_override_index

    ref = item_entity_ref(item)
    if not ref:
        return None
    key = catalog_entity_key(ref[0], ref[1])
    row = _cms_override_index(section).get(key)
    return row.pk if row else None
