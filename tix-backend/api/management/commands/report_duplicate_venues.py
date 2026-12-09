from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db.models import Count

from api.models import Venue


class Command(BaseCommand):
    help = 'List duplicate venue names in the catalog (same name, different venue_id).'

    def handle(self, *args, **options):
        rows = (
            Venue.objects.exclude(name='')
            .values('name', 'city_name', 'country_name')
            .annotate(total=Count('venue_id'))
            .filter(total__gt=1)
            .order_by('-total', 'name')
        )
        if not rows:
            self.stdout.write(self.style.SUCCESS('No duplicate venue names found.'))
            return
        self.stdout.write(self.style.WARNING(f'Found {len(rows)} duplicate name group(s):'))
        for row in rows:
            name = row['name']
            self.stdout.write(
                f"\n{name} ({row['city_name']}, {row['country_name']}) — {row['total']} rows"
            )
            for venue in Venue.objects.filter(
                name=name,
                city_name=row['city_name'],
                country_name=row['country_name'],
            ).annotate(event_count=Count('events')):
                self.stdout.write(
                    f"  {venue.venue_id}  events={venue.event_count}  image_locked={venue.image_locked}"
                )
