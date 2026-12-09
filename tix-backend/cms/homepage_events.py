"""Event IDs referenced by the public homepage CMS payload."""

from __future__ import annotations

from cms.catalog.curation import item_entity_ref
from cms.models import SitePage
from cms.services import get_page_by_type, serialize_page


def _collect_from_items(items: list, seen: set[str], out: list[str]) -> None:
    for item in items or []:
        if not isinstance(item, dict):
            continue
        ref = item_entity_ref(item)
        if ref and ref[0] == 'event' and ref[1] not in seen:
            seen.add(ref[1])
            out.append(ref[1])


def homepage_catalog_event_ids() -> list[str]:
    """Same event rows as ``GET /api/cms/homepage/`` catalog sections (featured-events, etc.)."""
    page = get_page_by_type(SitePage.TYPE_HOMEPAGE)
    if page is None:
        return []
    payload = serialize_page(page, include_hidden=False)
    seen: set[str] = set()
    ids: list[str] = []
    for section in payload.get('sections') or []:
        if not isinstance(section, dict):
            continue
        _collect_from_items(section.get('items'), seen, ids)
        extra = section.get('extra') or {}
        grouped = extra.get('items_by_tab')
        if isinstance(grouped, dict):
            for rows in grouped.values():
                _collect_from_items(list(rows or []), seen, ids)
    return ids
