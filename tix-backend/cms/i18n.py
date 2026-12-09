"""CMS/catalog i18n — runtime reads LocaleString only (no machine translation here).

Resolution order for a field:
  1. LocaleString (object_type, object_id, field_name, locale)
  2. Legacy extra.i18n.<locale>.<field> on the CMS row
  3. Shared catalog.name map (slugify of English text)
  4. English fallback from the source row

Locale comes from LocaleMiddleware (?lang= / ?locale=, else site default).
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import Any

from django.utils.text import slugify

from cms.locale import DEFAULT_LOCALE, LOCALE_ARABIC, text_direction
from cms.models import LocaleString
from cms.section_tabs import align_localized_section_tabs

OBJECT_TYPE_CATALOG_NAME = 'catalog.name'
CMS_SITE_PAGE = 'cms.site_page'
CMS_NAV_MENU = 'cms.nav_menu'
CMS_NAV_ITEM = 'cms.nav_item'
CMS_PAGE_SECTION = 'cms.page_section'
CMS_SECTION_ITEM = 'cms.section_item'

CMS_TEXT_FIELDS = frozenset(
    {
        'label',
        'title',
        'heading',
        'subheading',
        'body',
        'description',
        'cta_label',
        'subtitle',
        'badge',
    }
)

PAGE_EXTRA_FIELDS = frozenset(
    {
        'utility_tagline',
        'search_placeholder',
        'brand_name',
        'offices_line',
        'whatsapp_label',
        'trust_line',
        'copyright_name',
        'locale_label',
        'currency_label',
    }
)

SECTION_EXTRA_FIELDS = frozenset({'search_placeholder', 'trust_line', 'whatsapp_label', 'accordion_label'})

# Stored in extra.i18n but rendered on parent text fields — do not copy onto extra output.
_I18N_STRUCTURAL_KEYS = frozenset(
    {
        'heading',
        'subheading',
        'body',
        'cta_label',
        'title',
        'subtitle',
        'label',
        'description',
        'badge',
        'seo_title',
        'seo_description',
    }
)

TranslationKey = tuple[str, str, str]
TranslationMap = dict[TranslationKey, str]

CATALOG_ENTITY_OBJECT_TYPES = {
    'tournament': 'api.tournament',
    'event': 'api.event',
    'category': 'api.category',
    'performer': 'api.performer',
    'team': 'api.performer',
    'artist': 'api.performer',
    'venue': 'api.venue',
}


def catalog_object_type_for_kind(kind: str | None) -> str | None:
    return CATALOG_ENTITY_OBJECT_TYPES.get(str(kind or ''))


CATALOG_ENTITY_LABEL_FIELDS = ('label', 'match_name', 'name')
_VS_SPLIT = re.compile(r'\s+vs\s+', re.IGNORECASE)

# Structural grammar only — not content. Add a locale here to support a third language.
TICKET_LABEL_FORMATS: dict[str, dict[str, str]] = {
    LOCALE_ARABIC: {
        'vs': 'تذاكر {home} ضد {away}',
        'single': 'تذاكر {name}',
    },
}


def _strip_tickets_suffix(text: str) -> tuple[str, bool]:
    cleaned = (text or '').strip()
    if cleaned.endswith(' Tickets'):
        return cleaned[: -len(' Tickets')].strip(), True
    return cleaned, False


def format_vs_ticket_label(locale: str, home: str, away: str) -> str:
    template = TICKET_LABEL_FORMATS.get(locale, {}).get('vs')
    if template:
        return template.format(home=home, away=away)
    return f'{home} vs {away} Tickets'


def format_single_ticket_label(locale: str, name: str) -> str:
    if not name:
        return name
    template = TICKET_LABEL_FORMATS.get(locale, {}).get('single')
    if template:
        if name.startswith('تذاكر'):
            return name
        return template.format(name=name)
    return f'{name} Tickets'


def compose_vs_tickets_label(
    label: str,
    catalog_name_map: dict[str, str],
    *,
    locale: str,
) -> str | None:
    """Build match ticket labels from catalog.name rows (English leftover if a team is untranslated)."""
    core, _had_tickets = _strip_tickets_suffix(label)
    if not core or ' vs ' not in core.lower():
        return None
    parts = _VS_SPLIT.split(core, maxsplit=1)
    if len(parts) != 2:
        return None
    home, away = parts[0].strip(), parts[1].strip()
    if not home or not away:
        return None
    home_loc = resolve_catalog_name(home, catalog_name_map) or home
    away_loc = resolve_catalog_name(away, catalog_name_map) or away
    return format_vs_ticket_label(locale, home_loc, away_loc)


def localize_display_label(label: str, locale: str, catalog_name_map: dict[str, str]) -> str:
    """Compose vs/single ticket labels from the catalog.name map only (no machine translation)."""
    cleaned = (label or '').strip()
    if not cleaned or locale == DEFAULT_LOCALE:
        return cleaned
    if locale == LOCALE_ARABIC:
        from cms.public_arabic_audit import is_bracket_slot
        if is_bracket_slot(cleaned):
            return cleaned
        from cms.arabic_display import display_seed
        from cms.management.commands.import_legacy_arabic import normalize_copy
        bundled = display_seed().get(cleaned) or display_seed().get(normalize_copy(cleaned))
        if bundled:
            stored = resolve_catalog_name(cleaned, catalog_name_map)
            return stored if stored and re.search(r'[\u0600-\u06ff]', stored) else bundled
    if locale == LOCALE_ARABIC and '\n' in cleaned:
        return ''.join(part if not part.strip() else localize_display_label(part, locale, catalog_name_map)
                       for part in re.split(r'(\n+)', cleaned))
    if locale == LOCALE_ARABIC and cleaned.startswith('- '):
        return '- ' + localize_display_label(cleaned[2:], locale, catalog_name_map)
    if locale == LOCALE_ARABIC:
        from cms.arabic_templates import translate_prepared_template
        prepared = translate_prepared_template(cleaned, lambda part: localize_display_label(part, locale, catalog_name_map))
        if prepared is not None:
            return prepared
    if len(cleaned) > 300:
        return cleaned
    if locale == LOCALE_ARABIC:
        from cms.arabic_display import localize_mixed_names
        cleaned = localize_mixed_names(cleaned, catalog_name_map)
    composed = compose_vs_tickets_label(cleaned, catalog_name_map, locale=locale)
    if composed:
        return composed
    if locale == LOCALE_ARABIC and ' | ' in cleaned:
        return ' | '.join(localize_display_label(part, locale, catalog_name_map) for part in cleaned.split(' | '))
    if locale == LOCALE_ARABIC and ', ' in cleaned:
        parts = cleaned.split(', ')
        localized = [localize_display_label(part, locale, catalog_name_map) for part in parts]
        if localized != parts:
            return '، '.join(localized)
    core, had_tickets = _strip_tickets_suffix(cleaned)
    resolved = resolve_catalog_name(core, catalog_name_map) or resolve_catalog_name(cleaned, catalog_name_map)
    if not resolved:
        if locale == LOCALE_ARABIC:
            from cms.arabic_display import arabic_display
            return arabic_display(cleaned)
        return cleaned
    if had_tickets:
        return format_single_ticket_label(locale, resolved)
    return resolved


def localized_catalog_label(
    label: str,
    locale: str,
    *,
    entity_type: str | None,
    entity_id: str | None,
    translations: TranslationMap | None,
    catalog_name_map: dict[str, str] | None,
    event: Any | None = None,
) -> str:
    if locale == DEFAULT_LOCALE or not label:
        return label
    object_type = CATALOG_ENTITY_OBJECT_TYPES.get(str(entity_type or ''))
    if translations and object_type and entity_id:
        oid = str(entity_id)
        for field in CATALOG_ENTITY_LABEL_FIELDS:
            hit = translations.get((object_type, oid, field))
            if isinstance(hit, str) and hit.strip():
                if field == 'label' or hit.endswith(' Tickets'):
                    return hit
                if str(entity_type or '') == 'event':
                    return format_single_ticket_label(locale, hit) if locale in TICKET_LABEL_FORMATS else (
                        hit if hit.endswith(' Tickets') else f'{hit} Tickets'
                    )
                return hit
    name_map = catalog_name_map if catalog_name_map is not None else {}
    if str(entity_type or '') == 'event' and event is not None:
        home = (getattr(event, 'team_name_a', None) or '').strip()
        away = (getattr(event, 'team_name_b', None) or '').strip()
        if home and away:
            composed = compose_vs_tickets_label(
                f'{home} vs {away} Tickets',
                name_map,
                locale=locale,
            )
            if composed:
                return composed
    return localize_display_label(label, locale, name_map)


def catalog_name_slugs(text: str) -> list[str]:
    cleaned = (text or '').strip()
    if not cleaned:
        return []
    slugs = [slugify(cleaned)]
    if cleaned.endswith(' Tickets'):
        base = cleaned[: -len(' Tickets')].strip()
        if base:
            alt = slugify(base)
            if alt not in slugs:
                slugs.append(alt)
    return [slug for slug in slugs if slug]


def resolve_catalog_name(text: str, name_map: dict[str, str]) -> str | None:
    for slug in catalog_name_slugs(text):
        hit = name_map.get(slug)
        if isinstance(hit, str) and hit.strip():
            return hit
    return None


def fetch_catalog_name_map(locale: str, *, field_name: str = 'label') -> dict[str, str]:
    if locale == DEFAULT_LOCALE:
        return {}
    from cms.catalog_name_cache import catalog_name_map
    return catalog_name_map(locale, field_name)


def locale_block(extra: dict[str, Any] | None, locale: str) -> dict[str, Any]:
    if not extra:
        return {}
    block = (extra.get('i18n') or {}).get(locale)
    return block if isinstance(block, dict) else {}


def public_extra(extra: dict[str, Any] | None) -> dict[str, Any]:
    """Drop internal translation storage so APIs never leak extra.i18n."""
    if not extra:
        return {}
    result = dict(extra)
    result.pop('i18n', None)
    return result


def strip_i18n_from_tree(node: Any) -> None:
    if isinstance(node, dict):
        extra = node.get('extra')
        if isinstance(extra, dict):
            node['extra'] = public_extra(extra)
        for value in node.values():
            strip_i18n_from_tree(value)
    elif isinstance(node, list):
        for item in node:
            strip_i18n_from_tree(item)


def localized_field(
    base: str,
    locale: str,
    *,
    extra: dict[str, Any] | None = None,
    field: str,
    translations: TranslationMap | None = None,
    object_type: str | None = None,
    object_id: str | None = None,
    catalog_name_map: dict[str, str] | None = None,
) -> str:
    if locale == DEFAULT_LOCALE:
        return base
    if translations and translations.get(('__approved__', 'ar', 'scope')) and object_type and object_type.startswith('cms.') and field in (CMS_TEXT_FIELDS | {'seo_title','seo_description'}):
        # Published editorial fields are independent of subsequent English/draft edits.
        # Catalogue names, IDs, prices and links continue through their existing paths.
        return translations.get((object_type,str(object_id),field),'')
    if translations and object_type and object_id:
        from cms.bilingual import cleared_fields
        if field in cleared_fields(translations, object_type, object_id):
            return ''
        hit = translations.get((object_type, str(object_id), field))
        if isinstance(hit, str) and hit.strip():
            return hit
    if not base:
        return base
    override = locale_block(extra, locale).get(field)
    if isinstance(override, str) and override.strip():
        return override
    if catalog_name_map is not None:
        return localize_display_label(base, locale, catalog_name_map)
    if locale == LOCALE_ARABIC:
        from cms.arabic_display import arabic_display
        return arabic_display(base)
    return base


def merge_localized_extra(
    extra: dict[str, Any],
    locale: str,
    keys: frozenset[str],
    *,
    translations: TranslationMap | None = None,
    object_type: str | None = None,
    object_id: str | None = None,
) -> dict[str, Any]:
    if locale == DEFAULT_LOCALE or not extra:
        return public_extra(extra)
    result = dict(extra)
    result.pop('i18n', None)
    if translations and object_type and object_id:
        oid = str(object_id)
        for key in keys:
            hit = translations.get((object_type, oid, key))
            if isinstance(hit, str) and hit.strip():
                if hit.startswith('[') or hit.startswith('{'):
                    try:
                        result[key] = json.loads(hit)
                        continue
                    except json.JSONDecodeError:
                        pass
                result[key] = hit
    block = locale_block(extra, locale)
    for key in keys:
        if key in block and not (translations or {}).get((object_type, str(object_id), key)):
            result[key] = block[key]
    for key, value in block.items():
        if key in _I18N_STRUCTURAL_KEYS:
            continue
        if key in ('mega_column_labels', 'tabs') or key not in result:
            result[key] = value
    mega_labels = block.get('mega_column_labels')
    if isinstance(mega_labels, dict):
        result['mega_column_labels'] = mega_labels
    tabs = block.get('tabs')
    if isinstance(tabs, list):
        result['tabs'] = tabs
    from cms.bilingual import apply_display_extra, decode_extra, EXTRA_TRANSLATION
    overrides = (translations or {}).get((object_type, str(object_id), EXTRA_TRANSLATION))
    return apply_display_extra(result, decode_extra(overrides))


def fetch_translation_map(
    object_type: str,
    object_ids: list[str],
    locale: str,
) -> TranslationMap:
    if locale == DEFAULT_LOCALE or not object_ids:
        return {}
    unique_ids = sorted({str(value) for value in object_ids if value})
    if not unique_ids:
        return {}
    rows = LocaleString.objects.filter(
        object_type=object_type,
        object_id__in=unique_ids,
        locale=locale,
    ).values_list('object_type', 'object_id', 'field_name', 'value')
    return {(otype, oid, field): value for otype, oid, field, value in rows}


def fetch_translation_maps(
    specs: dict[str, list[str]],
    locale: str,
) -> TranslationMap:
    merged: TranslationMap = {}
    for object_type, object_ids in specs.items():
        merged.update(fetch_translation_map(object_type, object_ids, locale))
    return merged


def apply_catalog_node_translations(nodes: list[dict[str, Any]], locale: str) -> list[dict[str, Any]]:
    if locale == DEFAULT_LOCALE or not nodes:
        return nodes

    specs: dict[str, list[str]] = defaultdict(list)

    def collect(ns: list[dict[str, Any]]) -> None:
        for node in ns:
            extra = node.get('extra') or {}
            if extra.get('source') == 'catalog':
                entity_type = extra.get('entity_type')
                entity_id = extra.get('entity_id')
                object_type = CATALOG_ENTITY_OBJECT_TYPES.get(str(entity_type or ''))
                if object_type and entity_id:
                    specs[object_type].append(str(entity_id))
            children = node.get('children')
            if isinstance(children, list):
                collect(children)

    collect(nodes)
    translations = fetch_translation_maps(specs, locale)
    catalog_names = fetch_catalog_name_map(locale)
    description_names = fetch_catalog_name_map(locale, field_name='description')
    events_by_id: dict[str, Any] = {}
    event_ids = specs.get('api.event') or []
    if event_ids:
        from api.models import Event

        events_by_id = {row.event_id: row for row in Event.objects.filter(event_id__in=event_ids)}

    def apply(ns: list[dict[str, Any]]) -> list[dict[str, Any]]:
        updated: list[dict[str, Any]] = []
        for node in ns:
            row = dict(node)
            extra = row.get('extra') or {}
            if extra.get('source') == 'catalog':
                entity_type = extra.get('entity_type')
                entity_id = extra.get('entity_id')
                object_type = CATALOG_ENTITY_OBJECT_TYPES.get(str(entity_type or ''))
                if object_type and entity_id:
                    event = events_by_id.get(str(entity_id)) if str(entity_type or '') == 'event' else None
                    row['label'] = localized_catalog_label(
                        row.get('label') or '',
                        locale,
                        entity_type=str(entity_type or ''),
                        entity_id=str(entity_id),
                        translations=translations,
                        catalog_name_map=catalog_names,
                        event=event,
                    )
                    row['description'] = localized_field(
                        row.get('description') or '',
                        locale,
                        field='description',
                        translations=translations,
                        object_type=object_type,
                        object_id=str(entity_id),
                        catalog_name_map=description_names,
                    )
            children = row.get('children')
            if isinstance(children, list):
                row['children'] = apply(children)
            updated.append(row)
        return updated

    return apply(nodes)


def _append_id(specs: dict[str, list[str]], object_type: str, raw_id: Any) -> None:
    if raw_id is None:
        return
    specs[object_type].append(str(raw_id))


def _walk_nav_items(items: list[dict[str, Any]], specs: dict[str, list[str]]) -> None:
    for item in items:
        _append_id(specs, CMS_NAV_ITEM, item.get('id'))
        extra = item.get('extra') or {}
        if extra.get('source') == 'catalog':
            entity_type = extra.get('entity_type')
            entity_id = extra.get('entity_id')
            object_type = CATALOG_ENTITY_OBJECT_TYPES.get(str(entity_type or ''))
            if object_type and entity_id:
                _append_id(specs, object_type, entity_id)
        children = item.get('children')
        if isinstance(children, list):
            _walk_nav_items(children, specs)


def collect_catalog_translation_specs_from_menus(menus: list[dict[str, Any]]) -> dict[str, list[str]]:
    specs: dict[str, list[str]] = defaultdict(list)

    def walk(items: list[dict[str, Any]]) -> None:
        for node in items:
            extra = node.get('extra') or {}
            if extra.get('source') == 'catalog':
                entity_type = extra.get('entity_type')
                entity_id = extra.get('entity_id')
                object_type = CATALOG_ENTITY_OBJECT_TYPES.get(str(entity_type or ''))
                if object_type and entity_id:
                    _append_id(specs, object_type, entity_id)
            children = node.get('children')
            if isinstance(children, list):
                walk(children)

    for menu in menus:
        walk(menu.get('items') or [])
    return specs


def collect_cms_translation_specs(payload: dict[str, Any]) -> dict[str, list[str]]:
    specs: dict[str, list[str]] = defaultdict(list)
    _append_id(specs, CMS_SITE_PAGE, payload.get('id'))
    entities = payload.get('entities')
    directory_rows = list(entities) if isinstance(entities, list) else []
    if isinstance(payload.get('entity'), dict):
        directory_rows.append(payload['entity'])
    for row in directory_rows:
        if not isinstance(row, dict):
            continue
        object_type = catalog_object_type_for_kind(row.get('kind') or row.get('entity_kind'))
        if object_type:
            _append_id(specs, object_type, row.get('catalog_id') or row.get('id'))
    menus = payload.get('menus')
    if isinstance(menus, list):
        for menu in menus:
            _append_id(specs, CMS_NAV_MENU, menu.get('id'))
            _walk_nav_items(menu.get('items') or [], specs)
    sections = payload.get('sections')
    if isinstance(sections, list):
        for section in sections:
            _append_id(specs, CMS_PAGE_SECTION, section.get('id'))
            for item in section.get('items') or []:
                _append_id(specs, CMS_SECTION_ITEM, item.get('id'))
    auth_modals = payload.get('auth_modals')
    if isinstance(auth_modals, dict):
        for section in auth_modals.values():
            _append_id(specs, CMS_PAGE_SECTION, section.get('id'))
            for item in section.get('items') or []:
                _append_id(specs, CMS_SECTION_ITEM, item.get('id'))
    return specs


def localize_nav_node(
    node: dict[str, Any],
    locale: str,
    *,
    cms_translations: TranslationMap | None = None,
    catalog_name_map: dict[str, str] | None = None,
    description_name_map: dict[str, str] | None = None,
    events_by_id: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if locale == DEFAULT_LOCALE:
        return node
    extra = node.get('extra') or {}
    node_id = node.get('id')
    localized = dict(node)
    is_catalog = extra.get('source') == 'catalog'
    entity_type = extra.get('entity_type')
    entity_id = extra.get('entity_id')
    for field in CMS_TEXT_FIELDS:
        value = localized.get(field)
        if not isinstance(value, str):
            continue
        if is_catalog and field == 'label':
            event = None
            if events_by_id and str(entity_type or '') == 'event' and entity_id is not None:
                event = events_by_id.get(str(entity_id))
            localized[field] = localized_catalog_label(
                value,
                locale,
                entity_type=str(entity_type or ''),
                entity_id=str(entity_id) if entity_id is not None else None,
                translations=cms_translations,
                catalog_name_map=catalog_name_map,
                event=event,
            )
            continue
        name_map = description_name_map if field == 'description' else catalog_name_map
        object_type = CMS_NAV_ITEM
        object_id = node_id
        if is_catalog:
            mapped = CATALOG_ENTITY_OBJECT_TYPES.get(str(entity_type or ''))
            if mapped and entity_id is not None:
                object_type = mapped
                object_id = entity_id
        localized[field] = localized_field(
            value,
            locale,
            extra=extra,
            field=field,
            translations=cms_translations,
            object_type=object_type,
            object_id=str(object_id) if object_id is not None else None,
            catalog_name_map=name_map,
        )
    localized['extra'] = merge_localized_extra(
        extra,
        locale,
        frozenset(),
        translations=cms_translations,
        object_type=CMS_NAV_ITEM if not is_catalog else CATALOG_ENTITY_OBJECT_TYPES.get(str(entity_type or '')),
        object_id=node_id if not is_catalog else entity_id,
    )
    children = localized.get('children')
    if isinstance(children, list):
        localized['children'] = [
            localize_nav_node(
                child,
                locale,
                cms_translations=cms_translations,
                catalog_name_map=catalog_name_map,
                description_name_map=description_name_map,
                events_by_id=events_by_id,
            )
            for child in children
        ]
    return localized


def localize_section(
    section: dict[str, Any],
    locale: str,
    *,
    cms_translations: TranslationMap | None = None,
    catalog_name_map: dict[str, str] | None = None,
    description_name_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    if locale == DEFAULT_LOCALE:
        strip_i18n_from_tree(section)
        return section
    extra = section.get('extra') or {}
    section_id = section.get('id')
    localized = dict(section)
    for field in CMS_TEXT_FIELDS:
        value = localized.get(field)
        if isinstance(value, str):
            name_map = description_name_map if field == 'description' else catalog_name_map
            localized[field] = localized_field(
                value,
                locale,
                extra=extra,
                field=field,
                translations=cms_translations,
                object_type=CMS_PAGE_SECTION,
                object_id=str(section_id) if section_id is not None else None,
                catalog_name_map=name_map,
            )
    localized['extra'] = merge_localized_extra(
        extra,
        locale,
        SECTION_EXTRA_FIELDS,
        translations=cms_translations,
        object_type=CMS_PAGE_SECTION,
        object_id=section_id,
    )
    items = localized.get('items')
    if isinstance(items, list):
        localized['items'] = [
            localize_section_item(
                item,
                locale,
                cms_translations=cms_translations,
                catalog_name_map=catalog_name_map,
                description_name_map=description_name_map,
            )
            for item in items
        ]
    children = localized.get('children')
    if isinstance(children, list) and children:
        localized['children'] = apply_catalog_node_translations(children, locale)
    localized = align_localized_section_tabs(section, localized)
    return localized


def localize_section_item(
    item: dict[str, Any],
    locale: str,
    *,
    cms_translations: TranslationMap | None = None,
    catalog_name_map: dict[str, str] | None = None,
    description_name_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    if locale == DEFAULT_LOCALE:
        return item
    extra = item.get('extra') or {}
    if extra.get('source') == 'catalog':
        entity_type = str(extra.get('entity_type') or '')
        entity_id = str(extra.get('entity_id') or '')
        object_type = CATALOG_ENTITY_OBJECT_TYPES.get(entity_type)
        if object_type and entity_id:
            localized = dict(item)
            for field in ('title', 'subtitle', 'body'):
                value = localized.get(field)
                if isinstance(value, str) and value:
                    localized[field] = localized_field(
                        value,
                        locale,
                        extra=extra,
                        field=field,
                        translations=cms_translations,
                        object_type=object_type,
                        object_id=entity_id,
                        catalog_name_map=catalog_name_map,
                    )
            localized['extra'] = merge_localized_extra(
                extra,
                locale,
                frozenset(extra.keys()),
                translations=cms_translations,
                object_type=object_type,
                object_id=entity_id,
            )
            return localized
    item_id = item.get('id')
    localized = dict(item)
    for field in CMS_TEXT_FIELDS:
        value = localized.get(field)
        if isinstance(value, str):
            name_map = description_name_map if field == 'description' else catalog_name_map
            localized[field] = localized_field(
                value,
                locale,
                extra=extra,
                field=field,
                translations=cms_translations,
                object_type=CMS_SECTION_ITEM,
                object_id=str(item_id) if item_id is not None else None,
                catalog_name_map=name_map,
            )
    localized['extra'] = merge_localized_extra(
        extra,
        locale,
        frozenset(extra.keys()),
        translations=cms_translations,
        object_type=CMS_SECTION_ITEM,
        object_id=item_id,
    )
    return localized


def localize_page_payload(payload: dict[str, Any], locale: str, *, review_locale: bool = False) -> dict[str, Any]:
    payload = dict(payload)
    payload['locale'] = locale
    payload['direction'] = text_direction(locale)
    if locale == DEFAULT_LOCALE:
        strip_i18n_from_tree(payload)
        return payload

    page_id = payload.get('id')
    cms_specs = collect_cms_translation_specs(payload)
    cms_translations = fetch_translation_maps(cms_specs, locale)
    if locale == LOCALE_ARABIC and page_id and not review_locale:
        from cms.models import PageLocaleRelease
        from cms.arabic_articles import FIELD as ARTICLE_FIELD
        cms_translations.pop((CMS_SITE_PAGE, str(page_id), ARTICLE_FIELD), None)
        release=PageLocaleRelease.objects.filter(page_id=page_id,locale='ar',status__in=['published','stale']).only('payload').first()
        approved=(release.payload or {}).get('_approved_fields') if release else None
        if isinstance(approved,list):
            cms_translations.update({(row['object_type'],str(row['object_id']),row['field']):row['value'] for row in approved})
            cms_translations[('__approved__','ar','scope')]=True
    menus_for_catalog = payload.get('menus')
    catalog_specs: dict[str, list[str]] = {}
    if isinstance(menus_for_catalog, list):
        catalog_specs = collect_catalog_translation_specs_from_menus(menus_for_catalog)
        cms_translations.update(fetch_translation_maps(catalog_specs, locale))
    events_by_id: dict[str, Any] = {}
    event_ids = catalog_specs.get('api.event') or []
    if event_ids:
        from api.models import Event

        events_by_id = {row.event_id: row for row in Event.objects.filter(event_id__in=event_ids)}
    page_extra = payload.get('extra') or {}
    catalog_name_map = fetch_catalog_name_map(locale)
    description_name_map = fetch_catalog_name_map(locale, field_name='description')
    for field in ('title',):
        value = payload.get(field)
        if isinstance(value, str):
            payload[field] = localized_field(
                value,
                locale,
                extra=page_extra,
                field=field,
                translations=cms_translations,
                object_type=CMS_SITE_PAGE,
                object_id=str(page_id) if page_id is not None else None,
            )
    seo = payload.get('seo')
    if isinstance(seo, dict):
        payload['seo'] = {
            **seo,
            'title': localized_field(
                seo.get('title') or '',
                locale,
                extra=page_extra,
                field='seo_title',
                translations=cms_translations,
                object_type=CMS_SITE_PAGE,
                object_id=str(page_id) if page_id is not None else None,
            ),
            'description': localized_field(
                seo.get('description') or '',
                locale,
                extra=page_extra,
                field='seo_description',
                translations=cms_translations,
                object_type=CMS_SITE_PAGE,
                object_id=str(page_id) if page_id is not None else None,
            ),
        }
    payload['extra'] = merge_localized_extra(
        page_extra,
        locale,
        PAGE_EXTRA_FIELDS,
        translations=cms_translations,
        object_type=CMS_SITE_PAGE,
        object_id=page_id,
    )
    menus = payload.get('menus')
    if isinstance(menus, list):
        payload['menus'] = [
            {
                **menu,
                'extra': merge_localized_extra(menu.get('extra') or {}, locale, frozenset(),
                    translations=cms_translations, object_type=CMS_NAV_MENU, object_id=str(menu.get('id'))),
                'label': localized_field(
                    menu.get('label') or '',
                    locale,
                    extra=menu.get('extra'),
                    field='label',
                    translations=cms_translations,
                    object_type=CMS_NAV_MENU,
                    object_id=str(menu.get('id')) if menu.get('id') is not None else None,
                ),
                'items': [
                    localize_nav_node(
                        item,
                        locale,
                        cms_translations=cms_translations,
                        catalog_name_map=catalog_name_map,
                        description_name_map=description_name_map,
                        events_by_id=events_by_id,
                    )
                    for item in menu.get('items', [])
                ],
            }
            for menu in menus
        ]
    sections = payload.get('sections')
    if isinstance(sections, list):
        payload['sections'] = [
            localize_section(
                section,
                locale,
                cms_translations=cms_translations,
                catalog_name_map=catalog_name_map,
                description_name_map=description_name_map,
            )
            for section in sections
        ]
    search = payload.get('search')
    if isinstance(search, dict):
        hero = next((row for row in payload.get('sections') or [] if row.get('key') == 'hero'), None)
        hero_extra = (hero or {}).get('extra') or {}
        placeholder = hero_extra.get('search_placeholder') or localized_field(
            search.get('placeholder') or '',
            locale,
            extra=page_extra,
            field='search_placeholder',
            translations=cms_translations,
            object_type=CMS_SITE_PAGE,
            object_id=str(page_id) if page_id is not None else None,
        )
        payload['search'] = {
            **search,
            'placeholder': placeholder,
        }
    auth_modals = payload.get('auth_modals')
    if isinstance(auth_modals, dict):
        payload['auth_modals'] = {
            key: localize_section(
                section,
                locale,
                cms_translations=cms_translations,
                catalog_name_map=catalog_name_map,
                description_name_map=description_name_map,
            )
            for key, section in auth_modals.items()
        }
    _localize_page_catalog_attachments(
        payload,
        locale,
        cms_translations=cms_translations,
        catalog_name_map=catalog_name_map,
        description_name_map=description_name_map,
    )
    if locale == LOCALE_ARABIC:
        from cms.arabic_articles import apply_article, article_for
        payload = apply_article(payload, article_for(page_id, cms_translations))
    strip_i18n_from_tree(payload)
    return payload


def _localize_page_catalog_attachments(
    payload: dict[str, Any],
    locale: str,
    *,
    cms_translations: TranslationMap | None = None,
    catalog_name_map: dict[str, str] | None = None,
    description_name_map: dict[str, str] | None = None,
) -> None:
    if locale == DEFAULT_LOCALE:
        return
    event_rows = payload.get('events')
    if isinstance(event_rows, list) and event_rows:
        payload['events'] = [
            localize_section_item(
                row,
                locale,
                cms_translations=cms_translations,
                catalog_name_map=catalog_name_map,
                description_name_map=description_name_map,
            )
            if isinstance(row, dict)
            else row
            for row in event_rows
        ]

    entities = payload.get('entities')
    if isinstance(entities, list) and entities:
        payload['entities'] = [
            _localize_directory_entity_row(
                row,
                locale,
                cms_translations=cms_translations,
                catalog_name_map=catalog_name_map,
            )
            if isinstance(row, dict)
            else row
            for row in entities
        ]

    entity = payload.get('entity')
    if isinstance(entity, dict):
        payload['entity'] = _localize_directory_entity_row(
            entity,
            locale,
            cms_translations=cms_translations,
            catalog_name_map=catalog_name_map,
            title_fields=('title', 'subtitle'),
        )

    breadcrumbs = payload.get('breadcrumbs')
    if isinstance(breadcrumbs, list) and catalog_name_map is not None:
        localized_crumbs: list[Any] = []
        for crumb in breadcrumbs:
            if not isinstance(crumb, dict):
                localized_crumbs.append(crumb)
                continue
            label = crumb.get('label')
            if isinstance(label, str) and label:
                localized_crumbs.append(
                    {
                        **crumb,
                        'label': localize_display_label(label, locale, catalog_name_map),
                    }
                )
            else:
                localized_crumbs.append(crumb)
        payload['breadcrumbs'] = localized_crumbs


def _localize_directory_entity_row(
    row: dict[str, Any],
    locale: str,
    *,
    cms_translations: TranslationMap | None = None,
    catalog_name_map: dict[str, str] | None = None,
    title_fields: tuple[str, ...] = ('title', 'subtitle'),
) -> dict[str, Any]:
    if locale == DEFAULT_LOCALE:
        return row
    kind = str(row.get('kind') or row.get('entity_kind') or '')
    entity_id = str(row.get('catalog_id') or row.get('id') or '')
    object_type = catalog_object_type_for_kind(kind)
    if not object_type or not entity_id:
        return row
    localized = dict(row)
    for field in title_fields:
        value = localized.get(field)
        if isinstance(value, str) and value:
            translation_field = field
            if field == 'title':
                translation_field = next(
                    (key for key in CATALOG_ENTITY_LABEL_FIELDS
                     if (cms_translations or {}).get((object_type, entity_id, key))),
                    'label',
                )
            localized[field] = localized_field(
                value,
                locale,
                field=translation_field,
                translations=cms_translations,
                object_type=object_type,
                object_id=entity_id,
                catalog_name_map=catalog_name_map,
            )
    return localized


def localize_mapping(
    data: dict[str, Any],
    locale: str,
    fields: tuple[str, ...],
    *,
    translations: TranslationMap | None = None,
    object_type: str | None = None,
    object_id: str | None = None,
    catalog_name_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    if locale == DEFAULT_LOCALE:
        return data
    localized = dict(data)
    if catalog_name_map is None:
        catalog_name_map = fetch_catalog_name_map(locale)
    if object_id is None:
        object_id = str(
            localized.get('event_id')
            or localized.get('tournament_id')
            or localized.get('venue_id')
            or localized.get('performer_id')
            or localized.get('id')
            or ''
        )
    for field in fields:
        value = localized.get(field)
        if isinstance(value, str) and value:
            localized[field] = localized_field(
                value,
                locale,
                field=field,
                translations=translations,
                object_type=object_type,
                object_id=object_id or None,
                catalog_name_map=catalog_name_map,
            )
    return localized


def localize_search_hit(
    hit: dict[str, Any],
    locale: str,
    translations: TranslationMap,
    *,
    catalog_name_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    entity_type = hit.get('type')
    object_type = CATALOG_ENTITY_OBJECT_TYPES.get(str(entity_type or ''))
    if not object_type:
        return hit
    object_id = str(hit.get('id') or '')
    return localize_mapping(
        hit,
        locale,
        ('title', 'subtitle', 'badge', 'label'),
        translations=translations,
        object_type=object_type,
        object_id=object_id,
        catalog_name_map=catalog_name_map,
    )
