from __future__ import annotations

from typing import Any

from cms.models import NavItem, PageSection, SitePage
from cms.catalog.navigation import (
    MUSIC_CATEGORY_FILTER,
    PRIMARY_NAV_MEGA_DEFAULTS,
    build_music_category_cascade,
    build_tournament_cascade,
    category_filter_from_extra,
    effective_nav_extra,
    resolved_mega_column_labels,
)

TOURNAMENTS_ACCORDION_LAYOUT = 'tournaments_accordion'
MUSIC_CATEGORIES_ACCORDION_LAYOUT = 'music_categories_accordion'
TOURNAMENTS_SECTION_KEY = 'tournaments'


from cms.public_cache import memoize_catalog_rows


@memoize_catalog_rows
def _primary_nav_root(slug: str) -> NavItem | None:
    return (
        NavItem.objects.filter(menu__key='primary', slug=slug, parent__isnull=True)
        .select_related('menu')
        .first()
    )


def resolve_category_hub_catalog_extra(page: SitePage, section: PageSection | None = None) -> dict[str, Any]:
    """Merge nav mega defaults, primary nav CMS config, page, and section extras."""
    nav_slug = (page.extra or {}).get('catalog_nav_slug') or page.slug
    if page.page_type == SitePage.TYPE_DIRECTORY:
        from cms.pages.catalogs.directory_hub import directory_catalog_nav_slug

        override = directory_catalog_nav_slug(page)
        if override:
            nav_slug = override
    layers: list[dict[str, Any]] = [
        dict(PRIMARY_NAV_MEGA_DEFAULTS.get(nav_slug, {})),
    ]
    nav_root = _primary_nav_root(str(nav_slug))
    if nav_root is not None:
        layers.append(effective_nav_extra(nav_root))
    layers.append(dict(page.extra or {}))
    if section is not None:
        layers.append(dict(section.extra or {}))
    merged: dict[str, Any] = {}
    for layer in layers:
        merged.update(layer)
    merged['mega_column_labels'] = resolved_mega_column_labels(merged)
    return merged


def section_uses_music_categories_accordion(section: PageSection, page: SitePage) -> bool:
    extra = section.extra or {}
    if extra.get('source') == 'cms':
        return False
    if extra.get('layout') == MUSIC_CATEGORIES_ACCORDION_LAYOUT:
        return True
    nav_slug = (page.extra or {}).get('catalog_nav_slug') or page.slug
    return section.key == TOURNAMENTS_SECTION_KEY and nav_slug == 'music-show-tickets'


def section_uses_tournaments_accordion(section: PageSection, page: SitePage | None = None) -> bool:
    extra = section.extra or {}
    if extra.get('source') == 'cms':
        return False
    if extra.get('layout') == MUSIC_CATEGORIES_ACCORDION_LAYOUT:
        return False
    if page is not None and section_uses_music_categories_accordion(section, page):
        return False
    if section.key == TOURNAMENTS_SECTION_KEY:
        if page is not None:
            nav_slug = (page.extra or {}).get('catalog_nav_slug') or page.slug
            if nav_slug == 'music-show-tickets':
                return False
        return True
    return extra.get('layout') == TOURNAMENTS_ACCORDION_LAYOUT


def build_tournaments_accordion_tree(
    page: SitePage,
    section: PageSection,
    *,
    lite: bool = False,
) -> list[dict[str, Any]]:
    extra = resolve_category_hub_catalog_extra(page, section)
    category_filter = category_filter_from_extra(extra)
    href_prefix = (extra.get('href_prefix') or f'/{page.slug}').strip()
    return build_tournament_cascade(category_filter, href_prefix, extra, lite=lite)


def build_music_categories_accordion_tree(
    page: SitePage,
    section: PageSection,
    *,
    lite: bool = False,
) -> list[dict[str, Any]]:
    extra = resolve_category_hub_catalog_extra(page, section)
    nav_root = _primary_nav_root(str((page.extra or {}).get('catalog_nav_slug') or page.slug))
    if nav_root is None:
        return []
    category_filter = category_filter_from_extra(extra) or MUSIC_CATEGORY_FILTER
    href_prefix = (extra.get('href_prefix') or f'/{page.slug}').strip()
    return build_music_category_cascade(nav_root, category_filter, href_prefix, lite=lite)


def attach_music_categories_accordion(
    section_payload: dict[str, Any],
    page: SitePage,
    section: PageSection,
    *,
    lite: bool = False,
) -> dict[str, Any]:
    extra = dict(section_payload.get('extra') or {})
    extra.setdefault('source', 'catalog')
    extra.setdefault('layout', MUSIC_CATEGORIES_ACCORDION_LAYOUT)
    labels = extra.get('mega_column_labels') or {}
    extra.setdefault('accordion_label', labels.get('categories') or 'Categories')
    tree = build_music_categories_accordion_tree(page, section, lite=lite)
    payload = dict(section_payload)
    payload['extra'] = extra
    payload['items'] = []
    payload['children'] = tree
    return payload


def attach_tournaments_accordion(
    section_payload: dict[str, Any],
    page: SitePage,
    section: PageSection,
    *,
    lite: bool = False,
) -> dict[str, Any]:
    extra = dict(section_payload.get('extra') or {})
    extra.setdefault('source', 'catalog')
    extra.setdefault('layout', TOURNAMENTS_ACCORDION_LAYOUT)
    labels = extra.get('mega_column_labels') or {}
    extra.setdefault('accordion_label', labels.get('tournaments') or 'Tournaments')
    tree = build_tournaments_accordion_tree(page, section, lite=lite)
    payload = dict(section_payload)
    payload['extra'] = extra
    payload['items'] = []
    payload['children'] = tree
    return payload
