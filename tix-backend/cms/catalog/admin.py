from __future__ import annotations

from typing import Any

from cms.catalog.curation import (
    catalog_entity_key,
    catalog_hidden_keys,
    discover_curation_rows,
    item_entity_ref,
)
from cms.pages.catalogs.category_hub import (
    build_music_categories_accordion_tree,
    build_tournaments_accordion_tree,
    section_uses_music_categories_accordion,
    section_uses_tournaments_accordion,
)


def _hub_accordion_tree(page: SitePage, section: PageSection) -> list[dict[str, Any]]:
    if section_uses_music_categories_accordion(section, page):
        return build_music_categories_accordion_tree(page, section)
    return build_tournaments_accordion_tree(page, section)


def _section_uses_hub_accordion(section: PageSection, page: SitePage) -> bool:
    return section_uses_music_categories_accordion(section, page) or section_uses_tournaments_accordion(
        section,
        page,
    )
from cms.catalog.picker import catalog_row_for_entity
from cms.ordering import next_sort_order
from cms.pages.catalogs.entity import build_entity_page_catalog_section_items
from cms.pages.catalogs.tournament_entity import tournament_entity_catalog_admin_enabled
from cms.pages.catalogs.football import build_category_hub_catalog_section_items
from cms.pages.catalogs.homepage import build_homepage_catalog_section_items
from cms.models import PageSection, SectionItem, SitePage


def _section_item_rows(section: PageSection, items: list | None = None) -> list:
    if items is not None:
        return items
    return list(section.items.all().order_by('sort_order', 'id'))


def _cms_override_index(section: PageSection, items: list | None = None) -> dict[str, SectionItem]:
    """SectionItem rows keyed by catalog entity (overrides + hide-via-is_visible)."""
    indexed: dict[str, SectionItem] = {}
    for row in _section_item_rows(section, items):
        extra = row.extra or {}
        entity_type = str(extra.get('entity_type') or extra.get('override_entity_type') or '').strip()
        entity_id = str(extra.get('catalog_entity_id') or extra.get('entity_id') or '').strip()
        if entity_type and entity_id:
            indexed[catalog_entity_key(entity_type, entity_id)] = row
    return indexed


def _manual_cms_rows(section: PageSection, items: list | None = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in _section_item_rows(section, items):
        extra = dict(row.extra or {})
        entity_type = str(extra.get('entity_type') or extra.get('override_entity_type') or '').strip()
        entity_id = str(extra.get('catalog_entity_id') or extra.get('entity_id') or '').strip()
        if entity_type and entity_id:
            continue
        rows.append(
            {
                'kind': 'manual',
                'cms_item_id': row.pk,
                'title': row.title,
                'subtitle': row.subtitle or '',
                'tab': extra.get('tab', ''),
                'tabs': list(extra.get('tabs') or []),
                'featured': bool(extra.get('featured')),
                'badge': row.badge or '',
                'is_hidden': not row.is_visible,
                'entity_type': '',
                'entity_id': '',
            }
        )
    return rows


def _raw_catalog_items(section: PageSection, page: SitePage) -> list[dict[str, Any]]:
    if page.slug == 'events':
        from cms.pages.catalogs.all_events import catalog_rows
        return catalog_rows(section)
    if page.page_type == SitePage.TYPE_ENTITY_DETAIL:
        if tournament_entity_catalog_admin_enabled(section, page):
            built = build_entity_page_catalog_section_items(section.key, page, section)
            return list(built or [])
        return []
    if page.page_type == SitePage.TYPE_DIRECTORY:
        built = build_entity_page_catalog_section_items(section.key, page, section)
        return list(built or [])
    if page.page_type == SitePage.TYPE_CATEGORY_HUB:
        if _section_uses_hub_accordion(section, page):
            return []
        built = build_category_hub_catalog_section_items(
            section.key,
            page,
            section,
            apply_hidden=False,
        )
        return list(built or [])
    built = build_homepage_catalog_section_items(
        section.key,
        dict(section.extra or {}),
        apply_hidden=False,
    )
    return list(built or [])


def _accordion_admin_rows(page: SitePage, section: PageSection) -> list[dict[str, Any]]:
    tree = _hub_accordion_tree(page, section)
    rows: list[dict[str, Any]] = []
    for node in tree:
        extra = node.get('extra') or {}
        entity_type = str(extra.get('entity_type') or '').strip()
        entity_id = str(extra.get('entity_id') or '').strip()
        if not entity_type or not entity_id:
            continue
        key = catalog_entity_key(entity_type, entity_id)
        rows.append(
            {
                'kind': 'catalog',
                'entity_type': entity_type,
                'entity_id': entity_id,
                'key': key,
                'title': node.get('label') or entity_id,
                'subtitle': '',
                'tab': '',
                'badge': '',
                'is_hidden': key in catalog_hidden_keys(section.extra),
                'cms_item_id': None,
                'event_count': len(node.get('children') or []),
            }
        )
    return rows


def _row_tab_labels(extra: dict[str, Any] | None, fallback: str = '') -> tuple[str, list[str]]:
    payload = extra or {}
    listed = [str(label).strip() for label in (payload.get('tabs') or []) if str(label).strip()]
    primary = str(payload.get('tab') or fallback or (listed[0] if listed else '')).strip()
    if primary and primary not in listed:
        listed = [primary, *listed]
    return primary, listed


def catalog_section_admin_panel(section: PageSection, page: SitePage) -> dict[str, Any]:
    """
    Admin snapshot for catalog-backed sections.

    Rows mirror the public API merge (catalog + SectionItem overrides). Hiding uses
    section.extra.catalog_hidden; catalog sync can add/remove rows while overrides
    stay keyed by entity_type:entity_id.
    """
    from cms.catalog.catalog_entity_bg import fill_missing_entity_backgrounds

    section_extra = section.extra or {}
    item_rows = _section_item_rows(section)
    overrides = _cms_override_index(section, item_rows)

    if _section_uses_hub_accordion(section, page):
        catalog_rows = _accordion_admin_rows(page, section)
        mode = 'accordion'
    else:
        raw_items = _raw_catalog_items(section, page)
        catalog_rows = []
        assigned_overrides = set()
        for curation in discover_curation_rows(raw_items, section_extra):
            key = curation['key']
            override = overrides.get(key)
            if section.key == 'featured-events' and override is not None:
                if key in assigned_overrides:
                    continue
                assigned_overrides.add(key)
            override_extra = (override.extra or {}) if override else {}
            tab, tabs = _row_tab_labels(override_extra)
            if not tab and not tabs:
                tab, tabs = _row_tab_labels({'tab': curation.get('tab') or ''})
            catalog_rows.append(
                {
                    'kind': 'catalog',
                    'entity_type': curation['entity_type'],
                    'entity_id': curation['entity_id'],
                    'key': key,
                    'title': curation['title'],
                    'subtitle': curation.get('subtitle') or '',
                    'tab': tab,
                    'tabs': tabs,
                    'badge': '',
                    'featured': bool(override_extra.get('featured', curation.get('featured', False))) if override else curation.get('featured', False),
                    'bg_image': ((override.bg_image if override else '') or curation.get('bg_image') or ''),
                    'is_hidden': curation['is_hidden'],
                    'cms_item_id': override.pk if override else None,
                    'has_override': override is not None,
                }
            )
        mode = 'items'

    catalog_keys = {row['key'] for row in catalog_rows}
    hidden_keys = catalog_hidden_keys(section_extra)
    for item in item_rows:
        extra = item.extra or {}
        entity_type = str(extra.get('entity_type') or extra.get('override_entity_type') or '').strip()
        entity_id = str(extra.get('catalog_entity_id') or extra.get('entity_id') or '').strip()
        if not entity_type or not entity_id:
            continue
        key = catalog_entity_key(entity_type, entity_id)
        if key in catalog_keys:
            continue
        tab, tabs = _row_tab_labels(extra)
        catalog_rows.append(
            {
                'kind': 'pinned',
                'entity_type': entity_type,
                'entity_id': entity_id,
                'key': key,
                'title': item.title or entity_id,
                'subtitle': item.subtitle or '',
                'tab': tab,
                'tabs': tabs,
                'featured': bool(extra.get('featured')),
                'badge': item.badge or '',
                'bg_image': (item.bg_image or '').strip(),
                'is_hidden': key in hidden_keys or not item.is_visible,
                'cms_item_id': item.pk,
                'has_override': True,
                'is_pinned': True,
            }
        )
        catalog_keys.add(key)

    deleted = set(section_extra.get('catalog_deleted') or [])
    catalog_rows = [row for row in catalog_rows if row['key'] not in deleted]
    fill_missing_entity_backgrounds(catalog_rows)
    manual_rows = _manual_cms_rows(section, item_rows)
    from cms.section_tabs import section_tab_labels
    tabs = ['Trending', 'Sports', 'Concerts'] if section.key == 'featured-events' else section_tab_labels(section_extra)
    groups = {tab: [] for tab in tabs}
    seen = set()
    for row in catalog_rows:
        row_tabs = [str(label).strip() for label in (row.get('tabs') or []) if str(label).strip()]
        if not row_tabs:
            row_tabs = [row.get('tab') or (tabs[0] if tabs else '')]
        if section.key == 'featured-events':
            row_tabs = [
                next((label for label in tabs if label.lower().rstrip('s') == str(label_name).lower().rstrip('s')), 'Trending')
                for label_name in row_tabs
            ]
            row['tab'] = row_tabs[0]
        for tab in row_tabs:
            identity = (tab, row['key'])
            if identity in seen:
                continue
            seen.add(identity)
            placed = dict(row)
            placed['tab'] = tab
            groups.setdefault(tab, []).append(placed)
    visible_catalog = sum(1 for row in catalog_rows if not row['is_hidden'])
    return {
        'mode': mode,
        'rows': catalog_rows + manual_rows,
        'catalog_rows': catalog_rows,
        'tab_groups': [{'grouper': tab, 'list': rows} for tab, rows in groups.items()],
        'manual_rows': manual_rows,
        'visible_catalog_count': visible_catalog,
        'hidden_catalog_count': len(catalog_rows) - visible_catalog,
    }


def catalog_item_from_entity(
    section: PageSection,
    page: SitePage,
    entity_type: str,
    entity_id: str,
) -> dict[str, Any] | None:
    for item in _raw_catalog_items(section, page):
        ref = item_entity_ref(item)
        if ref and ref[0] == entity_type and ref[1] == entity_id:
            return item
    if _section_uses_hub_accordion(section, page):
        for node in _hub_accordion_tree(page, section):
            extra = node.get('extra') or {}
            if extra.get('entity_type') == entity_type and extra.get('entity_id') == entity_id:
                return {
                    'title': node.get('label') or entity_id,
                    'subtitle': '',
                    'slug': node.get('slug') or '',
                    'href': node.get('href') or '',
                    'image_url': '',
                    'badge': '',
                    'extra': dict(extra),
                }
    return None


def _chosen_tabs(tab: str = '', tabs: list[str] | None = None) -> list[str]:
    chosen = [str(label).strip() for label in (tabs or []) if str(label).strip()]
    if not chosen and (tab or '').strip():
        chosen = [tab.strip()]
    seen: list[str] = []
    for label in chosen:
        if label not in seen:
            seen.append(label)
    return seen


def _apply_tabs(extra: dict[str, Any], chosen: list[str]) -> None:
    if not chosen:
        return
    extra['tab'] = chosen[0]
    if len(chosen) > 1:
        extra['tabs'] = chosen
    else:
        extra.pop('tabs', None)


def upsert_catalog_override_section_item(
    section: PageSection,
    page: SitePage,
    entity_type: str,
    entity_id: str,
    *,
    tab: str = '',
    tabs: list[str] | None = None,
) -> tuple[SectionItem | None, str]:
    """Create or return an existing CMS override row for a catalog entity."""
    entity_type = (entity_type or '').strip()
    entity_id = (entity_id or '').strip()
    if not entity_type or not entity_id:
        return None, 'missing'

    target_key = catalog_entity_key(entity_type, entity_id)
    hidden = catalog_hidden_keys(section.extra)
    deleted = set((section.extra or {}).get('catalog_deleted') or [])
    if target_key in deleted:
        deleted.remove(target_key)
        section.extra = {**(section.extra or {}), 'catalog_deleted': sorted(deleted)}
        section.save(update_fields=['extra', 'updated_at'])
    if target_key in hidden:
        hidden.remove(target_key)
        section.extra = {**(section.extra or {}), 'catalog_hidden': sorted(hidden)}
        section.save(update_fields=['extra', 'updated_at'])
    for row in section.items.all():
        if not section_item_is_catalog_override(row):
            continue
        extra = row.extra or {}
        if catalog_entity_key(
            str(extra.get('entity_type') or ''),
            str(extra.get('entity_id') or extra.get('catalog_entity_id') or ''),
        ) == target_key:
            chosen = _chosen_tabs(tab, tabs)
            if chosen:
                merged_extra = dict(extra)
                _apply_tabs(merged_extra, chosen)
                if row.extra != merged_extra:
                    row.extra = merged_extra
                    row.save(update_fields=['extra', 'updated_at'])
            return row, 'exists'

    catalog_row = catalog_item_from_entity(section, page, entity_type, entity_id)
    if catalog_row is None:
        catalog_row = catalog_row_for_entity(entity_type, entity_id, section, page)
    if catalog_row is None:
        return None, 'not_found'

    item_extra = dict(catalog_row.get('extra') or {})
    item_extra.setdefault('source', 'cms_pinned')
    item_extra['entity_type'] = entity_type
    item_extra['entity_id'] = entity_id
    chosen = _chosen_tabs(tab, tabs)
    _apply_tabs(item_extra, chosen)
    item = SectionItem.objects.create(
        section=section,
        title=catalog_row.get('title') or entity_id,
        subtitle=catalog_row.get('subtitle') or '',
        body=catalog_row.get('body') or '',
        slug=catalog_row.get('slug') or entity_id,
        href=catalog_row.get('href') or '',
        image_url=catalog_row.get('image_url') or '',
        bg_image=(catalog_row.get('bg_image') or '').strip(),
        badge=catalog_row.get('badge') or '',
        is_visible=True,
        sort_order=next_sort_order(section.items.all()),
        extra=item_extra,
    )
    return item, 'created'


def section_item_is_catalog_override(item: SectionItem) -> bool:
    extra = item.extra or {}
    entity_type = str(extra.get('entity_type') or extra.get('override_entity_type') or '').strip()
    entity_id = str(extra.get('catalog_entity_id') or extra.get('entity_id') or '').strip()
    return bool(entity_type and entity_id)
