"""Section-level hero backgrounds and catalog fallbacks for CMS API payloads."""

from __future__ import annotations

from typing import Any

from cms.catalog.card_fields import apply_payload_background_fields
from cms.models import PageSection, SitePage
from cms.pages.kinds import ENTITY_EVENT, ENTITY_TEAM, ENTITY_TOURNAMENT


def section_is_hero(section: PageSection, page: SitePage | None) -> bool:
    if section.key == 'hero':
        return True
    if page is None or page.page_type != SitePage.TYPE_ENTITY_DETAIL:
        return False
    extra = page.extra or {}
    kind = extra.get('entity_kind')
    if kind == ENTITY_TEAM:
        from cms.pages.catalogs.team_entity import team_section_template_key

        return team_section_template_key(section) == 'hero'
    if kind == ENTITY_TOURNAMENT:
        from cms.pages.catalogs.tournament_entity import tournament_section_template_key

        return tournament_section_template_key(section) == 'hero'
    return False


def enrich_hero_background_from_page(
    payload: dict[str, Any],
    section: PageSection,
    page: SitePage,
) -> dict[str, Any]:
    """Use the catalog background for entity heroes, retaining CMS fallbacks when unset."""
    if not section_is_hero(section, page):
        return payload
    from cms.catalog.catalog_entity_bg import resolve_entity_bg_image

    extra = dict(payload.get('extra') or {})
    page_extra = page.extra or {}
    kind = page_extra.get('entity_kind') or ''
    catalog_id = str(page_extra.get('catalog_id') or page_extra.get('entity_id') or page_extra.get('event_id') or '').strip()
    name = str(page_extra.get('title') or page.title or '').strip()
    if kind == ENTITY_EVENT and not catalog_id:
        from cms.pages.event_slug import resolve_event
        event = resolve_event(page.slug)
        catalog_id = event.event_id if event is not None else ''
    # An explicitly assigned catalog image is authoritative across the site.
    from cms.catalog.catalog_entity_bg import enrich_catalog_backgrounds
    catalog_row = enrich_catalog_backgrounds({'kind': kind, 'catalog_id': catalog_id})
    # Tournament section images are editable CMS content. An imported or admin
    # image must not be replaced by the catalog's shared competition card image.
    from cms.preserve import is_cms_preserved
    section_extra = section.extra or {}
    cms_image = (
        payload.get('background_image_url') or section.background_image_url
        if kind in (ENTITY_TOURNAMENT, ENTITY_TEAM) and section.background_image_url
        and (section_extra.get('image_import') or is_cms_preserved(section_extra))
        else ''
    )
    bg = cms_image or catalog_row.get('bg_image') or ''
    if not bg:
        from cms.catalog.card_fields import resolve_payload_background
        bg = resolve_payload_background(payload) or resolve_entity_bg_image(kind, catalog_id, label=name)

    if not bg:
        return payload

    row = dict(payload)
    row['bg_image'] = bg
    row['background_image_url'] = bg
    extra['bg_image'] = bg
    extra['background_image'] = bg
    row['extra'] = extra
    return row


def finalize_section_background(
    payload: dict[str, Any],
    section: PageSection,
    page: SitePage | None,
) -> dict[str, Any]:
    row = apply_payload_background_fields(payload)
    if page is not None:
        row = enrich_hero_background_from_page(row, section, page)
    return row
