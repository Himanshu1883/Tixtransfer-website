"""Validated public appearance tokens; values stay in existing CMS extra JSON."""
import re
PERFORMER_DESIGN = {'hero_base': '#14213D', 'hero_accent': '#FF8A3D', 'section_gap': 88}
COLORS = ('hero_base', 'hero_accent', 'hero_text', 'ink', 'body', 'green', 'surface', 'line', 'request_button', 'utility_background', 'utility_text', 'page_background')
def public_design(value):
    if not isinstance(value, dict):
        return {}
    result = {key: value[key] for key in COLORS if isinstance(value.get(key), str) and re.fullmatch(r'#[0-9a-fA-F]{6}', value[key])}
    if value.get('editorial_images') in ('reference', 'show'):
        result['editorial_images'] = value['editorial_images']
    for key, low, high in (('content_width', 960, 1600), ('section_gap', 24, 120), ('hero_heading_size', 24, 96), ('section_heading_size', 20, 64), ('utility_font_size', 10, 18)):
        number = value.get(key)
        if isinstance(number, (int, float)) and not isinstance(number, bool) and low <= number <= high:
            result[key] = number
    return result


def page_design(page):
    extra = page.extra or {}
    kind = str(extra.get('entity_kind') or '')
    slug = page.slug
    base = None
    if getattr(page, 'page_type', '') == 'homepage':
        return {'hero_heading_size': 44, 'section_heading_size': 36, 'utility_font_size': 12,
                'utility_background': '#07111f', 'utility_text': '#a8acb3', 'page_background': '#ffffff',
                **public_design(extra.get('storefront_design'))}
    if 'venue' in kind:
        palette = ('#123b46', '#24365a', '#40345c', '#225044', '#563243')
        key = str(extra.get('catalog_id') or slug)
        code = 0
        for char in key:
            code = (code * 31 + ord(char)) & 0xffffffff
        base = palette[code % len(palette)]
    elif kind in ('artist', 'performer'):
        return {**PERFORMER_DESIGN, **public_design(extra.get('storefront_design'))}
    elif 'music' in kind or slug in ('music-show-tickets', 'music-and-show-tickets', 'concert-tickets'):
        base = '#40345c'
    elif slug == 'football-tickets':
        base = '#17452f'
    elif slug == 'more-tickets':
        base = '#24365a'
    elif 'sports' in kind or slug == 'sports-tickets':
        base = '#123b46'
    defaults = {'hero_base': base, 'hero_accent': '#f2c14e'} if base else {}
    return {**defaults, **public_design(extra.get('storefront_design'))}
