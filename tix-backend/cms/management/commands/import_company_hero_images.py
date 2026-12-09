from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from cms.company_hero_images import (
    PAGE_SLUGS,
    apply_company_hero_images_to_cms,
    default_scrape_source_root,
    import_company_heroes_from_scrape,
)
from cms.public_cache import bump_public_cache


class Command(BaseCommand):
    help = (
        'Copy scraped company-page hero images into site_images/, upload to S3, '
        'and set background_image_url / bg_image on each page hero section only.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--source', type=str, default='')
        parser.add_argument(
            '--pages',
            nargs='+',
            default=[],
            help=f'Limit to page slugs (default: all). Choices: {", ".join(PAGE_SLUGS)}',
        )
        parser.add_argument('--skip-sync', action='store_true')
        parser.add_argument('--skip-import', action='store_true')
        parser.add_argument('--skip-apply', action='store_true')
        parser.add_argument('--force', action='store_true')
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **options):
        if not getattr(settings, 'USE_S3_CMS_MEDIA', False) and not options['skip_import']:
            self.stdout.write(
                self.style.WARNING('USE_S3_CMS_MEDIA is false — uploads use local MEDIA_ROOT.')
            )
        source = Path(options['source'] or default_scrape_source_root()).resolve()
        page_slugs = options['pages'] or None
        if options['dry_run']:
            self.stdout.write(f'Source: {source}')
            self.stdout.write(f'Pages: {page_slugs or list(PAGE_SLUGS)}')
            return
        uploaded: dict[str, str] = {}
        if not options['skip_import']:
            try:
                uploaded = import_company_heroes_from_scrape(
                    source,
                    force=bool(options['force']),
                    page_slugs=page_slugs,
                )
            except FileNotFoundError as exc:
                raise CommandError(str(exc)) from exc
            self.stdout.write(self.style.SUCCESS(f'Imported {len(uploaded)} file(s) to S3'))
        if not options['skip_apply']:
            stats = apply_company_hero_images_to_cms(uploaded, page_slugs=page_slugs)
            bump_public_cache()
            slugs = page_slugs or list(PAGE_SLUGS)
            self.stdout.write(
                self.style.SUCCESS(
                    f'CMS updated: sections={stats["sections"]} items={stats["items"]} (slugs={slugs})'
                )
            )
