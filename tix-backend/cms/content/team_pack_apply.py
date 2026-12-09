"""Apply team storefront packs without replacing catalog-backed fixtures."""
from __future__ import annotations

from typing import Any

from django.db import transaction
from django.utils.text import slugify

from cms.models import PageSection, SitePage
from cms.preserve import is_cms_preserved
from cms.content.team_pack_registry import get_team_storefront_pack


def apply_team_storefront_pack(page: SitePage, pack: dict[str, Any], *, overwrite_editorial: bool = False) -> None:
    if (page.extra or {}).get('entity_kind') != 'team':
        return
    source = pack.get('source') or {}
    with transaction.atomic():
        page = SitePage.objects.select_for_update().get(pk=page.pk)
        previous = (page.seo_title, page.seo_description, page.extra)
        if overwrite_editorial or not is_cms_preserved(page.extra):
            page.seo_title = pack.get('seo_title') or page.seo_title
            page.seo_description = pack.get('seo_description') or page.seo_description
        page.extra = {**(page.extra or {}), 'team_storefront_source': source}
        if previous != (page.seo_title, page.seo_description, page.extra):
            page.save(update_fields=['seo_title', 'seo_description', 'extra', 'updated_at'])
        existing = {section.key: section for section in page.sections.select_for_update()}

        imported_keys = set()
        key_counts = {}
        for index, spec in enumerate(pack.get('source_sections') or []):
            key = slugify(str(spec.get('key') or '').strip())
            if not key or key == 'source-reviews':
                continue
            if key == 'hero':
                template_key = 'hero'
                section_key = 'hero'
            else:
                template_key = key
                section_key = key
            key_counts[section_key] = key_counts.get(section_key, 0) + 1
            if key_counts[section_key] > 1:
                suffix = f'-part-{key_counts[section_key]}'
                section_key = section_key[:64-len(suffix)] + suffix
            imported_keys.add(section_key)
            current = existing.get(section_key)
            if current and is_cms_preserved(current.extra) and not overwrite_editorial:
                continue
            defaults = {
                'heading': spec.get('heading', ''),
                'subheading': spec.get('subheading', ''),
                'body': spec.get('body', ''),
                'cta_label': spec.get('cta_label', ''),
                'cta_href': spec.get('cta_href', ''),
                'sort_order': 10 if template_key == 'hero' else 200 + index * 10,
                'is_visible': True,
                'extra': {
                    **{k: v for k, v in (current.extra if current else {}).items() if k in (
                        'image_alt', 'image_credit', 'image_import', 'bg_image',
                        'presentation', 'banner', 'heading_tag', 'subheading_tag',
                    )},
                    'source': 'cms',
                    'content_source': '1boxoffice.com',
                    'template_key': template_key,
                    'layout': 'rich_text',
                    'blocks': spec.get('blocks') or [],
                    'source_url': spec.get('source_url') or source.get('url', ''),
                    # Source editorial tables are a snapshot, not live inventory.
                    'fixture_pricing': {'mode': 'manual'},
                },
            }
            if spec.get('image_url'):
                defaults['extra']['image_url'] = spec['image_url']
            if spec.get('widget'):
                defaults['extra']['widget'] = spec['widget']
            if current is None:
                PageSection.objects.create(page=page, key=section_key, **defaults)
            elif any(getattr(current, field) != value for field, value in defaults.items()):
                for field, value in defaults.items():
                    setattr(current, field, value)
                current.save(update_fields=[*defaults, 'updated_at'])

        for key, section in existing.items():
            if (key not in imported_keys and section.is_visible
                    and section.extra.get('content_source') == '1boxoffice.com'
                    and not is_cms_preserved(section.extra)):
                section.is_visible = False
                section.save(update_fields=['is_visible', 'updated_at'])


def apply_team_storefront_pack_for_page(page: SitePage) -> bool:
    pack = get_team_storefront_pack(page.slug, page.title)
    if not pack:
        return False
    apply_team_storefront_pack(page, pack)
    return True
