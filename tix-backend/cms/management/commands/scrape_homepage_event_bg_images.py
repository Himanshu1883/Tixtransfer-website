from __future__ import annotations

from django.core.management.base import BaseCommand

from api.models import Event
from cms.event_bg_scraper import (
    import_event_bg_to_cms,
    is_poor_event_bg_url,
    resolve_event_bg_source_url,
)
from cms.homepage_events import homepage_catalog_event_ids
from cms.public_cache import bump_public_cache


class Command(BaseCommand):
    help = (
        'For events on GET /api/cms/homepage/, scrape a card background from the web '
        '(team action photos / stadium / Wikipedia), upload to S3, create cms_media_assets, '
        'and set Event.bg_image.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Print resolved source URLs without downloading or updating events.',
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Re-import even when bg_image is already set.',
        )
        parser.add_argument(
            '--limit',
            type=int,
            default=0,
            help='Max events to process (0 = all homepage catalog events).',
        )
        parser.add_argument(
            '--event-id',
            action='append',
            dest='event_ids',
            default=[],
            help='Only process these event_id values (can repeat). Defaults to homepage catalog set.',
        )
        parser.add_argument(
            '--from',
            dest='source',
            choices=('homepage', 'cities-upcoming'),
            default='homepage',
            help='Event set to scrape. cities-upcoming uses the /cities catalog cards (Event.bg_image).',
        )

    def handle(self, *args, **options):
        dry_run = bool(options['dry_run'])
        force = bool(options['force'])
        limit = int(options['limit'] or 0)

        event_ids = list(options['event_ids'] or [])
        if not event_ids:
            if options['source'] == 'cities-upcoming':
                from cms.pages.catalogs.homepage import _upcoming_events

                event_ids = [
                    event.event_id
                    for event in _upcoming_events()[:30]
                    if (event.match_name or '').strip()
                    and not str(event.event_id).startswith('evt-')
                    and 'example.com' not in (event.stadium_image or event.team_image_a or '')
                ]
            else:
                event_ids = homepage_catalog_event_ids()
        if limit > 0:
            event_ids = event_ids[:limit]

        if not event_ids:
            self.stdout.write(self.style.WARNING('No homepage catalog events found.'))
            return

        self.stdout.write(f'{options["source"]} events to process: {len(event_ids)}')

        updated = 0
        skipped = 0
        failed = 0

        for event_id in event_ids:
            event = Event.objects.filter(pk=event_id).first()
            if event is None:
                self.stdout.write(self.style.WARNING(f'  skip missing event {event_id}'))
                skipped += 1
                continue
            existing_bg = (event.bg_image or '').strip()
            if existing_bg and not force and not is_poor_event_bg_url(existing_bg):
                self.stdout.write(f'  skip {event_id} (bg_image already set)')
                skipped += 1
                continue
            if existing_bg and is_poor_event_bg_url(existing_bg):
                self.stdout.write(f'  replace poor bg {event_id}')

            source = resolve_event_bg_source_url(event)
            if not source:
                self.stdout.write(self.style.WARNING(f'  no source for {event_id} · {event.match_name[:60]}'))
                failed += 1
                continue

            if dry_run:
                self.stdout.write(f'  would import {event_id}: {source[:100]}')
                continue

            public_url = import_event_bg_to_cms(event, source, force=force)
            if not public_url:
                self.stdout.write(self.style.ERROR(f'  import failed {event_id}'))
                failed += 1
                continue
            updated += 1
            self.stdout.write(self.style.SUCCESS(f'  {event_id} -> {public_url[:90]}'))

        if not dry_run and updated:
            bump_public_cache()

        self.stdout.write(
            self.style.SUCCESS(
                f'Done. updated={updated} skipped={skipped} failed={failed} dry_run={dry_run}'
            )
        )
