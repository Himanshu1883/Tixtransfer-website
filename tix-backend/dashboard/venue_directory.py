"""Catalog venue directory filters and truthful overview metrics."""
from django.db.models import Count, Q
from django.utils import timezone

from api.models import Venue
from dashboard.filters import apply_venue_list_filters, venue_list_filters
from dashboard.query import paginate, querystring


def venue_directory_context(request):
    now = timezone.now()
    venues = Venue.objects.annotate(
        event_count=Count('events'),
        upcoming_count=Count('events', filter=Q(events__match_date__gte=now)),
    )
    stats = Venue.objects.aggregate(
        total=Count('pk'),
        countries=Count('country_name', distinct=True, filter=~Q(country_name='')),
        missing_images=Count('pk', filter=Q(image='')),
    )
    stats['active'] = venues.filter(upcoming_count__gt=0).count()
    queryset = apply_venue_list_filters(venues, request)
    events = request.GET.get('events', '')
    if events == 'upcoming':
        queryset = queryset.filter(upcoming_count__gt=0)
    elif events == 'without':
        queryset = queryset.filter(event_count=0)
    elif events == 'with':
        queryset = queryset.filter(event_count__gt=0)
    else:
        events = ''
    images = request.GET.get('images', '')
    if images == 'missing':
        queryset = queryset.filter(image='')
    elif images == 'ready':
        queryset = queryset.exclude(image='')
    elif images == 'protected':
        queryset = queryset.filter(image_locked=True)
    else:
        images = ''
    ordering = request.GET.get('ordering', 'name')
    if ordering not in ('name', '-name', 'city_name', 'country_name', '-synced_at', '-event_count', '-upcoming_count'):
        ordering = 'name'
    queryset = queryset.order_by(ordering, 'pk')
    per_page = request.GET.get('per_page', '10')
    per_page = int(per_page) if per_page in ('10', '25', '50') else 10
    page_obj = paginate(request, queryset, per_page=per_page)
    return {
        'venues': page_obj.object_list, 'page_obj': page_obj,
        'querystring': querystring(request), 'result_count': page_obj.paginator.count,
        'page_numbers': list(page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=1)),
        'stats': stats, 'filters': venue_list_filters(request),
        'search': request.GET.get('q', '').strip(), 'country': request.GET.get('country', ''),
        'city': request.GET.get('city', ''), 'events_filter': events, 'images_filter': images,
        'ordering': ordering, 'per_page': per_page,
        'venue_directory': True, 'active': 'venues', 'dashboard_today': timezone.localdate(),
    }
