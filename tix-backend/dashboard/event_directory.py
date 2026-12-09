"""Event catalog presentation, including a persistent venue scope."""
from django.db.models import Count, F, Q
from django.utils import timezone

from api.models import Event, Venue
from dashboard.filters import apply_event_list_filters, event_list_filters
from dashboard.query import paginate, querystring


def event_directory_context(request):
    now = timezone.now()
    selected_venue = Venue.objects.filter(pk=request.GET.get('venue', '')).first()
    queryset = apply_event_list_filters(Event.objects.select_related('tournament', 'category', 'venue'), request)
    stats = queryset.aggregate(
        total=Count('pk'), upcoming=Count('pk', filter=Q(match_date__gte=now)),
        past=Count('pk', filter=Q(match_date__lt=now)), undated=Count('pk', filter=Q(match_date__isnull=True)),
    )
    status = request.GET.get('status', '')
    if status == 'upcoming':
        queryset = queryset.filter(match_date__gte=now)
    elif status == 'past':
        queryset = queryset.filter(match_date__lt=now)
    elif status == 'undated':
        queryset = queryset.filter(match_date__isnull=True)
    else:
        status = ''
    ordering = request.GET.get('ordering') or 'match_date'
    if ordering not in ('match_date', '-match_date', 'match_name', '-price_start_from', 'price_start_from', '-synced_at'):
        ordering = 'match_date'
    if ordering in ('match_date', '-match_date'):
        date_order = F('match_date').desc(nulls_last=True) if ordering.startswith('-') else F('match_date').asc(nulls_last=True)
        queryset = queryset.order_by(date_order, 'pk')
    else:
        queryset = queryset.order_by(ordering, 'pk')
    per_page = request.GET.get('per_page', '10')
    per_page = int(per_page) if per_page in ('10', '25', '50') else 10
    page_obj = paginate(request, queryset, per_page=per_page)
    for event in page_obj.object_list:
        event.display_status = 'undated' if not event.match_date else ('upcoming' if event.match_date >= now else 'past')
    from cms.event_defaults import assign_display_images
    assign_display_images(page_obj.object_list)
    filters = event_list_filters(request)
    if selected_venue:
        venue_filter = next(item for item in filters if item['name'] == 'venue')
        if not any(option['value'] == selected_venue.pk for option in venue_filter['options']):
            venue_filter['options'].append({'value': selected_venue.pk, 'label': selected_venue.name})
    return {
        'events': page_obj.object_list, 'page_obj': page_obj, 'stats': stats,
        'result_count': page_obj.paginator.count, 'filters': filters, 'selected_venue': selected_venue,
        'querystring': querystring(request, exclude=('page', 'add')),
        'status_querystring': querystring(request, exclude=('page', 'status', 'add')),
        'filter_values': {key: value for key, value in request.GET.items() if key not in ('page', 'per_page', 'add')},
        'page_numbers': list(page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=1)),
        'search': request.GET.get('q', ''), 'status_filter': status, 'per_page': per_page,
        'ordering': ordering, 'event_directory': True, 'active': 'events',
        'dashboard_today': timezone.localdate(),
        'advanced_filters': any(request.GET.get(name) for name in ('tournament', 'category', 'event_type', 'country', 'city')),
    }
