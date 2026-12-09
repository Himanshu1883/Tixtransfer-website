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
    from .taxonomy import performer_groups, football_events_q, music_events_q, other_sports_q
    performers = performer_groups()
    selected = performers['clubs'][:8] + performers['artists'][:8]
    kinds = {str(p.pk): kind for kind, values in performers.items() for p in values}
    result = {
        'events': [],
        'tournaments': project(TournamentListSerializer,
            Tournament.objects.select_related('category').order_by('tournament_name', 'pk')[:8],
            {'tournament_id', 'tournament_name', 'slug', 'category_name', 'bg_image', 'tournament_image'}),
        'performers': project(PerformerSerializer,
            selected,
            {'performer_id', 'name', 'schema_type', 'image', 'bg_image'}),
        'venues': project(VenueSerializer, Venue.objects.order_by('name', 'pk')[:8],
            {'venue_id', 'name', 'city_name', 'image', 'bg_image'}),
        'categories': project(CategorySerializer,
            Category.objects.select_related('parent').prefetch_related('children').order_by('name', 'pk')[:8],
            {'id', 'name', 'bg_image'}),
    }
    for performer in result['performers']:
        performer['storefront_kind'] = kinds.get(str(performer['performer_id']), '')
    # City navigation is selected from the full catalog, not just eight venue rows.
    from .models import GuideEntry
    result['city_entries'] = [{'name': row.name, 'path': row.path, 'detail': row.detail}
        for row in GuideEntry.objects.filter(kind='cities').order_by('name', 'pk')[:8]]
    if key == 'en/home':
        events = upcoming_events(EventViewSet.queryset.all()).order_by('match_date', 'pk')
        selections = {}
        for predicate in (football_events_q(), music_events_q(), other_sports_q()):
            for event in events.filter(predicate)[:16]:
                selections.setdefault(event.pk, event)
        for event in events[:24]:
            if len(selections) >= 24:
                break
            selections.setdefault(event.pk, event)
        result['events'] = project(EventListSerializer, list(selections.values()),
            {'event_id', 'match_name', 'slug', 'tournament_id', 'tournament_name',
             'team_id_a', 'team_id_b', 'team_name_a', 'team_name_b', 'match_date',
             'match_time', 'stadium_name', 'city_name', 'bg_image', 'team_image_a',
             'category_name', 'parent_category_name'})
    if key == 'en/home':
        from .homepage import compose_home
        result = compose_home(result)
    if key == 'en/layout':
        from .site_content import site_content
        result['site'] = site_content()
        from .homepage import automatic_cards, SECTIONS
        result['navigation_groups'] = {group: automatic_cards(key, [], SECTIONS) for group,key in (('competitions','competitions'),('clubs','clubs'),('artists','artists'),('cities','cities'),('venues','venues'),('sports','categories'))}
    from .routing import decorate
    return decorate(result)
