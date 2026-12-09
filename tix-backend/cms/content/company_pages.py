"""Company/help page snapshots; imports are offline and preserve existing edits."""

from __future__ import annotations
from cms.visibility_writes import update_visibility

import json
from pathlib import Path

from django.db import transaction
from django.utils.text import slugify

from cms.models import SitePage
from cms.content.core import _card, _section
from cms.content.force import seed_force_enabled

PACK_DIRECTORY = Path(__file__).with_name('company_page_packs')
COMPANY_PAGE_SLUGS = (
    'about-us', 'faqs', 'contact-us', 'whatsapp-support',
    'track-order', 'sell-tickets', 'blog', 'careers',
)


@transaction.atomic
def seed_company_pages() -> dict[str, SitePage]:
    pages = {}
    for slug in COMPANY_PAGE_SLUGS:
        pack = json.loads((PACK_DIRECTORY / f'{slug}.json').read_text(encoding='utf-8'))
        defaults = {
            'page_type': SitePage.TYPE_CONTENT,
            'title': pack['title'],
            'seo_title': pack.get('seo_title', ''),
            'seo_description': pack.get('seo_description', ''),
            'extra': pack['extra'],
            'is_published': True,
        }
        page, created = SitePage.objects.get_or_create(slug=slug, defaults=defaults)
        if not created and seed_force_enabled():
            for field, value in defaults.items():
                setattr(page, field, value)
            page.save()
        pages[slug] = page
        pack_keys = {spec['key'] for spec in pack['sections']}
        for spec in pack['sections']:
            section = page.sections.filter(key=spec['key']).first()
            if section is None or seed_force_enabled():
                section = _section(
                    page, spec['key'], spec['sort_order'],
                    **{key: value for key, value in spec.items()
                       if key not in ('key', 'sort_order', 'items')},
                )
            for item in spec.get('items', []):
                item = {**item, 'slug': slugify(item['slug'])}
                if not seed_force_enabled() and section.items.filter(slug=item['slug']).exists():
                    continue
                _card(section, item['title'], item['sort_order'],
                      **{key: value for key, value in item.items() if key not in ('title', 'sort_order')})
            if slug == 'blog' and spec['key'] == 'articles' and not spec.get('items'):
                update_visibility(section.items, is_visible=False)
        if seed_force_enabled():
            update_visibility(page.sections.exclude(key__in=pack_keys), is_visible=False)
    # Upgrade older FAQ pages with grouping metadata without replacing their copy.
    from cms.content.faqs import seed_faqs

    pages['faqs'] = seed_faqs()
    from cms.content.blog_posts import seed_blog_posts

    seed_blog_posts()
    return pages
