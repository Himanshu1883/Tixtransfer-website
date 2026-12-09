"""Canonical Popular Competitions section (homepage) shared across CMS APIs."""

from __future__ import annotations

from typing import Any

from cms.catalog.curation import catalog_entity_key
from cms.catalog.popular_competitions import build_curated_popular_competitions_items
from cms.models import PageSection, SectionItem, SitePage
from cms.section_tabs import section_tab_labels

HOMEPAGE_SLUG = '1boxoffice'
SECTION_KEY = 'popular-competitions'


def homepage_popular_competitions_section() -> PageSection | None:
    page = SitePage.objects.filter(
        slug=HOMEPAGE_SLUG,
        page_type=SitePage.TYPE_HOMEPAGE,
    ).first()
    if page is None:
        return None
    return PageSection.objects.filter(page_id=page.pk, key=SECTION_KEY).first()


def build_canonical_popular_competitions_catalog() -> list[dict[str, Any]]:
    """Curated default cards using homepage section extra (tabs, limits, hidden keys)."""
    section = homepage_popular_competitions_section()
    extra = dict(section.extra or {}) if section else {}
    return build_curated_popular_competitions_items(extra)


def filter_popular_competitions_items_for_section(
    items: list[dict[str, Any]],
    section_extra: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    tabs = section_tab_labels(section_extra or {})
    if not tabs:
        return items
    tab_set = set(tabs)
    filtered: list[dict[str, Any]] = []
    for item in items:
        tab = str((item.get('extra') or {}).get('tab') or '')
        if tab in tab_set:
            filtered.append(item)
    return filtered


def _item_match_keys(item: SectionItem) -> tuple[str, str]:
    extra = dict(item.extra or {})
    entity_type = str(extra.get('entity_type') or 'competition').strip()
    entity_id = str(extra.get('entity_id') or item.slug or '').strip()
    tab = str(extra.get('tab') or '').strip()
    return catalog_entity_key(entity_type, entity_id), tab


def _find_homepage_item(homepage_section: PageSection, entity_key: str, tab: str) -> SectionItem | None:
    for row in homepage_section.items.all().order_by('sort_order', 'id'):
        row_key, row_tab = _item_match_keys(row)
        if row_key == entity_key and row_tab == tab:
            return row
    return None


def _copy_section_item_fields(source: SectionItem, target: SectionItem) -> None:
    target.title = source.title
    target.subtitle = source.subtitle
    target.body = source.body
    target.slug = source.slug
    target.href = source.href
    target.image_url = source.image_url
    target.bg_image = source.bg_image
    target.badge = source.badge
    target.is_visible = source.is_visible
    target.sort_order = source.sort_order
    target.extra = dict(source.extra or {})


def _create_homepage_mirror(source: SectionItem, homepage_section: PageSection) -> None:
    SectionItem.objects.create(
        section=homepage_section,
        title=source.title,
        subtitle=source.subtitle,
        body=source.body,
        slug=source.slug,
        href=source.href,
        image_url=source.image_url,
        bg_image=source.bg_image,
        badge=source.badge,
        is_visible=source.is_visible,
        sort_order=source.sort_order,
        extra=dict(source.extra or {}),
    )


def mirror_popular_competition_section_item_to_homepage(
    item: SectionItem,
    *,
    deleted: bool = False,
) -> None:
    section = item.section
    if section.key != SECTION_KEY:
        return
    homepage_section = homepage_popular_competitions_section()
    if homepage_section is None or homepage_section.pk == section.pk:
        return

    entity_key, tab = _item_match_keys(item)
    if not entity_key.split(':', 1)[-1]:
        return

    if deleted:
        match = _find_homepage_item(homepage_section, entity_key, tab)
        if match:
            match.delete()
        return

    match = _find_homepage_item(homepage_section, entity_key, tab)
    if match:
        _copy_section_item_fields(item, match)
        match.save()
    else:
        _create_homepage_mirror(item, homepage_section)
