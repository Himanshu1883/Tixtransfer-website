"""Admin helpers for homepage popular competitions (per-tab add / remove)."""

from __future__ import annotations

from cms.catalog.admin import (
    section_item_is_catalog_override,
    upsert_catalog_override_section_item,
)
from cms.catalog.curation import (
    catalog_entity_key,
    catalog_hidden_slot_keys,
    catalog_slot_key,
    toggle_catalog_hidden_slot,
)
from cms.catalog.popular_competitions_order import ORDER_EXTRA_KEY
from cms.models import PageSection, SitePage


def parse_position_key(position_key: str) -> tuple[str, str, str]:
    """Returns tab, entity_type, entity_id."""
    parts = (position_key or '').split('|', 2)
    if len(parts) != 3:
        raise ValueError('invalid position key')
    return parts[0], parts[1], parts[2]


def remove_popular_competition_card(section: PageSection, position_key: str) -> None:
    tab, entity_type, entity_id = parse_position_key(position_key)
    target = catalog_entity_key(entity_type, entity_id)
    pinned_deleted = False
    for row in list(section.items.all()):
        if not section_item_is_catalog_override(row):
            continue
        extra = row.extra or {}
        if catalog_entity_key(
            str(extra.get('entity_type') or ''),
            str(extra.get('entity_id') or extra.get('catalog_entity_id') or ''),
        ) != target:
            continue
        row_tab = str(extra.get('tab') or '').strip()
        if row_tab and row_tab != tab:
            continue
        row.delete()
        pinned_deleted = True
    extra = dict(section.extra or {})
    if not pinned_deleted:
        extra = toggle_catalog_hidden_slot(extra, entity_type, entity_id, tab)
    order = [key for key in (extra.get(ORDER_EXTRA_KEY) or []) if str(key) != position_key]
    extra[ORDER_EXTRA_KEY] = order
    section.extra = extra
    section.save(update_fields=['extra', 'updated_at'])


def add_popular_competition_tournaments(
    section: PageSection,
    page: SitePage,
    tabs: str | list[str],
    entities: list[tuple[str, str]],
) -> tuple[int, int]:
    """Pin tournaments onto one or more tabs. Returns (created, skipped)."""
    chosen = [tabs] if isinstance(tabs, str) else list(tabs or [])
    chosen = [str(label).strip() for label in chosen if str(label).strip()]
    if not chosen:
        return 0, 0
    created = 0
    skipped = 0
    extra = dict(section.extra or {})
    hidden_slots = set(catalog_hidden_slot_keys(extra))
    order = list(extra.get(ORDER_EXTRA_KEY) or [])

    for entity_type, entity_id in entities:
        if entity_type != 'tournament':
            continue
        item, status = upsert_catalog_override_section_item(
            section,
            page,
            entity_type,
            entity_id,
            tabs=chosen,
        )
        if item is None:
            continue
        if status == 'created':
            created += 1
        else:
            skipped += 1
        for tab in chosen:
            position_key = f'{tab}|{entity_type}|{entity_id}'
            hidden_slots.discard(catalog_slot_key(entity_type, entity_id, tab))
            if position_key not in order:
                order.append(position_key)

    extra['catalog_hidden_slots'] = sorted(hidden_slots)
    extra[ORDER_EXTRA_KEY] = order
    section.extra = extra
    section.save(update_fields=['extra', 'updated_at'])
    return created, skipped
