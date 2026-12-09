"""Bounded content projections. Called by the worker, never by public views."""
from api.models import Category, Event, Performer, Tournament, Venue
from api.serializers import (CategorySerializer, EventListSerializer,
    PerformerSerializer, TournamentListSerializer, VenueSerializer)
from api.views.events import EventViewSet
from cms.event_lifecycle import upcoming_events


def project(serializer, rows, fields):
    return [{key: value for key, value in row.items() if key in fields}
            for row in serializer(rows, many=True, context={'locale': 'en'}).data]


def build(key):
    if key not in ('en/layout', 'en/home'):
        raise ValueError('Unsupported storefront projection')
    if key == 'en/layout':
        from .guides import rebuild_guides
        rebuild_guides()
    result = {
        'events': [],
        'tournaments': project(TournamentListSerializer,
            Tournament.objects.select_related('category').order_by('tournament_name', 'pk')[:8],
            {'tournament_id', 'tournament_name', 'slug', 'category_name', 'bg_image', 'tournament_image'}),
        'performers': project(PerformerSerializer,
            list(Performer.objects.filter(schema_type='sports_team').order_by('name', 'pk')[:8]) +
            list(Performer.objects.filter(schema_type__in=['person', 'music_group']).order_by('name', 'pk')[:8]),
            {'performer_id', 'name', 'schema_type', 'image', 'bg_image'}),
        'venues': project(VenueSerializer, Venue.objects.order_by('name', 'pk')[:8],
            {'venue_id', 'name', 'city_name', 'image', 'bg_image'}),
        'categories': project(CategorySerializer,
            Category.objects.select_related('parent').prefetch_related('children').order_by('name', 'pk')[:8],
            {'id', 'name', 'bg_image'}),
    }
    if key == 'en/home':
        result['events'] = project(EventListSerializer,
            upcoming_events(EventViewSet.queryset.all()).order_by('match_date', 'pk')[:24],
            {'event_id', 'match_name', 'slug', 'tournament_id', 'tournament_name',
             'team_id_a', 'team_id_b', 'team_name_a', 'team_name_b', 'match_date',
             'match_time', 'stadium_name', 'city_name', 'bg_image', 'team_image_a',
             'category_name', 'parent_category_name'})
    return result
