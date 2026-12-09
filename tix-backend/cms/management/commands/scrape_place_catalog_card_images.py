from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db.models import Count

from api.models import City, Country, Venue
from cms.place_card_scraper import (
    city_card_library_path,
    country_card_library_path,
    import_city_card_to_cms,
    import_country_card_to_cms,
    import_venue_card_to_cms,
    pause_between_scrapes,
    resolve_city_card_source_url,
    resolve_country_card_source_url,
    resolve_venue_card_source_url,
    venue_card_library_path,
)
from cms.media_assets import library_media_for_site_path
from cms.public_cache import bump_public_cache


class Command(BaseCommand):
    help = (
        'For every venue / city / country directory card, resolve a contextual photo '
        '(Wikipedia / Wikimedia Commons), upload to S3, and set Venue.bg_image or '
        'City.image / Country.image.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--kind',
            choices=('venues', 'cities', 'countries', 'all'),
            default='all',
            help='Which catalog to process (default: all).',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Print resolved source URLs without downloading or updating rows.',
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Re-import even when a card image is already set in CMS media.',
        )
        parser.add_argument(
            '--limit',
            type=int,
            default=0,
            help='Max rows per kind (0 = all).',
        )
        parser.add_argument(
            '--only-missing-bg',
            action='store_true',
            help='Venues only: process rows with empty bg_image (retry failed cards).',
        )

    def handle(self, *args, **options):
        kind = options['kind']
        dry_run = bool(options['dry_run'])
        force = bool(options['force'])
        limit = int(options['limit'] or 0)

        totals = {'updated': 0, 'skipped': 0, 'failed': 0}

        if kind in ('venues', 'all'):
            self._process_venues(
                dry_run,
                force,
                limit,
                totals,
                only_missing_bg=bool(options.get('only_missing_bg')),
            )
        if kind in ('cities', 'all'):
            self._process_cities(dry_run, force, limit, totals)
        if kind in ('countries', 'all'):
            self._process_countries(dry_run, force, limit, totals)

        if not dry_run and totals['updated']:
            bump_public_cache()

        self.stdout.write(
            self.style.SUCCESS(
                f'Done. updated={totals["updated"]} skipped={totals["skipped"]} failed={totals["failed"]}'
            )
        )

    def _process_venues(
        self,
        dry_run: bool,
        force: bool,
        limit: int,
        totals: dict,
        *,
        only_missing_bg: bool = False,
    ) -> None:
        qs = Venue.objects.exclude(name='').annotate(event_count=Count('events')).order_by('-event_count', 'name')
        if only_missing_bg:
            qs = qs.filter(bg_image='')
        if limit > 0:
            qs = qs[:limit]
        total = qs.count()
        self.stdout.write(self.style.NOTICE(f'Venues to process: {total}'))
        for venue in qs.iterator():
            label = (venue.name or venue.venue_id)[:80]
            if (
                not force
                and library_media_for_site_path(venue_card_library_path(venue.venue_id))
                and (venue.bg_image or '').strip()
            ):
                totals['skipped'] += 1
                continue
            source = resolve_venue_card_source_url(venue)
            if not source:
                self.stdout.write(self.style.WARNING(f'  no source venue {venue.venue_id} · {label}'))
                totals['failed'] += 1
                continue
            if dry_run:
                self.stdout.write(f'  would venue {venue.venue_id}: {source[:100]}')
                continue
            public = import_venue_card_to_cms(venue, source, force=force)
            pause_between_scrapes()
            if not public:
                totals['failed'] += 1
                self.stdout.write(self.style.ERROR(f'  import failed venue {venue.venue_id}'))
                continue
            totals['updated'] += 1
            self.stdout.write(self.style.SUCCESS(f'  venue {venue.venue_id} -> {public[:90]}'))

    def _process_cities(self, dry_run: bool, force: bool, limit: int, totals: dict) -> None:
        qs = City.objects.filter(is_published=True).order_by('sort_order', 'name')
        if limit > 0:
            qs = qs[:limit]
        self.stdout.write(self.style.NOTICE(f'Cities to process: {qs.count()}'))
        for city in qs.iterator():
            if city.image_locked and not force:
                totals['skipped'] += 1
                self.stdout.write(f'  skip locked city {city.slug}')
                continue
            if (
                not force
                and library_media_for_site_path(city_card_library_path(city.slug))
                and (city.image or '').strip()
            ):
                totals['skipped'] += 1
                continue
            source = resolve_city_card_source_url(city)
            if not source:
                self.stdout.write(self.style.WARNING(f'  no source city {city.slug} · {city.name}'))
                totals['failed'] += 1
                continue
            if dry_run:
                self.stdout.write(f'  would city {city.slug}: {source[:100]}')
                continue
            public = import_city_card_to_cms(city, source, force=force)
            pause_between_scrapes()
            if not public:
                totals['failed'] += 1
                continue
            totals['updated'] += 1
            self.stdout.write(self.style.SUCCESS(f'  city {city.slug} -> {public[:90]}'))

    def _process_countries(self, dry_run: bool, force: bool, limit: int, totals: dict) -> None:
        qs = Country.objects.filter(is_published=True).order_by('sort_order', 'name')
        if limit > 0:
            qs = qs[:limit]
        self.stdout.write(self.style.NOTICE(f'Countries to process: {qs.count()}'))
        for country in qs.iterator():
            if country.image_locked and not force:
                totals['skipped'] += 1
                self.stdout.write(f'  skip locked country {country.slug}')
                continue
            if (
                not force
                and library_media_for_site_path(country_card_library_path(country.slug))
                and (country.image or '').strip()
            ):
                totals['skipped'] += 1
                continue
            source = resolve_country_card_source_url(country)
            if not source:
                self.stdout.write(self.style.WARNING(f'  no source country {country.slug} · {country.name}'))
                totals['failed'] += 1
                continue
            if dry_run:
                self.stdout.write(f'  would country {country.slug}: {source[:100]}')
                continue
            public = import_country_card_to_cms(country, source, force=force)
            pause_between_scrapes()
            if not public:
                totals['failed'] += 1
                continue
            totals['updated'] += 1
            self.stdout.write(self.style.SUCCESS(f'  country {country.slug} -> {public[:90]}'))
