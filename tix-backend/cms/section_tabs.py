from __future__ import annotations

from typing import Any


FEATURED_EVENT_TABS = ['Trending', 'Sports', 'Concerts']


def section_destination_tabs(section) -> list[str]:
    """Tabs a catalog add can target. Featured events always offers the three homepage tabs."""
    if getattr(section, 'key', '') == 'featured-events':
        return list(FEATURED_EVENT_TABS)
    return section_tab_labels(getattr(section, 'extra', None) or {})


def section_tab_labels(extra: dict[str, Any] | None) -> list[str]:
    tabs = (extra or {}).get('tabs')
    if not isinstance(tabs, list):
        return []
    return [str(tab).strip() for tab in tabs if str(tab).strip()]


def section_has_tabs(section_payload: dict[str, Any] | None) -> bool:
    if not section_payload:
        return False
    return bool(section_tab_labels(section_payload.get('extra')))


def attach_section_items_by_tab(section_payload: dict) -> dict:
    """When section.extra.tabs is set, expose extra.items_by_tab for the storefront."""
    extra = dict(section_payload.get('extra') or {})
    tabs = section_tab_labels(extra)
    if not tabs:
        extra.pop('items_by_tab', None)
        section_payload['extra'] = extra
        return section_payload

    grouped: dict[str, list] = {tab: [] for tab in tabs}
    default_tab = tabs[0]
    known = set(tabs)
    for item in section_payload.get('items') or []:
        item_extra = item.get('extra') or {}
        listed = [str(tab).strip() for tab in (item_extra.get('tabs') or []) if str(tab).strip()]
        item_tabs = [tab for tab in listed if tab in known] or [str(item_extra.get('tab') or default_tab)]
        for tab in item_tabs:
            grouped.setdefault(tab, []).append(item)
    extra['items_by_tab'] = grouped
    section_payload['extra'] = extra
    return section_payload


def align_localized_section_tabs(source: dict, localized: dict, translate=None) -> dict:
    """Keep label-keyed tab membership aligned with the displayed section labels.

    CMS tab strings are display labels in this legacy contract, not entity IDs.
    Map explicit section overrides by position before applying shared fallbacks.
    Rebuild derived groups from the flat items so stale English keys cannot hide cards.
    """
    tabs = section_tab_labels(localized.get('extra'))
    if not tabs or not isinstance(localized.get('items'), list):
        return localized
    source_tabs = section_tab_labels(source.get('extra'))
    aliases = dict(zip(source_tabs, tabs)) if len(source_tabs) == len(tabs) else {}
    def label(value):
        if not isinstance(value, str):
            return value
        value = value.strip()
        if value in tabs:
            return value
        candidate = aliases.get(value, value)
        if candidate not in tabs and translate:
            candidate = translate(candidate)
        return candidate if candidate in tabs else value
    def localized_item(item):
        extra = dict(item.get('extra') or {})
        if isinstance(extra.get('tab'), str):
            extra['tab'] = label(extra['tab'])
        if isinstance(extra.get('tabs'), list):
            extra['tabs'] = list(dict.fromkeys(label(value) for value in extra['tabs']))
        return {**item, 'extra': extra}
    items = [localized_item(item) for item in localized['items']]
    extra = dict(localized.get('extra') or {})
    if isinstance(extra.get('active_tab'), str):
        extra['active_tab'] = label(extra['active_tab'])
    result = attach_section_items_by_tab({**localized, 'items': items, 'extra': extra})
    # A ?tab= filter intentionally narrows only the flat items, not other groups.
    original_groups = (localized.get('extra') or {}).get('items_by_tab')
    if extra.get('active_tab') and isinstance(original_groups, dict):
        grouped = {tab: [] for tab in tabs}
        for tab, members in original_groups.items():
            if not isinstance(members, list):
                continue
            bucket = grouped.setdefault(label(tab), [])
            for item in members:
                item = localized_item(item)
                if item not in bucket:
                    bucket.append(item)
        result['extra']['items_by_tab'] = grouped
    return result


def apply_page_tab_filter(page_payload: dict, tab: str) -> dict:
    """
    Optional storefront filter: GET /api/cms/homepage/?tab=Sports
    Limits each tabbed section's flat ``items`` list to that tab (items_by_tab unchanged).
    """
    label = (tab or '').strip()
    if not label:
        return page_payload
    sections = page_payload.get('sections')
    if not isinstance(sections, list):
        return page_payload
    for section in sections:
        if not section_has_tabs(section):
            continue
        grouped = (section.get('extra') or {}).get('items_by_tab') or {}
        if label not in grouped:
            continue
        extra = dict(section.get('extra') or {})
        extra['active_tab'] = label
        section['extra'] = extra
        section['items'] = list(grouped[label])
    return page_payload
