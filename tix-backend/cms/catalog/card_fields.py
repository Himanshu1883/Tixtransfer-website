"""Normalize storefront card payloads: backgrounds live in ``bg_image``, not ``image_url``."""

from __future__ import annotations

from typing import Any

# ``image_url`` is a logo / map / avatar for these entities; background is ``bg_image``.
_LOGO_IMAGE_ENTITY_TYPES = frozenset({'event', 'tournament', 'team', 'performer'})


def _should_promote_image_url_to_bg(entity_type: str, image_url: str) -> bool:
    if not image_url:
        return False
    lowered = image_url.lower()
    if lowered.endswith('.svg') or '/stadium/maps/' in lowered:
        return False
    if entity_type in _LOGO_IMAGE_ENTITY_TYPES:
        return False
    if entity_type in ('music_show_type', 'competition', 'guide'):
        return True
    if '/backend-uploads/v3/cms/' in lowered or '/images/competitions/' in lowered:
        return True
    return False


def resolve_payload_background(row: dict[str, Any]) -> str:
    extra = row.get('extra') or {}
    if not isinstance(extra, dict):
        extra = {}
    return (
        str(row.get('bg_image') or '').strip()
        or str(row.get('background_image_url') or '').strip()
        or str(extra.get('bg_image') or '').strip()
        or str(extra.get('background_image') or '').strip()
    )


def apply_payload_background_fields(row: dict[str, Any]) -> dict[str, Any]:
    """Sync bg_image, background_image_url, and extra.background_* on sections and card-like dicts."""
    out = normalize_cms_card_item(dict(row))
    bg = (out.get('bg_image') or '').strip()
    bg_url = str(out.get('background_image_url') or '').strip()
    if bg and not bg_url:
        out['background_image_url'] = bg
    elif bg_url and not bg:
        out['bg_image'] = bg_url
        extra = dict(out.get('extra') or {})
        extra['bg_image'] = bg_url
        extra['background_image'] = bg_url
        out['extra'] = extra
    elif bg:
        extra = dict(out.get('extra') or {})
        extra.setdefault('background_image', bg)
        out['extra'] = extra
    return out


def _normalize_card_like_dict(card: dict[str, Any]) -> dict[str, Any]:
    row = apply_payload_background_fields(card)
    if not (row.get('bg_image') or '').strip():
        image_url = str(row.get('image_url') or '').strip()
        if image_url and not image_url.lower().endswith('.svg') and '/stadium/maps/' not in image_url.lower():
            extra = dict(row.get('extra') or {})
            row['bg_image'] = image_url
            extra['bg_image'] = image_url
            row['extra'] = extra
    return row


def _normalize_extra_nested_cards(extra: dict[str, Any]) -> dict[str, Any]:
    patched = dict(extra)
    sidecards = patched.get('sidecards')
    if isinstance(sidecards, list):
        patched['sidecards'] = [_normalize_card_like_dict(card) for card in sidecards if isinstance(card, dict)]
    stats = patched.get('stats')
    if isinstance(stats, list):
        patched['stats'] = [_normalize_card_like_dict(card) for card in stats if isinstance(card, dict)]
    mosaic = patched.get('mosaic')
    if isinstance(mosaic, dict):
        patched['mosaic'] = {
            key: value
            for key, value in mosaic.items()
        }
        for key, value in list(patched['mosaic'].items()):
            if isinstance(value, dict):
                patched['mosaic'][key] = apply_payload_background_fields(value)
    return patched


def normalize_cms_card_item(item: dict[str, Any]) -> dict[str, Any]:
    row = dict(item)
    extra = dict(row.get('extra') or {})
    entity_type = str(extra.get('entity_type') or extra.get('override_entity_type') or '').strip().lower()

    bg = (row.get('bg_image') or extra.get('bg_image') or '').strip()
    image_url = (row.get('image_url') or '').strip()
    if not bg and image_url and _should_promote_image_url_to_bg(entity_type, image_url):
        bg = image_url

    row['bg_image'] = bg
    extra['bg_image'] = bg
    row['extra'] = extra
    return row


def _normalize_card_tree(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for node in nodes:
        row = normalize_cms_card_item(node)
        children = row.get('children')
        if isinstance(children, list) and children:
            row['children'] = _normalize_card_tree(children)
        normalized.append(row)
    return normalized


def normalize_section_card_payload(section: dict[str, Any]) -> dict[str, Any]:
    payload = apply_payload_background_fields(dict(section))
    items = payload.get('items')
    if isinstance(items, list):
        payload['items'] = [normalize_cms_card_item(row) for row in items]
    extra = _normalize_extra_nested_cards(dict(payload.get('extra') or {}))
    grouped = extra.get('items_by_tab')
    if isinstance(grouped, dict):
        extra['items_by_tab'] = {
            tab: [normalize_cms_card_item(row) for row in list(rows or [])] for tab, rows in grouped.items()
        }
    payload['extra'] = extra
    children = payload.get('children')
    if isinstance(children, list) and children:
        payload['children'] = _normalize_card_tree(children)
    return payload
