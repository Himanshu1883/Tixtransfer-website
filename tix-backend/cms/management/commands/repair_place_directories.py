from __future__ import annotations

from django.core.management.base import BaseCommand

from cms.pages.kinds import DIRECTORY_CITIES, DIRECTORY_COUNTRIES, DIRECTORY_VENUES
from cms.place_directory_scraper import merged_place_directory_pack
from cms.public_cache import bump_public_cache
from cms.content.place_directories import seed_place_directories
from cms.content.place_directory_pack_apply import apply_place_directory_pack


class Command(BaseCommand):
    help = (
        'Ensure /venues, /cities, /countries CMS directory pages exist, '
        'sync catalog rows, and apply SEO copy packs (optional live scrape).'
    )

    def add_arguments(self, parser):
        parser.add_argument('--slug', default='', help='venues, cities, or countries')
        parser.add_argument(
            '--scrape',
            action='store_true',
            help='Merge SEO fields from the live storefront when detected.',
        )
        parser.add_argument(
            '--skip-scrape',
            action='store_true',
            help='Use JSON packs only (default when --scrape is omitted).',
        )

    def handle(self, *args, **options):
        only = (options.get('slug') or '').strip()
        try_scrape = bool(options.get('scrape')) and not options.get('skip_scrape')
        seed_place_directories()
        slugs = [only] if only else [DIRECTORY_VENUES, DIRECTORY_CITIES, DIRECTORY_COUNTRIES]
        from cms.models import SitePage

        for slug in slugs:
            pack = merged_place_directory_pack(slug, try_scrape=try_scrape)
            if pack is None:
                self.stderr.write(self.style.ERROR(f'No pack for {slug} — run export_place_directory_packs first.'))
                continue
            page = SitePage.objects.get(slug=slug)
            apply_place_directory_pack(page, pack)
            self.stdout.write(
                self.style.SUCCESS(f'Updated {slug} — API: /api/cms/{slug}/ and /api/cms/pages/{slug}/')
            )
        bump_public_cache()
