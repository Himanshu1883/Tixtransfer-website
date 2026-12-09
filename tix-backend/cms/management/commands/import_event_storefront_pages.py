"""Import fixture-page editorial copy from www.1boxoffice.com for events.

    python manage.py import_event_storefront_pages --event b704ea2c39778f07c617f6b7ce480e9e
    python manage.py import_event_storefront_pages --event premier-league-arsenal-vs-leeds-united-tickets
    python manage.py import_event_storefront_pages --upcoming --limit 200 --delay 1
    python manage.py import_event_storefront_pages --pending            # one-time bulk / catch-up

--pending is what runs automatically after every catalog sync (api/services/catalog_jobs.py):
upcoming events without imported copy, skipping those checked in the last 7 days. Admin-edited
sections are never overwritten. Events the live site has no fixture page for are skipped.
"""
from __future__ import annotations

import time
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from cms.pages.catalogs.homepage import _upcoming_events
from cms.pages.event_slug import resolve_event
from cms.pages.resolve import get_or_create_published_event_page
from cms.public_cache import bump_public_cache
from cms.content.event_storefront_import import EventSourceUnavailable, event_source_url, import_event_storefront


class Command(BaseCommand):
    help = 'Import fixture-page editorial copy from www.1boxoffice.com for one event or upcoming events.'

    def add_arguments(self, parser):
        parser.add_argument('--source-pack', type=Path, help='Use a verified local source pack for one selected event.')
        parser.add_argument('--event', action='append', default=[], help='Event id, CMS slug or public slug (repeatable).')
        parser.add_argument('--upcoming', action='store_true', help='Every upcoming event (soonest first).')
        parser.add_argument('--pending', action='store_true', help='Upcoming events without imported copy yet.')
        parser.add_argument('--limit', type=int, default=0, help='With --upcoming/--pending: at most this many events.')
        parser.add_argument('--delay', type=float, default=1.0, help='Seconds between live-site requests (default 1).')

    def handle(self, *args, **options):
        if options['pending']:
            from cms.content.event_storefront_import import import_pending_event_storefronts

            stats = import_pending_event_storefronts(
                limit=options['limit'] or 100_000, delay=options['delay'], log=self.stdout.write,
            )
            self.stdout.write(self.style.SUCCESS(
                f'Done: {stats["imported"]} imported, {stats["missing"]} without a live fixture page '
                f'({stats["checked"]} checked).'
            ))
            return
        events = []
        for identifier in options['event']:
            event = resolve_event(identifier)
            if event is None:
                raise CommandError(f'No event matches {identifier!r}.')
            events.append(event)
        if options['upcoming']:
            qs = _upcoming_events().order_by('match_date')
            events.extend(qs[: options['limit']] if options['limit'] else qs)
        if not events:
            raise CommandError('Pass --event <id|slug>, --upcoming or --pending.')

        source_pack = None
        if options['source_pack']:
            if len(events) != 1:
                raise CommandError('--source-pack requires exactly one event.')
            source_pack = json.loads(options['source_pack'].read_text())
            if source_pack.get('source', {}).get('url') != event_source_url(events[0]):
                raise CommandError('Source pack URL does not match the selected event.')
        imported = missing = 0
        for index, event in enumerate(events):
            if index and options['delay']:
                time.sleep(options['delay'])
            page = get_or_create_published_event_page(event.event_id)
            if page is None:
                self.stdout.write(self.style.WARNING(f'- {event.match_name}: no published CMS page'))
                continue
            try:
                if source_pack:
                    from cms.content.event_storefront_import import apply_event_storefront_pack
                    stats = apply_event_storefront_pack(page, event, source_pack)
                else:
                    stats = import_event_storefront(page, event)
            except EventSourceUnavailable as exc:
                missing += 1
                self.stdout.write(f'- {event.match_name}: nothing to import ({exc})')
                continue
            imported += 1
            self.stdout.write(self.style.SUCCESS(
                f'+ {event.match_name} -> {page.slug}: {stats["written"]} sections written, '
                f'{stats["kept"]} admin-edited kept, {stats["removed"]} removed ({event_source_url(event)})'
            ))
        if imported:
            bump_public_cache()
        self.stdout.write(f'Done: {imported} imported, {missing} without a live fixture page.')
