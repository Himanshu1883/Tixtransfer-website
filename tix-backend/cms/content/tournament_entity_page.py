from __future__ import annotations

from cms.models import PageSection, SitePage
from cms.pages.catalogs.tournament_entity import (
    TOURNAMENT_CATALOG_SECTION_KEYS,
    TOURNAMENT_ENTITY_SECTION_KEYS,
    tournament_template_keys_on_page,
)
from cms.pages.kinds import ENTITY_TOURNAMENT
from cms.content.core import _section
from cms.content.force import seed_force_enabled
from cms.content.tournament_pack_apply import apply_pack_for_page
from cms.content.tournament_page_copy import generic_tournament_section_defaults
from cms.content.tournament_pack_registry import get_tournament_copy_pack

_STALE_TOURNAMENT_KEYS = ('about',)


def add_missing_tournament_entity_sections(page: SitePage) -> int:
    extra = page.extra or {}
    if extra.get('entity_kind') != ENTITY_TOURNAMENT:
        return 0
    present = tournament_template_keys_on_page(page)
    created = 0
    # Every tournament detail API uses the same template key set. Imported
    # storefront copy changes the values, never the structural section roles.
    from cms.pages.catalogs.tournament_entity import FIXED_TOURNAMENT_SECTION_KEYS
    keys = FIXED_TOURNAMENT_SECTION_KEYS if extra.get('strict_tournament_content') else TOURNAMENT_ENTITY_SECTION_KEYS
    for index, key in enumerate(keys, start=1):
        if key in present:
            continue
        section_extra = {'template_key': key}
        if key in TOURNAMENT_CATALOG_SECTION_KEYS:
            section_extra['source'] = 'catalog'
        else:
            # Let the API's generic tournament defaults fill empty copy until a
            # source pack or admin edit supplies content.
            section_extra['source'] = 'template'
        _section(page, key, index * 10, extra=section_extra)
        created += 1
    return created


def apply_generic_tournament_copy(page: SitePage) -> None:
    name = str((page.extra or {}).get('title') or page.title or 'Tournament').strip()
    defaults = generic_tournament_section_defaults(name)
    for index, key in enumerate(TOURNAMENT_ENTITY_SECTION_KEYS, start=1):
        spec = defaults.get(key, {})
        section_extra = dict(spec.get('extra') or {})
        section_extra['template_key'] = key
        if key in TOURNAMENT_CATALOG_SECTION_KEYS:
            section_extra['source'] = 'catalog'
        elif not section_extra.get('source'):
            section_extra['source'] = 'cms'
            section_extra['content_source'] = 'cms'
        _section(
            page,
            key,
            index * 10,
            heading=spec.get('heading', ''),
            subheading=spec.get('subheading', ''),
            body=spec.get('body', ''),
            cta_label=spec.get('cta_label', ''),
            cta_href=spec.get('cta_href', ''),
            extra=section_extra,
        )


def apply_tournament_entity_copy(page: SitePage, *, force: bool = False) -> None:
    if (page.extra or {}).get('entity_kind') != ENTITY_TOURNAMENT:
        return
    pack = get_tournament_copy_pack(page.slug, str((page.extra or {}).get('title') or page.title))
    if pack and pack.get('format') == 'storefront_sections_v1':
        from cms.content.tournament_pack_apply import apply_storefront_sections
        apply_storefront_sections(page, pack)
        return
    if force or seed_force_enabled():
        qs = PageSection.objects.filter(page=page)
        qs.filter(key__in=_STALE_TOURNAMENT_KEYS).delete()
        qs.exclude(key__in=TOURNAMENT_ENTITY_SECTION_KEYS).delete()
        PageSection.objects.filter(page=page).delete()

    if get_tournament_copy_pack(page.slug, str((page.extra or {}).get('title') or page.title)):
        apply_pack_for_page(page)
        return

    add_missing_tournament_entity_sections(page)
    if force or seed_force_enabled():
        apply_generic_tournament_copy(page)


def seed_tournament_entity_page_sections(page: SitePage, *, replace: bool = False) -> None:
    if (page.extra or {}).get('entity_kind') != ENTITY_TOURNAMENT:
        return
    if replace:
        apply_tournament_entity_copy(page, force=True)
        return
    add_missing_tournament_entity_sections(page)
