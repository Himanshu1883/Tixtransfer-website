from __future__ import annotations

import re
from collections import Counter
from typing import Any

from api.models import Category, Event, Venue


def _category_map_from_venue_payload(payload: dict[str, Any]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    raw_categories = payload.get('block_categories')
    if isinstance(raw_categories, dict):
        for cid, name in raw_categories.items():
            if name:
                mapping[str(cid)] = str(name).strip()
    for key in ('categories', 'venue_categories', 'category_list'):
        rows = payload.get(key)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            cid = row.get('id') or row.get('category_id') or row.get('category')
            name = row.get('name') or row.get('category_name') or row.get('title') or ''
            if cid is not None and name:
                mapping[str(cid)] = str(name).strip()
    return mapping


def humanize_block_segment(segment: str) -> str:
    """Turn API slug segments into display labels (icheri-grandstand → Icheri Grandstand)."""
    cleaned = (segment or '').strip().replace('_', '-')
    if not cleaned:
        return ''
    parts = [part for part in re.split(r'[-\s]+', cleaned) if part]
    return ' '.join(part[:1].upper() + part[1:] if part else '' for part in parts)


def category_label_from_full_block_name(full_block_name: str) -> str:
    slug = (full_block_name or '').strip()
    if not slug:
        return ''
    if '_' in slug:
        left, right = slug.split('_', 1)
        left = left.strip()
        right = right.strip()
        if left and right and left.lower() == right.lower():
            return humanize_block_segment(left)
        if left:
            return humanize_block_segment(left)
    return humanize_block_segment(slug)


def _resolve_category_name_from_db(category_id: Any) -> str:
    if category_id in (None, ''):
        return ''
    try:
        numeric = int(category_id)
    except (TypeError, ValueError):
        return ''
    row = Category.objects.filter(source_numeric_id=numeric).first()
    return (row.name or '').strip() if row else ''


def _pick_canonical_label(candidates: list[str]) -> str:
    non_empty = [label.strip() for label in candidates if (label or '').strip()]
    if not non_empty:
        return ''
    counts = Counter(non_empty)
    return counts.most_common(1)[0][0]


def _coerce_category_id(value: Any) -> int | None:
    if value in (None, ''):
        return None
    try:
        numeric = int(value)
    except (TypeError, ValueError):
        return None
    return numeric if numeric > 0 else None


def _clean_seat_category_rows(rows: list[Any] | None) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    seen: set[int] = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        category_id = _coerce_category_id(row.get('category_id'))
        category_name = str(row.get('category_name') or '').strip()
        if category_id is None or not category_name or category_id in seen:
            continue
        seen.add(category_id)
        cleaned.append({'category_id': category_id, 'category_name': category_name})
    cleaned.sort(key=lambda item: item['category_id'])
    return cleaned


def seat_categories_from_map(category_names: dict[str, str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for key, name in category_names.items():
        category_id = _coerce_category_id(key)
        category_name = str(name or '').strip()
        if category_id is None or not category_name:
            continue
        rows.append({'category_id': category_id, 'category_name': category_name})
    rows.sort(key=lambda row: row['category_id'])
    return rows


def enrich_venue_blocks(
    blocks: list[dict[str, Any]],
    category_names: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    categories = dict(category_names or {})
    derived_by_category: dict[str, list[str]] = {}

    for block in blocks:
        if not isinstance(block, dict):
            continue
        category_id = block.get('category_id')
        category_key = str(category_id) if category_id is not None else ''
        existing = (block.get('category_name') or '').strip()
        if existing:
            if category_key:
                categories.setdefault(category_key, existing)
            continue
        derived = category_label_from_full_block_name(str(block.get('full_block_name') or ''))
        if not derived and category_key:
            derived = categories.get(category_key, '') or _resolve_category_name_from_db(category_id)
        if category_key and derived:
            derived_by_category.setdefault(category_key, []).append(derived)

    for category_key, labels in derived_by_category.items():
        if not (categories.get(category_key) or '').strip():
            categories[category_key] = _pick_canonical_label(labels)

    enriched: list[dict[str, Any]] = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        row = dict(block)
        category_id = row.get('category_id')
        category_key = str(category_id) if category_id is not None else ''
        name = (row.get('category_name') or '').strip()
        if not name:
            name = (
                categories.get(category_key, '')
                or category_label_from_full_block_name(str(row.get('full_block_name') or ''))
                or _resolve_category_name_from_db(category_id)
            )
        row['category_name'] = str(name or '').strip()
        if category_key and row['category_name']:
            categories.setdefault(category_key, row['category_name'])
        enriched.append(row)
    return enriched, categories


def _normalize_from_seat_categories(
    payload: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, str], list[dict[str, Any]]] | None:
    """SeatsBrokers /api/venues?category=true returns seat_categories with names."""
    rows = payload.get('seat_categories')
    if not isinstance(rows, list) or not rows:
        return None

    blocks_out: list[dict[str, Any]] = []
    category_names: dict[str, str] = {}
    seat_categories: list[dict[str, Any]] = []

    for row in rows:
        if not isinstance(row, dict):
            continue
        category_id = _coerce_category_id(row.get('category_id'))
        category_name = str(row.get('category_name') or '').strip()
        category_key = str(category_id) if category_id is not None else ''
        if category_id is not None and category_name:
            seat_categories.append({'category_id': category_id, 'category_name': category_name})
            category_names[category_key] = category_name
        for block in row.get('blocks') or []:
            if not isinstance(block, dict):
                continue
            blocks_out.append(
                {
                    'id': block.get('id'),
                    'category_id': category_id,
                    'category_name': category_name,
                    'full_block_name': str(block.get('full_block_name') or '').strip(),
                    'block_color': str(block.get('block_color') or '').strip(),
                }
            )

    blocks_out, category_names = enrich_venue_blocks(blocks_out, category_names)
    seat_categories = _clean_seat_category_rows(seat_categories)
    if not seat_categories and category_names:
        seat_categories = seat_categories_from_map(category_names)
    return blocks_out, category_names, seat_categories


def normalize_venue_blocks(
    payload: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, str], list[dict[str, Any]]]:
    """Parse SeatsBrokers venue payload into blocks, id→name map, and seat category rows."""
    from_seat_categories = _normalize_from_seat_categories(payload)
    if from_seat_categories is not None:
        return from_seat_categories

    category_names = _category_map_from_venue_payload(payload)
    blocks_out: list[dict[str, Any]] = []
    for block in payload.get('blocks') or []:
        if not isinstance(block, dict):
            continue
        category_id = block.get('category')
        category_key = str(category_id) if category_id is not None else ''
        category_name = (
            block.get('category_name')
            or block.get('name')
            or category_names.get(category_key, '')
            or _resolve_category_name_from_db(category_id)
        )
        if category_name and category_key and category_key not in category_names:
            category_names[category_key] = str(category_name).strip()
        blocks_out.append(
            {
                'id': block.get('id'),
                'category_id': category_id,
                'category_name': str(category_name or '').strip(),
                'full_block_name': str(block.get('full_block_name') or '').strip(),
                'block_color': str(block.get('block_color') or '').strip(),
            }
        )
    blocks_out, category_names = enrich_venue_blocks(blocks_out, category_names)
    seat_categories = seat_categories_from_map(category_names)
    return blocks_out, category_names, _clean_seat_category_rows(seat_categories)


def resolve_venue_for_event(event: Event) -> Venue | None:
    if event.venue_id:
        return event.venue
    stadium_id = (event.stadium_id or '').strip()
    if not stadium_id:
        return None
    return Venue.objects.filter(venue_id=stadium_id).first()


def serialize_seat_categories_for_event(event: Event, venue: Venue | None = None) -> list[dict[str, Any]]:
    """Homepage/catalog: only category_id + category_name per venue seat category."""
    venue = venue or resolve_venue_for_event(event)
    if venue is None:
        return []

    stored = _clean_seat_category_rows(venue.seat_categories)
    if stored:
        return stored

    categories = dict(venue.block_categories or {})
    if venue.blocks:
        _, categories = enrich_venue_blocks(list(venue.blocks or []), categories)
    return seat_categories_from_map(categories)


def serialize_venue_for_event(event: Event, venue: Venue | None = None) -> dict[str, Any]:
    """Venue + seating blocks for CMS/catalog event cards (non-homepage consumers)."""
    venue = venue or resolve_venue_for_event(event)
    if venue is None:
        stadium_id = (event.stadium_id or '').strip()
        if not stadium_id and not event.stadium_name:
            return {}
        return {
            'venue_id': stadium_id,
            'name': event.stadium_name or '',
            'image': event.stadium_image or '',
            'city_name': event.city_name or '',
            'country_name': event.country_name or '',
            'blocks': [],
            'categories': {},
        }

    blocks, categories = enrich_venue_blocks(list(venue.blocks or []), dict(venue.block_categories or {}))

    return {
        'venue_id': venue.venue_id,
        'name': venue.name or event.stadium_name or '',
        'image': venue.image or event.stadium_image or '',
        'city_name': venue.city_name or event.city_name or '',
        'country_name': venue.country_name or event.country_name or '',
        'blocks': blocks,
        'categories': categories,
    }
