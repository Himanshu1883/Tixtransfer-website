from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from cms.venues_directory_images import (
    apply_venues_directory_images_to_cms,
    default_scrape_source_root,
    import_venues_from_scrape,
)


class Command(BaseCommand):
    help = (
        'Copy scraped /venues directory images into site_images/, upload to S3, '
        'and set background_image_url / bg_image on the venues CMS page.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--source',
            type=str,
            default='',
            help='Path to tmp-venues-scraped-images (default: auto-detect or VENUES_SCRAPE_IMAGES_SOURCE).',
        )
        parser.add_argument(
            '--skip-sync',
            action='store_true',
            help='Do not copy from scrape folder; only import files already under SITE_IMAGES_ROOT.',
        )
        parser.add_argument(
            '--skip-import',
            action='store_true',
            help='Skip S3 upload; only apply /images paths to CMS (or existing library URLs).',
        )
        parser.add_argument(
            '--skip-apply',
            action='store_true',
            help='Upload only; do not patch CMS rows.',
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Re-upload library files that already exist in cms_media_assets.',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show paths only; no copy, upload, or CMS updates.',
        )

    def handle(self, *args, **options):
        if not getattr(settings, 'USE_S3_CMS_MEDIA', False) and not options['skip_import']:
            self.stdout.write(
                self.style.WARNING(
                    'USE_S3_CMS_MEDIA is false — uploads use local MEDIA_ROOT. '
                    'Set AWS_* in .env for S3 URLs in the API.'
                )
            )

        source = Path(options['source'] or default_scrape_source_root()).resolve()

        if options['dry_run']:
            self.stdout.write(f'Source: {source}')
            if not options['skip_import']:
                self.stdout.write('Would upload scrape files to S3')
            if not options['skip_apply']:
                self.stdout.write('Would apply URLs to venues CMS page')
            return

        uploaded: dict[str, str] = {}
        if not options['skip_import']:
            try:
                uploaded = import_venues_from_scrape(source, force=bool(options['force']))
            except FileNotFoundError as exc:
                raise CommandError(str(exc)) from exc
            self.stdout.write(self.style.SUCCESS(f'Imported {len(uploaded)} file(s) to S3'))

        if not options['skip_apply']:
            stats = apply_venues_directory_images_to_cms(uploaded)
            self.stdout.write(
                self.style.SUCCESS(
                    f'CMS updated: sections={stats["sections"]} items={stats["items"]} (slug=venues)'
                )
            )
