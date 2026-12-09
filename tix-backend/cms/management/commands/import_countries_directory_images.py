from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from cms.countries_directory_images import (
    apply_countries_directory_images_to_cms,
    default_scrape_source_root,
    import_countries_from_scrape,
)
from cms.public_cache import bump_public_cache


class Command(BaseCommand):
    help = (
        'Copy scraped /countries directory images into site_images/, upload to S3, '
        'and set background_image_url / bg_image on the countries CMS page.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--source', type=str, default='')
        parser.add_argument('--skip-sync', action='store_true')
        parser.add_argument('--skip-import', action='store_true')
        parser.add_argument('--skip-apply', action='store_true')
        parser.add_argument('--force', action='store_true')
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **options):
        if not getattr(settings, 'USE_S3_CMS_MEDIA', False) and not options['skip_import']:
            self.stdout.write(
                self.style.WARNING(
                    'USE_S3_CMS_MEDIA is false — uploads use local MEDIA_ROOT.'
                )
            )
        source = Path(options['source'] or default_scrape_source_root()).resolve()
        if options['dry_run']:
            self.stdout.write(f'Source: {source}')
            return
        uploaded: dict[str, str] = {}
        if not options['skip_import']:
            try:
                uploaded = import_countries_from_scrape(source, force=bool(options['force']))
            except FileNotFoundError as exc:
                raise CommandError(str(exc)) from exc
            self.stdout.write(self.style.SUCCESS(f'Imported {len(uploaded)} file(s) to S3'))
        if not options['skip_apply']:
            stats = apply_countries_directory_images_to_cms(uploaded)
            bump_public_cache()
            self.stdout.write(
                self.style.SUCCESS(
                    f'CMS updated: sections={stats["sections"]} items={stats["items"]} (slug=countries)'
                )
            )
