from __future__ import annotations

from django.core.management.base import BaseCommand

from cms.cities_directory_images import (
    SECTION_REMOTE_SOURCES as CITIES_SECTIONS,
    THUMBNAIL_REMOTE_SOURCES as CITIES_THUMBS,
    default_scrape_source_root as cities_root,
)
from cms.countries_directory_images import (
    SECTION_REMOTE_SOURCES as COUNTRIES_SECTIONS,
    THUMBNAIL_REMOTE_SOURCES as COUNTRIES_THUMBS,
    default_scrape_source_root as countries_root,
)
from cms.place_directory_images import scrape_remote_catalog
from cms.venues_directory_images import (
    SECTION_REMOTE_SOURCES as VENUES_SECTIONS,
    THUMBNAIL_REMOTE_SOURCES as VENUES_THUMBS,
    default_scrape_source_root as venues_root,
)

_CATALOGS = {
    'venues': (venues_root, VENUES_SECTIONS, VENUES_THUMBS),
    'cities': (cities_root, CITIES_SECTIONS, CITIES_THUMBS),
    'countries': (countries_root, COUNTRIES_SECTIONS, COUNTRIES_THUMBS),
}


class Command(BaseCommand):
    help = 'Download venues/cities/countries directory photos into API tmp-*-scraped-images (Python, no Node).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--kind',
            choices=('venues', 'cities', 'countries', 'all'),
            default='all',
        )
        parser.add_argument('--force', action='store_true')

    def handle(self, *args, **options):
        force = bool(options['force'])
        kinds = list(_CATALOGS) if options['kind'] == 'all' else [options['kind']]
        for kind in kinds:
            root_fn, sections, thumbs = _CATALOGS[kind]
            dest = root_fn()
            stats = scrape_remote_catalog(
                dest,
                section_sources=sections,
                thumbnail_sources=thumbs,
                force=force,
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f'{kind}: written={stats["written"]} skipped={stats["skipped"]} '
                    f'failed={stats["failed"]} dest={dest}'
                )
            )
