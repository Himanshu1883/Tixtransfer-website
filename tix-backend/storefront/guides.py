"""Build the guide routing index off the request path."""
import re
from django.utils.text import slugify
from api.models import Category, Event, Performer, Tournament, Venue
from api.serializers import TournamentListSerializer
from .models import GuideEntry


def route_slug(value):
    # Match the existing frontend's name-based routes, including underscore handling.
    return re.sub(r'[^a-z0-9]+', '-', slugify(value).replace('_', '-')).strip('-')


def rebuild_guides():
    rows = {}
    def add(kind, source_id, name, detail='', image='', slug=''):
        suffix = slug or route_slug(name)
        if not suffix or not name:
            return
        path = f'{kind}/{suffix}'
        rows.setdefault(path, GuideEntry(path=path, kind=kind, source_id=str(source_id),
            name=name, detail=detail, image=image))
    for row in TournamentListSerializer(Tournament.objects.select_related('category').order_by('pk'), many=True, context={'locale': 'en'}).data:
        add('competitions', row['tournament_id'], row['tournament_name'], row.get('category_name', ''),
            row.get('bg_image') or row.get('tournament_image', ''), row.get('slug', ''))
    from .taxonomy import performer_groups
    for kind, performers in performer_groups().items():
        for performer in performers:
            add(kind, performer.pk, performer.name, 'Club' if kind == 'clubs' else 'Artist', performer.image or performer.bg_image)
    for row in Venue.objects.order_by('pk').values('venue_id', 'name', 'city_name', 'image', 'bg_image'):
        add('venues', row['venue_id'], row['name'], row['city_name'], row['image'] or row['bg_image'])
    cities = set(Venue.objects.exclude(city_name='').values_list('city_name', flat=True))
    cities.update(Event.objects.exclude(city_name='').values_list('city_name', flat=True))
    for city in sorted(cities):
        add('cities', city, city, 'City guide')
    for row in Category.objects.order_by('pk').values('id', 'name', 'bg_image'):
        if not re.search(r'concert|music', row['name'], re.I):
            add('sports', row['id'], row['name'], 'Category', row['bg_image'])
    existing = GuideEntry.objects.in_bulk(rows)
    fields = ('kind', 'source_id', 'name', 'detail', 'image')
    GuideEntry.objects.bulk_create([row for key, row in rows.items() if key not in existing], batch_size=100)
    GuideEntry.objects.bulk_update([row for key, row in rows.items() if key in existing and
        any(getattr(row, f) != getattr(existing[key], f) for f in fields)], fields, batch_size=100)
    GuideEntry.objects.exclude(pk__in=rows).delete()


def entry(row):
    return {'name': row.name, 'path': row.path, 'detail': row.detail, 'image': row.image}
