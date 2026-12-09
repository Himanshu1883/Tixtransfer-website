from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand

from cms.models import PageSection, SitePage
from cms.pages.kinds import DIRECTORY_CITIES, DIRECTORY_COUNTRIES, DIRECTORY_VENUES
from cms.place_directory_scraper import PACKS_DIR
from cms.content.place_directories import seed_place_directories


class Command(BaseCommand):
    help = 'Export venues/cities/countries CMS pages into JSON packs (SEO + section copy).'

    def handle(self, *args, **options):
        seed_place_directories()
        PACKS_DIR.mkdir(parents=True, exist_ok=True)
        for slug in (DIRECTORY_VENUES, DIRECTORY_CITIES, DIRECTORY_COUNTRIES):
            page = SitePage.objects.get(slug=slug)
            pack = self._pack_from_page(page)
            path = PACKS_DIR / f'{slug}.json'
            path.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            self.stdout.write(f'Wrote {path}')

    def _pack_from_page(self, page: SitePage) -> dict:
        extra = page.extra or {}
        pack: dict = {
            'slug': page.slug,
            'seo_title': page.seo_title,
            'seo_description': page.seo_description,
            'breadcrumbs': extra.get('breadcrumbs') or [],
            'hero': {},
            'sections': [],
            'faqs': [],
        }
        for section in PageSection.objects.filter(page=page).order_by('sort_order'):
            row = {
                'key': section.key,
                'sort_order': section.sort_order,
                'heading': section.heading,
                'subheading': section.subheading,
                'body': section.body,
                'extra': section.extra or {},
            }
            if section.key == 'hero':
                pack['hero'] = {
                    'heading': section.heading,
                    'subheading': section.subheading,
                    'background_image_url': section.background_image_url or '',
                    'extra': section.extra or {},
                }
                pack['hero_heading'] = section.heading
                continue
            if section.key == 'faqs':
                pack['faqs'] = [
                    [item.title, item.body]
                    for item in section.items.order_by('sort_order')
                    if item.title and item.body
                ]
            if section.key in ('how-to-buy', 'how-to-browse'):
                row['steps'] = [
                    [item.title, item.body]
                    for item in section.items.order_by('sort_order')
                    if item.title
                ]
            if section.key == 'browse-routes':
                row['items'] = [
                    {
                        'title': item.title,
                        'href': item.href,
                        'sort_order': item.sort_order,
                    }
                    for item in section.items.order_by('sort_order')
                ]
            if section.key == 'stats':
                row['items'] = [
                    {
                        'title': item.title,
                        'extra': item.extra or {},
                        'sort_order': item.sort_order,
                    }
                    for item in section.items.order_by('sort_order')
                ]
            if section.key == 'why-us':
                row['items'] = [
                    {
                        'title': item.title,
                        'body': item.body,
                        'sort_order': item.sort_order,
                    }
                    for item in section.items.order_by('sort_order')
                ]
            pack['sections'].append(row)
        return pack
