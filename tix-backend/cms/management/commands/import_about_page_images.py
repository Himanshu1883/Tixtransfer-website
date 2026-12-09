from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from cms.about_page_images import (
    apply_about_page_images_to_cms,
    default_scrape_source_root,
    import_about_page_from_scrape,
    section_files_for_keys,
)
from cms.public_cache import bump_public_cache


class Command(BaseCommand):
    help = (
        'Upload scraped /about section images to S3 and set background_image_url / bg_image '
        'on the about-us CMS page.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--source', type=str, default='')
        parser.add_argument('--skip-sync', action='store_true')
        parser.add_argument('--skip-import', action='store_true')
        parser.add_argument('--skip-apply', action='store_true')
        parser.add_argument('--force', action='store_true')
        parser.add_argument('--dry-run', action='store_true')
        parser.add_argument(
            '--section',
            action='append',
            dest='sections',
            metavar='KEY',
            help='Only import/apply this section (repeatable). Default: all about sections.',
        )
        parser.add_argument(
            '--skip-scrape',
            action='store_true',
            help='Do not download images first (default: scrape then upload to S3).',
        )

    def handle(self, *args, **options):
        if not getattr(settings, 'USE_S3_CMS_MEDIA', False) and not options['skip_import']:
            self.stdout.write(
                self.style.WARNING('USE_S3_CMS_MEDIA is false — uploads use local MEDIA_ROOT.')
            )
        section_keys = options.get('sections') or None
        try:
            section_files = section_files_for_keys(section_keys)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        verbosity = int(options.get('verbosity') or 1)
        if not options['skip_scrape']:
            scrape_kwargs: dict = {'force': bool(options['force']), 'verbosity': verbosity}
            if section_keys:
                scrape_kwargs['sections'] = section_keys
            self.stdout.write(self.style.NOTICE('Scraping about section images…'))
            call_command('scrape_about_page_images', **scrape_kwargs)

        source = Path(options['source'] or default_scrape_source_root()).resolve()
        if options['dry_run']:
            self.stdout.write(f'Source: {source}')
            self.stdout.write(f'Sections: {", ".join(section_files)}')
            return
        uploaded: dict[str, str] = {}
        if not options['skip_import']:
            try:
                uploaded = import_about_page_from_scrape(
                    source,
                    force=bool(options['force']),
                    section_files=section_files,
                )
            except FileNotFoundError as exc:
                raise CommandError(str(exc)) from exc
            self.stdout.write(self.style.SUCCESS(f'Imported {len(uploaded)} file(s) to S3'))
        if not options['skip_apply']:
            stats = apply_about_page_images_to_cms(uploaded, section_files=section_files)
            bump_public_cache()
            self.stdout.write(
                self.style.SUCCESS(
                    f'CMS updated: sections={stats["sections"]} items={stats["items"]} (slug=about-us)'
                )
            )
