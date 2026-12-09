"""One command: scrape and wire every More Tickets page image to S3 + CMS (Python only)."""

from __future__ import annotations

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.conf import settings

from cms.public_cache import bump_public_cache


class Command(BaseCommand):
    help = (
        'Download and upload all More Tickets images to S3, then set CMS '
        'background_image_url / bg_image and venue/city/country directory card images. '
        'No Node and no /var/www/html/site_images.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--force',
            action='store_true',
            help='Re-download and re-upload even when files or CMS images already exist.',
        )

    def handle(self, *args, **options):
        force = bool(options['force'])
        if not getattr(settings, 'USE_S3_CMS_MEDIA', False):
            self.stdout.write(
                self.style.WARNING('USE_S3_CMS_MEDIA is false — uploads use local MEDIA_ROOT.')
            )
        verbosity = options.get('verbosity', 1)
        steps: list[tuple[str, dict]] = [
            ('scrape_about_page_images', {'force': force}),
            ('import_about_page_images', {'force': force}),
            ('scrape_company_hero_images', {'force': force}),
            ('import_company_hero_images', {'force': force}),
            (
                'scrape_homepage_event_bg_images',
                {'source': 'cities-upcoming', 'force': force},
            ),
            ('scrape_directory_page_images', {'force': force, 'kind': 'all'}),
            ('import_venues_directory_images', {'force': force}),
            ('import_cities_directory_images', {'force': force}),
            ('import_countries_directory_images', {'force': force}),
            ('scrape_place_catalog_card_images', {'force': force, 'kind': 'all'}),
        ]
        for name, kwargs in steps:
            self.stdout.write(self.style.NOTICE(f'Running: {name}'))
            try:
                call_command(name, verbosity=verbosity, **kwargs)
            except (CommandError, OSError, Exception) as exc:
                self.stdout.write(self.style.WARNING(f'{name} skipped: {exc}'))

        bump_public_cache()
        self.stdout.write(
            self.style.SUCCESS(
                'More Tickets images imported to S3. Restart the API if responses look stale.'
            )
        )
