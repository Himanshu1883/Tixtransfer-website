from django.core.management.base import BaseCommand

from api.models import Venue
from api.services.venue_blocks import (
    _clean_seat_category_rows,
    enrich_venue_blocks,
    seat_categories_from_map,
)


class Command(BaseCommand):
    help = 'Rebuild venues.seat_categories from stored blocks (drops invalid id/name rows).'

    def handle(self, *args, **options):
        updated = 0
        for venue in Venue.objects.iterator():
            cleaned = _clean_seat_category_rows(venue.seat_categories)
            if not cleaned:
                categories = dict(venue.block_categories or {})
                if venue.blocks:
                    _, categories = enrich_venue_blocks(list(venue.blocks or []), categories)
                cleaned = seat_categories_from_map(categories)
            if cleaned != (venue.seat_categories or []):
                venue.seat_categories = cleaned
                venue.save(update_fields=['seat_categories', 'synced_at'])
                updated += 1
        self.stdout.write(self.style.SUCCESS(f'Updated {updated} venue(s).'))
