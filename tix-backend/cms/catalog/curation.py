from __future__ import annotations

from typing import Any

from cms.models import PageSection, SectionItem


def catalog_hidden_keys(extra: dict[str, Any] | None) -> set[str]:
    payload = extra or {}
    keys: set[str] = set()
    for raw in payload.get('catalog_hidden') or []:
        text = str(raw).strip()
        if text:
            keys.add(text)
    return keys


def catalog_entity_key(entity_type: str, entity_id: str) -> str:
    return f'{entity_type}:{entity_id}'


def catalog_slot_key(entity_type: str, entity_id: str, tab: str) -> str:
    return f'{entity_type}:{entity_id}|{tab}'


def catalog_hidden_slot_keys(extra: dict[str, Any] | None) -> set[str]:
    payload = extra or {}
    keys: set[str] = set()
    for raw in payload.get('catalog_hidden_slots') or []:
        text = str(raw).strip()
        if text:
            keys.add(text)
    return keys


def toggle_catalog_hidden_slot(
    extra: dict[str, Any],
    entity_type: str,
    entity_id: str,
    tab: str,
) -> dict[str, Any]:
    payload = dict(extra or {})
    key = catalog_slot_key(entity_type, entity_id, tab)
    hidden = catalog_hidden_slot_keys(payload)
    if key in hidden:
        hidden.remove(key)
    else:
        hidden.add(key)
    payload['catalog_hidden_slots'] = sorted(hidden)
    return payload


def is_catalog_slot_hidden(item: dict[str, Any], extra: dict[str, Any] | None) -> bool:
    ref = item_entity_ref(item)
    if not ref:
        return False
    tab = str((item.get('extra') or {}).get('tab') or '')
    if not tab:
        return False
    return catalog_slot_key(ref[0], ref[1], tab) in catalog_hidden_slot_keys(extra)


def toggle_catalog_hidden(extra: dict[str, Any], entity_type: str, entity_id: str) -> dict[str, Any]:
    payload = dict(extra or {})
    key = catalog_entity_key(entity_type, entity_id)
    hidden = catalog_hidden_keys(payload)
    if key in hidden:
        hidden.remove(key)
    else:
        hidden.add(key)
    payload['catalog_hidden'] = sorted(hidden)
    return payload


def item_entity_ref(item: dict[str, Any]) -> tuple[str, str] | None:
    extra = item.get('extra') or {}
    entity_type = str(extra.get('entity_type') or extra.get('entity_kind') or '').strip()
    entity_id = str(
        extra.get('catalog_entity_id') or extra.get('entity_id') or item.get('id') or ''
    ).strip()
    if entity_type and entity_id:
        return entity_type, entity_id
    return None


def is_item_hidden(item: dict[str, Any], extra: dict[str, Any] | None) -> bool:
    ref = item_entity_ref(item)
    if ref is None:
        return False
    entity_type, entity_id = ref
    return catalog_entity_key(entity_type, entity_id) in catalog_hidden_keys(extra)


def catalog_deleted_keys(extra: dict[str, Any] | None) -> set[str]:
    payload = extra or {}
    return {str(raw).strip() for raw in (payload.get('catalog_deleted') or []) if str(raw).strip()}


def _strip_entity_from_hidden(extra: dict[str, Any], entity_type: str, entity_id: str) -> dict[str, Any]:
    """Remove hide flags for an entity (used when permanently deleting from a section)."""
    payload = dict(extra or {})
    key = catalog_entity_key(entity_type, entity_id)
    hidden = catalog_hidden_keys(payload)
    hidden.discard(key)
    payload['catalog_hidden'] = sorted(hidden)
    prefix = f'{key}|'
    slots = {slot for slot in catalog_hidden_slot_keys(payload) if not slot.startswith(prefix)}
    payload['catalog_hidden_slots'] = sorted(slots)
    return payload


def apply_catalog_hidden(items: list[dict[str, Any]], extra: dict[str, Any] | None) -> list[dict[str, Any]]:
    hidden = catalog_hidden_keys(extra)
    slot_hidden = catalog_hidden_slot_keys(extra)
    deleted = catalog_deleted_keys(extra)
    if not hidden and not slot_hidden and not deleted:
        return items
    filtered: list[dict[str, Any]] = []
    for item in items:
        ref = item_entity_ref(item)
        if ref:
            key = catalog_entity_key(ref[0], ref[1])
            if key in deleted:
                continue
            if key in hidden:
                continue
        if is_catalog_slot_hidden(item, extra):
            continue
        filtered.append(item)
    return filtered


def _section_item_to_payload(item: SectionItem) -> dict[str, Any]:
    from cms.pages.entity_storefront_href import normalize_storefront_href

    bg_image = (getattr(item, 'bg_image', None) or '').strip()
    extra = dict(item.extra or {})
    if bg_image:
        extra['bg_image'] = bg_image
        extra['background_image'] = bg_image
    return {
        'id': item.pk,
        'title': item.title,
        'subtitle': item.subtitle,
        'body': item.body,
        'slug': item.slug,
        'href': normalize_storefront_href(item.href),
        'image_url': item.image_url,
        'bg_image': bg_image,
        'badge': item.badge,
        'is_visible': item.is_visible,
        'sort_order': item.sort_order,
        'extra': extra,
    }


def _apply_cms_override_to_catalog_item(catalog_item: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Same catalog entity in another tab — apply CMS fields without duplicating the override row."""
    row = dict(catalog_item)
    for field in ('title', 'subtitle', 'body', 'href', 'image_url', 'bg_image', 'badge', 'slug'):
        value = override.get(field)
        if value not in (None, ''):
            row[field] = value
    row_extra = dict(row.get('extra') or {})
    override_extra = dict(override.get('extra') or {})
    for key, value in override_extra.items():
        if key in ('entity_type', 'entity_id', 'catalog_entity_id', 'override_entity_type'):
            continue
        if value not in (None, ''):
            row_extra[key] = value
    if not row_extra.get('event_count') and override_extra.get('event_count'):
        row_extra['event_count'] = override_extra['event_count']
    if not row.get('event_count') and override.get('event_count'):
        row['event_count'] = override['event_count']
    row['extra'] = row_extra
    return row


def _dedupe_items_by_tab_and_entity(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str]] = set()
    unique: list[dict[str, Any]] = []
    for item in items:
        extra = item.get('extra') or {}
        tab = str(extra.get('tab') or '')
        ref = item_entity_ref(item)
        entity_key = ref[1] if ref else str(item.get('id') or item.get('slug') or '')
        dedupe_key = (tab, entity_key)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        unique.append(item)
    return unique


def merge_catalog_with_cms_items(
    catalog_items: list[dict[str, Any]],
    section: PageSection,
    *,
    include_hidden: bool,
) -> list[dict[str, Any]]:
    """Apply CMS overrides, hidden flags, and optional manual cards."""
    extra = section.extra or {}
    cms_rows = list(section.items.all())
    cms_rows.sort(key=lambda row: (row.sort_order, row.pk))

    hidden = catalog_hidden_keys(extra)
    deleted = catalog_deleted_keys(extra)
    overrides: dict[str, dict[str, Any]] = {}
    manual: list[dict[str, Any]] = []

    for row in cms_rows:
        payload = _section_item_to_payload(row)
        item_extra = payload['extra']
        entity_type = str(item_extra.get('entity_type') or item_extra.get('override_entity_type') or '').strip()
        entity_id = str(
            item_extra.get('catalog_entity_id') or item_extra.get('entity_id') or ''
        ).strip()
        if entity_type and entity_id:
            key = catalog_entity_key(entity_type, entity_id)
            if not row.is_visible:
                hidden = set(hidden)
                hidden.add(key)
            overrides[key] = payload
            item_extra.setdefault('source', 'cms_override')
            item_extra['entity_type'] = entity_type
            item_extra['entity_id'] = entity_id
        elif row.is_visible or include_hidden:
            item_extra.setdefault('source', 'cms')
            manual.append(payload)

    merged: list[dict[str, Any]] = []
    seen_override_keys: set[str] = set()
    for item in catalog_items:
        ref = item_entity_ref(item)
        if ref:
            key = catalog_entity_key(ref[0], ref[1])
            if key in deleted:
                continue
            if key in hidden:
                continue
            if is_catalog_slot_hidden(item, extra) and not (section.key == 'featured-events' and key in overrides):
                continue
            if key in overrides:
                override = dict(overrides[key])
                if key in seen_override_keys:
                    if section.key == 'featured-events':
                        continue
                    catalog_tab = str((item.get('extra') or {}).get('tab') or '')
                    override_tab = str((override.get('extra') or {}).get('tab') or '')
                    if catalog_tab and catalog_tab == override_tab:
                        continue
                    merged.append(_apply_cms_override_to_catalog_item(item, override))
                    continue
                override_extra = dict(override.get('extra') or {})
                catalog_extra = dict(item.get('extra') or {})
                if catalog_extra.get('tab') and not override_extra.get('tab'):
                    override_extra['tab'] = catalog_extra['tab']
                override_extra.update(
                    {
                        k: v
                        for k, v in catalog_extra.items()
                        if k not in override_extra or override_extra.get(k) in (None, '')
                    }
                )
                if not override_extra.get('event_count') and catalog_extra.get('event_count'):
                    override_extra['event_count'] = catalog_extra['event_count']
                if not override.get('event_count') and item.get('event_count'):
                    override['event_count'] = item['event_count']
                for field in ('image_url', 'href', 'title', 'subtitle', 'slug'):
                    if not (override.get(field) or '').strip() and (item.get(field) or '').strip():
                        override[field] = item[field]
                catalog_bg = (item.get('bg_image') or '').strip()
                if catalog_bg and not override.get('bg_image'):
                    override['bg_image'] = catalog_bg
                    override_extra['bg_image'] = catalog_bg
                override['extra'] = override_extra
                merged.append(override)
                seen_override_keys.add(key)
                continue
        if item.get('is_visible') is False and not include_hidden:
            continue
        merged.append(item)

    for key, override in overrides.items():
        if key not in seen_override_keys and key not in hidden:
            merged.append(override)

    if extra.get('merge_manual_items', True):
        merged.extend(manual)
        merged.sort(key=lambda row: (row.get('sort_order') or 0, str(row.get('id'))))

    merged = [
        {**row, 'badge': ''}
        if (row.get('extra') or {}).get('featured') is False and row.get('badge') == 'Featured'
        else row
        for row in merged
    ]
    result = _dedupe_items_by_tab_and_entity(merged)
    if section.key == 'popular-competitions':
        groups = {}
        for row in result:
            groups.setdefault(str((row.get('extra') or {}).get('tab') or 'Trending'), []).append(row)
        selections = extra.get('featured_cards') or {}
        for tab, rows in groups.items():
            def identity(row):
                ref = item_entity_ref(row)
                return ':'.join(ref) if ref else f"cms:{row.get('id')}"
            selected = selections.get(tab, extra.get('featured_card'))
            winner = next((row for row in rows if identity(row) == selected), None)
            if winner is None:
                winner = next((row for row in rows if (row.get('extra') or {}).get('featured') or row.get('badge') == 'Featured'), rows[0])
            for row in rows:
                row['extra'] = {**(row.get('extra') or {}), 'featured': row is winner}
    return result[:4] if section.key == 'trending-teams' else result


def discover_curation_rows(items: list[dict[str, Any]], extra: dict[str, Any] | None) -> list[dict[str, Any]]:
    hidden = catalog_hidden_keys(extra)
    rows: list[dict[str, Any]] = []
    for item in items:
        ref = item_entity_ref(item)
        if not ref:
            continue
        entity_type, entity_id = ref
        key = catalog_entity_key(entity_type, entity_id)
        tab = str((item.get('extra') or {}).get('tab') or '')
        slot_hidden = catalog_slot_key(entity_type, entity_id, tab) in catalog_hidden_slot_keys(extra) if tab else False
        rows.append(
            {
                'entity_type': entity_type,
                'entity_id': entity_id,
                'key': key,
                'title': item.get('title') or item.get('label') or entity_id,
                'subtitle': item.get('subtitle') or '',
                'tab': tab,
                'featured': bool((item.get('extra') or {}).get('featured')),
                'bg_image': item.get('bg_image') or '',
                'is_hidden': key in hidden or slot_hidden,
            }
        )
    return rows


def remove_section_entries(section, entries):
    """Permanently remove catalog rows from this section (not the same as Hide)."""
    from django.db import transaction
    with transaction.atomic():
        section = PageSection.objects.select_for_update().get(pk=section.pk)
        extra = dict(section.extra or {})
        hidden = catalog_hidden_keys(extra)
        deleted = catalog_deleted_keys(extra)
        entries = {str(entry).strip() for entry in entries if str(entry).strip()}
        for item in section.items.all():
            ref = item_entity_ref(_section_item_to_payload(item))
            key = catalog_entity_key(*ref) if ref else ''
            if f'cms:{item.pk}' in entries or (key and key in entries):
                if section.key == 'featured-events':
                    item_extra = item.extra or {}
                    tabs = item_extra.get('tabs') or [item_extra.get('tab')]
                    extra['curated_tabs'] = sorted(set(extra.get('curated_tabs') or []) | {tab for tab in tabs if tab})
                if ref:
                    extra = _strip_entity_from_hidden(extra, ref[0], ref[1])
                    hidden = catalog_hidden_keys(extra)
                    deleted.add(key)
                item.delete()
        for entry in entries:
            if entry.startswith('cms:') or ':' not in entry:
                continue
            entity_type, entity_id = entry.split(':', 1)
            extra = _strip_entity_from_hidden(extra, entity_type, entity_id)
            hidden = catalog_hidden_keys(extra)
            deleted.add(catalog_entity_key(entity_type, entity_id))
        section.extra = {
            **extra,
            'catalog_hidden': sorted(hidden),
            'catalog_deleted': sorted(deleted),
        }
        section.save(update_fields=['extra', 'updated_at'])
