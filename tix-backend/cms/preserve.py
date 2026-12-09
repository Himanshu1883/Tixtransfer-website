"""Keep admin-edited CMS rows from being overwritten by seed/repair jobs."""

from __future__ import annotations

from typing import Any

from cms.locale_import import merge_extra

CMS_PRESERVED_KEY = 'cms_preserved'


def is_cms_preserved(extra: dict[str, Any] | None) -> bool:
    return bool((extra or {}).get(CMS_PRESERVED_KEY))


def mark_cms_preserved(extra: dict[str, Any] | None) -> dict[str, Any]:
    merged = dict(extra or {})
    merged[CMS_PRESERVED_KEY] = True
    return merged


def _merge_seed_sidecards(
    existing: list[Any] | None,
    incoming: list[Any] | None,
) -> list[dict[str, Any]]:
    """Append seed sidecards missing from stored extra (match on card ``key``)."""
    current_rows = [row for row in (existing or []) if isinstance(row, dict)]
    seed_rows = [row for row in (incoming or []) if isinstance(row, dict)]
    if not seed_rows:
        return current_rows
    if not current_rows:
        return [dict(row) for row in seed_rows]
    by_key: dict[str, dict[str, Any]] = {}
    for row in current_rows:
        card_key = str(row.get('key') or '').strip()
        if card_key:
            by_key[card_key] = dict(row)
    merged = [dict(row) for row in current_rows]
    for seed in seed_rows:
        card_key = str(seed.get('key') or '').strip()
        if card_key and card_key in by_key:
            continue
        merged.append(dict(seed))
    return merged


def merge_seed_extra(existing: dict[str, Any] | None, incoming: dict[str, Any] | None) -> dict[str, Any]:
    """Fill in missing seed keys only — never replace values already stored in the DB."""
    merged = dict(existing or {})
    incoming = dict(incoming or {})
    for key, value in incoming.items():
        if key == 'i18n':
            merged = merge_extra(merged, {key: value})
            continue
        if key == 'sidecards' and isinstance(value, list):
            merged[key] = _merge_seed_sidecards(
                merged.get('sidecards') if isinstance(merged.get('sidecards'), list) else None,
                value,
            )
            continue
        current = merged.get(key)
        if current in (None, '', [], {}):
            merged[key] = value
    return merged
