"""Bounded dynamic discovery reads, separate from prebuilt public page endpoints."""
import hashlib
import json
from django.core.cache import caches
from django.core.serializers.json import DjangoJSONEncoder
from django.http import HttpResponse
from redis.exceptions import RedisError
from django.db.models import Q
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.exceptions import NotFound, ValidationError, APIException
from rest_framework.response import Response
from api.filters.events import CmsEventFilterSet
from api.serializers import EventListSerializer
from api.views.events import EventViewSet
from cms.event_lifecycle import upcoming_events
from .builders import project
from .guides import entry
from .models import GuideEntry, PageSnapshot

KINDS = {'competitions', 'clubs', 'artists', 'sports', 'cities', 'venues'}
EVENT_FIELDS = {'event_id', 'match_name', 'slug', 'tournament_id', 'tournament_name',
    'team_id_a', 'team_id_b', 'team_name_a', 'team_name_b', 'match_date', 'match_time',
    'stadium_name', 'city_name', 'bg_image', 'team_image_a', 'category_name', 'parent_category_name'}


class IndexUnavailable(APIException):
    status_code = 503
    default_detail = 'Catalog is being prepared. Please try again shortly.'


def filtered_events(guide):
    qs = upcoming_events(EventViewSet.queryset.all())
    if guide is None:
        return qs
    identity = guide.source_id
    if guide.kind == 'competitions':
        return qs.filter(Q(tournament_id=identity) | Q(tournament_id_external=identity))
    if guide.kind in ('clubs', 'artists'):
        return qs.filter(Q(performer_a_id=identity) | Q(performer_b_id=identity) | Q(team_id_a=identity) | Q(team_id_b=identity))
    if guide.kind == 'venues':
        return qs.filter(Q(venue_id=identity) | Q(stadium_id=identity) | Q(stadium_name=guide.name))
    if guide.kind == 'cities':
        return qs.filter(city_name=guide.name)
    return qs.filter(Q(category_id=identity) | Q(category__parent_id=identity) | Q(category_name=guide.name))


@api_view(['GET'])
@permission_classes([AllowAny])
def discovery(request):
    if len(request.META.get('QUERY_STRING', '')) > 2400:
        raise ValidationError('Discovery request is too long.')
    revisions = list(PageSnapshot.objects.order_by('key').values_list('key', 'requested_revision', 'built_revision'))
    identity = json.dumps([revisions, sorted(request.query_params.lists())], sort_keys=True)
    key = 'discovery:v4:' + hashlib.sha256(identity.encode()).hexdigest()
    shared = caches['storefront']
    try:
        body = shared.get(key)
    except (RedisError, OSError):
        body = None
    if body is None:
        result = read_discovery(request)
        from .routing import decorate
        decorate(result.data.get("data"), result.data.get("entries"))
        body = json.dumps(result.data, cls=DjangoJSONEncoder, separators=(',', ':')).encode()
        try:
            shared.set(key, body, timeout=30)
        except (RedisError, OSError):
            pass
    response = HttpResponse(body, content_type='application/json')
    response['Cache-Control'] = 'no-store'
    return response


def read_discovery(request):
    """Fixed 24-row windows; no supplier calls or whole-catalog serialization."""
    path = request.query_params.get('path', 'events').strip('/')
    parts = path.split('/')
    if len(path) > 300 or len(parts) > 2 or parts[0] not in KINDS | {'events'}:
        raise NotFound()
    if parts[0] == 'events' and len(parts) != 1:
        raise NotFound()
    query = request.query_params.get('q', '').strip()
    city = request.query_params.get('city', '')
    if len(query) > 120 or len(city) > 255:
        raise ValidationError('Search value is too long.')
    try:
        offset = int(request.query_params.get('offset', '0'))
        if offset < 0 or offset > 100000:
            raise ValueError()
    except ValueError:
        raise ValidationError('Invalid catalog offset.')
    if not PageSnapshot.objects.filter(key='en/layout', built_revision__gt=0).exists():
        raise IndexUnavailable()
    mode = request.query_params.get('mode', '')
    if mode in ('suggest', 'recent'):
        rows = GuideEntry.objects.all()
        if mode == 'recent':
            paths = request.query_params.get('paths', '').split(',')
            if len(paths) > 6 or any(len(value) > 300 for value in paths):
                raise ValidationError('Invalid recently viewed guides.')
            rows = rows.filter(pk__in=paths)
        elif query:
            rows = rows.filter(Q(name__icontains=query) | Q(detail__icontains=query))
        else:
            rows = rows.none()
        response = Response({'data': {'events': [], 'tournaments': [], 'performers': [], 'venues': [], 'categories': []},
            'entries': [entry(row) for row in rows.order_by('name', 'pk')[:6]],
            'meta': {'next_offset': None, 'limit': 6, 'cities': [], 'path': path}})
        response['Cache-Control'] = 'no-store'
        return response
    if mode == 'navigation':
        guide = GuideEntry.objects.filter(pk=path, kind__in=('competitions', 'clubs')).first()
        if guide is None:
            raise NotFound()
        qs = filtered_events(guide)
        data = {'events': [], 'tournaments': [], 'performers': [], 'venues': [], 'categories': []}
        entries = []
        if guide.kind == 'competitions':
            ids = set()
            for values in qs.values_list('performer_a_id', 'performer_b_id', 'team_id_a', 'team_id_b').distinct():
                ids.update(str(value) for value in values if value)
            entries = [entry(row) for row in GuideEntry.objects.filter(kind='clubs', source_id__in=ids).order_by('name', 'pk')[:100]]
        else:
            data['events'] = project(EventListSerializer, qs.order_by('lifecycle_start', 'pk')[:12], EVENT_FIELDS)
        return Response({'data': data, 'entries': entries, 'meta': {
            'next_offset': None, 'limit': 100 if guide.kind == 'competitions' else 12, 'cities': [], 'path': path}})
    if mode:
        raise ValidationError('Invalid discovery mode.')
    guide = GuideEntry.objects.filter(pk=path).first() if len(parts) == 2 else None
    if len(parts) == 2 and guide is None:
        raise NotFound()
    result = {'events': [], 'tournaments': [], 'performers': [], 'venues': [], 'categories': []}
    guide_rows = GuideEntry.objects.all()
    if query:
        guide_rows = guide_rows.filter(Q(name__icontains=query) | Q(detail__icontains=query))
    next_offset = None
    cities = []
    if len(parts) == 1 and parts[0] in KINDS:
        rows = list(guide_rows.filter(kind=parts[0]).order_by('name', 'pk')[offset:offset + 25])
        next_offset = offset + 24 if len(rows) > 24 else None
        entries = [entry(row) for row in rows[:24]]
    else:
        qs = filtered_events(guide)
        category = request.query_params.get('category', '')
        from .taxonomy import music_events_q, other_sports_q
        music = music_events_q()
        if category == 'concerts':
            qs = qs.filter(music)
        elif category == 'sports':
            qs = qs.filter(other_sports_q())
        elif category:
            raise ValidationError('Invalid event category.')
        # Facets are scoped to this guide/category, not to just the loaded result page.
        cities = list(qs.exclude(city_name='').order_by('city_name').values_list('city_name', flat=True).distinct()[:250])
        filters = CmsEventFilterSet({'search': query, 'city': city,
            'date_from': request.query_params.get('from', '')}, queryset=qs)
        if not filters.is_valid():
            raise ValidationError(filters.errors)
        rows = list(filters.qs.order_by('lifecycle_start', 'pk')[offset:offset + 25])
        next_offset = offset + 24 if len(rows) > 24 else None
        result['events'] = project(EventListSerializer, rows[:24], EVENT_FIELDS)
        entries = ([entry(guide)] + [entry(row) for row in GuideEntry.objects.filter(kind=guide.kind).exclude(pk=guide.pk).order_by('name', 'pk')[:4]]) if guide else [entry(row) for row in guide_rows.order_by('name', 'pk')[:20]] if query else []
    response = Response({'data': result, 'entries': entries, 'meta': {
        'next_offset': next_offset, 'limit': 24, 'cities': cities, 'path': path}})
    response['Cache-Control'] = 'no-store'
    return response
