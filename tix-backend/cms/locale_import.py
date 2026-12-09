from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from django.db import transaction

from cms.i18n import (
    CMS_NAV_ITEM,
    CMS_NAV_MENU,
    CMS_PAGE_SECTION,
    CMS_SECTION_ITEM,
    CMS_SITE_PAGE,
    OBJECT_TYPE_CATALOG_NAME,
)
from cms.models import LocaleString, NavItem, NavMenu, PageSection, SectionItem, SitePage

LOCALE_DATA_DIR = Path(__file__).resolve().parent / 'locale_data'

SECTION_FIELD_KEYS = ('heading', 'subheading', 'body', 'cta_label')


def merge_extra(existing: dict[str, Any] | None, incoming: dict[str, Any] | None) -> dict[str, Any]:
    """Merge seed/config extra into stored extra without dropping i18n blocks."""
    merged = dict(existing or {})
    incoming = dict(incoming or {})
    for key, value in incoming.items():
        if key == 'i18n' and isinstance(value, dict):
            i18n = dict(merged.get('i18n') or {})
            for locale, block in value.items():
                if isinstance(block, dict):
                    i18n[locale] = {**(i18n.get(locale) or {}), **block}
                else:
                    i18n[locale] = block
            merged['i18n'] = i18n
        else:
            merged[key] = value
    return merged


def _locale_file(locale: str, name: str) -> Path:
    return LOCALE_DATA_DIR / locale / f'{name}.json'


def _store_value(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def upsert_locale_fields(
    object_type: str,
    object_id: str | int,
    locale: str,
    fields: dict[str, Any],
) -> int:
    oid = str(object_id)
    updated = 0
    for field_name, value in fields.items():
        if value is None or value == '':
            continue
        LocaleString.objects.update_or_create(
            object_type=object_type,
            object_id=oid,
            field_name=field_name,
            locale=locale,
            defaults={'value': _store_value(value)},
        )
        updated += 1
    return updated


def _apply_page_block(page: SitePage, locale: str, page_block: dict[str, Any]) -> int:
    fields: dict[str, Any] = dict(page_block.get('extra') or {})
    for field in ('title', 'seo_title', 'seo_description'):
        if field in page_block:
            fields[field] = page_block[field]
    if not fields:
        return 0
    return upsert_locale_fields(CMS_SITE_PAGE, page.pk, locale, fields)


def _section_fields_from_block(block: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for key in SECTION_FIELD_KEYS:
        if key in block:
            fields[key] = block[key]
    extra = block.get('extra')
    if isinstance(extra, dict):
        fields.update(extra)
    return fields


def _item_fields_from_block(block: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for key in ('title', 'subtitle', 'body', 'badge'):
        if key in block:
            fields[key] = block[key]
    extra = block.get('extra')
    if isinstance(extra, dict):
        fields.update(extra)
    return fields


def import_page_locale(
    page_type: str,
    locale: str,
    *,
    pack_name: str,
    path: Path | None = None,
) -> int:
    """Load page/section translations from JSON packs into cms_locale_strings (not Python)."""
    file_path = path or _locale_file(locale, pack_name)
    if not file_path.is_file():
        return 0
    payload = json.loads(file_path.read_text(encoding='utf-8'))
    page = SitePage.objects.filter(page_type=page_type).first()
    if page is None:
        return 0

    updated = _apply_page_block(page, locale, payload.get('page') or {})

    for section_key, section_block in (payload.get('sections') or {}).items():
        section = PageSection.objects.filter(page=page, key=section_key).first()
        if section is None:
            continue
        fields = _section_fields_from_block(section_block)
        if fields:
            updated += upsert_locale_fields(CMS_PAGE_SECTION, section.pk, locale, fields)
        for sort_order, item_block in (section_block.get('items') or {}).items():
            item = SectionItem.objects.filter(section=section, sort_order=int(sort_order)).first()
            if item is None:
                continue
            item_fields = _item_fields_from_block(item_block)
            if item_fields:
                updated += upsert_locale_fields(CMS_SECTION_ITEM, item.pk, locale, item_fields)

    return updated


def import_topbar_locale(locale: str, *, path: Path | None = None) -> int:
    file_path = path or _locale_file(locale, 'topbar')
    if not file_path.is_file():
        return 0
    payload = json.loads(file_path.read_text(encoding='utf-8'))
    page = SitePage.objects.filter(page_type=SitePage.TYPE_TOPBAR).first()
    if page is None:
        return 0

    updated = _apply_page_block(page, locale, payload.get('page') or {})

    for menu_key, menu_block in (payload.get('menus') or {}).items():
        menu = NavMenu.objects.filter(page=page, key=menu_key).first()
        if menu is None:
            continue
        fields: dict[str, Any] = dict(menu_block.get('extra') or {})
        if menu_block.get('label'):
            fields['label'] = menu_block['label']
        if fields:
            updated += upsert_locale_fields(CMS_NAV_MENU, menu.pk, locale, fields)

    for slug, item_block in (payload.get('nav_items') or {}).items():
        item = NavItem.objects.filter(menu__page=page, slug=slug).first()
        if item is None:
            continue
        fields = {}
        if item_block.get('label'):
            fields['label'] = item_block['label']
        if item_block.get('description'):
            fields['description'] = item_block['description']
        fields.update(item_block.get('extra') or {})
        if fields:
            updated += upsert_locale_fields(CMS_NAV_ITEM, item.pk, locale, fields)

    return updated


def import_catalog_labels(locale: str, *, path: Path | None = None) -> int:
    """Import shared catalog/nav display names into LocaleString rows."""
    from django.utils.text import slugify

    file_path = path or _locale_file(locale, 'catalog_labels')
    if not file_path.is_file():
        return 0
    payload = json.loads(file_path.read_text(encoding='utf-8'))
    labels = payload.get('labels') or {}
    descriptions = payload.get('descriptions') or {}
    updated = 0
    for english, arabic in labels.items():
        if not english or not arabic:
            continue
        object_id = slugify(str(english))
        if not object_id:
            continue
        updated += upsert_locale_fields(OBJECT_TYPE_CATALOG_NAME, object_id, locale, {'label': arabic})
    for english, arabic in descriptions.items():
        if not english or not arabic:
            continue
        object_id = slugify(str(english))
        if not object_id:
            continue
        updated += upsert_locale_fields(
            OBJECT_TYPE_CATALOG_NAME,
            object_id,
            locale,
            {'description': arabic},
        )
    return updated


@transaction.atomic
def import_locale_pack(locale: str) -> dict[str, int]:
    return {
        'topbar': import_topbar_locale(locale),
        'homepage': import_page_locale(SitePage.TYPE_HOMEPAGE, locale, pack_name='homepage'),
        'footer': import_page_locale(SitePage.TYPE_FOOTER, locale, pack_name='footer'),
        'auth': import_page_locale(SitePage.TYPE_AUTH, locale, pack_name='auth'),
        'catalog_labels': import_catalog_labels(locale),
    }
