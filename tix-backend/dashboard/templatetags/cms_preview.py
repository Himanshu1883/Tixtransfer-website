from __future__ import annotations

from urllib.parse import urljoin

from django import template
from django.conf import settings
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

_ALLOWED_HEADING_TAGS = frozenset({'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'div'})


BRAND_STORY_MOSAIC_SLOTS = (
    ('football_field', 'Footballer on the pitch', 'hp-preview__brand-tile--field'),
    ('football_hero', 'Stadium from above', 'hp-preview__brand-tile--hero'),
    ('concert', 'Concert audience', 'hp-preview__brand-tile--concert'),
    ('football_ball', 'Official football', 'hp-preview__brand-tile--ball'),
)


@register.simple_tag
def brand_story_mosaic_slots():
    return BRAND_STORY_MOSAIC_SLOTS


MARKETPLACE_IMAGE_SLOTS = (
    ('football', 'Football'),
    ('concert', 'Concert'),
    ('f1', 'Formula 1'),
    ('stadium', 'Stadium'),
)


@register.simple_tag
def marketplace_image_slots():
    return MARKETPLACE_IMAGE_SLOTS


@register.filter
def preview_asset_url(url: str) -> str:
    """Resolve storefront-relative /images/ and /assets/ paths for admin previews."""
    value = (url or '').strip()
    if value.startswith(('/images/', '/assets/')):
        return urljoin(getattr(settings, 'FRONTEND_URL', ''), value)
    return value


@register.filter
def brand_story_mosaic_url(mosaic, slot_key: str) -> str:
    """Same keys as the Next.js MarketplaceSection (extra.mosaic.*)."""
    data = mosaic if isinstance(mosaic, dict) else {}
    value = (data.get(slot_key) or '').strip()
    legacy = {
        'football_field': 'mosaic_stadium',
        'football_ball': 'mosaic_football',
    }
    if not value:
        value = (data.get(legacy.get(slot_key, '')) or '').strip()
    return preview_asset_url(value)


@register.filter
def hero_bg_url(section) -> str:
    get = section.get if isinstance(section, dict) else lambda key, default=None: getattr(section, key, default)
    bg = (get('background_image_url') or '').strip()
    extra = get('extra') or {}
    if not isinstance(extra, dict):
        extra = {}
    bg = bg or str(extra.get('bg_image') or extra.get('background_image') or '').strip()
    if bg.startswith(('/images/', '/assets/')):
        return urljoin(getattr(settings, 'FRONTEND_URL', ''), bg)
    return bg


@register.filter
def dict_get(mapping, key):
    """Safe dict lookup for templates (missing keys do not raise)."""
    if not isinstance(mapping, dict):
        return ''
    value = mapping.get(key, '')
    return value if value is not None else ''


def _page_sections(page) -> list:
    if isinstance(page, dict):
        rows = page.get('sections')
        return list(rows) if isinstance(rows, list) else []
    return []


@register.simple_tag
def homepage_section_by_key(page, key: str):
    label = str(key or '').strip()
    for section in _page_sections(page):
        if section.get('key') == label:
            return section
    return None


@register.simple_tag
def homepage_composite_anchor(page, *keys: str) -> str:
    """First section key in page order among the given keys (for paired preview rows)."""
    wanted = {str(key).strip() for key in keys if str(key).strip()}
    for section in _page_sections(page):
        section_key = str(section.get('key') or '').strip()
        if section_key in wanted:
            return section_key
    return ''


def _section_dict(section) -> dict:
    if isinstance(section, dict):
        return section
    return {
        'items': list(getattr(section, 'items', []) or []),
        'extra': getattr(section, 'extra', None) or {},
    }


def _item_get(item, key, default=None):
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


@register.filter
def section_items_for_tab(section, tab_name: str) -> list:
    """Items for a homepage tab — prefers extra.items_by_tab (storefront shape)."""
    payload = _section_dict(section)
    tab = str(tab_name or '').strip()
    extra = payload.get('extra') or {}
    if not isinstance(extra, dict):
        extra = {}
    by_tab = extra.get('items_by_tab')
    if isinstance(by_tab, dict) and tab in by_tab:
        rows = by_tab.get(tab)
        return list(rows) if isinstance(rows, list) else []

    tabs = extra.get('tabs')
    default_tab = tabs[0] if isinstance(tabs, list) and tabs else ''
    items = payload.get('items') or []
    if not tab:
        return list(items)
    matched: list = []
    known = {str(t).strip() for t in (tabs or []) if str(t).strip()}
    for item in items:
        item_extra = _item_get(item, 'extra') or {}
        if not isinstance(item_extra, dict):
            item_extra = {}
        listed = [str(t).strip() for t in (item_extra.get('tabs') or []) if str(t).strip()]
        item_tabs = [t for t in listed if t in known] or [str(item_extra.get('tab') or default_tab).strip()]
        if tab in item_tabs:
            matched.append(item)
    return matched


@register.filter
def popular_mosaic_wide_index(items) -> int:
    """First featured tile index for the mosaic wide slot (matches PopularEventsSection)."""
    if not isinstance(items, list):
        return 0
    for index, item in enumerate(items[:7]):
        badge = str(_item_get(item, 'badge') or '').strip()
        if badge:
            return index
    return 0


@register.simple_tag
def cms_level_heading(text, level='h2', class_name='', preview_role=''):
    """Render a supported heading or text container from CMS extra."""
    tag = level if level in _ALLOWED_HEADING_TAGS else 'h2'
    if not text:
        return ''
    css = f' class="{escape(class_name)}"' if class_name else ''
    data = ''
    if preview_role == 'heading':
        data = ' data-preview-heading'
    elif preview_role == 'subheading':
        data = ' data-preview-subheading'
    return mark_safe(f'<{tag}{css}{data}>{escape(text)}</{tag}>')


@register.filter
def faq_preview_groups(section) -> list[dict]:
    """The /faqs category rail for the preview, like the storefront: categories by ``sort_order``,
    each with its icon and visible questions (uncategorised questions join the first category)."""
    get = section.get if isinstance(section, dict) else lambda key, default=None: getattr(section, key, default)
    extra = get('extra') or {}
    raw_categories = extra.get('categories') if isinstance(extra, dict) else None
    categories = sorted(
        (row for row in (raw_categories or []) if isinstance(row, dict) and row.get('key') and row.get('label')),
        key=lambda row: float(row.get('sort_order') or 0),
    )
    items = get('items') or []
    if not isinstance(items, list):
        items = list(items.all()) if hasattr(items, 'all') else list(items)

    def item_get(item, key, default=None):
        return item.get(key, default) if isinstance(item, dict) else getattr(item, key, default)

    visible = sorted(
        (item for item in items if item_get(item, 'is_visible', True) is not False and str(item_get(item, 'title') or '').strip()),
        key=lambda item: item_get(item, 'sort_order') or 0,
    )
    groups = [
        {'key': str(row['key']), 'label': str(row['label']), 'icon': str(row.get('icon') or ''), 'items': []}
        for row in categories
    ]
    by_key = {group['key']: group for group in groups}
    for item in visible:
        category = str((item_get(item, 'extra') or {}).get('category') or '')
        group = by_key.get(category) or (groups[0] if groups else None)
        if group is None:
            group = {'key': category or '_', 'label': category or 'Questions', 'icon': '', 'items': []}
            groups.append(group)
            by_key[group['key']] = group
        group['items'].append(item)
    for group in groups:
        group['count'] = len(group['items'])
    return groups
