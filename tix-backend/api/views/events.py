from django.core.cache import cache
from rest_framework.decorators import action
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import mixins, viewsets
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import AllowAny

from api.serializers.localized import LocaleContextMixin
from api.filters import EventFilterSet
from api.models import Event
from api.pagination import StandardPagination
from api.serializers import EventDetailSerializer, EventListSerializer
from cms.pages.event_slug import resolve_event
from api.services.public_read_cache import public_read_key, cached_public_response
from rest_framework.response import Response


class EventViewSet(
    LocaleContextMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    translation_object_type = 'api.event'
    """
    Query params:-
    tournament_id, stadium_id, event_type, category_name, subcategory_name, tournament_name, country_name, city_name, match_date_after, match_date_before, search, ordering, page, per_page (max 100)
    """

    queryset = Event.objects.select_related(
        'seo_lifecycle',
        'tournament',
        'tournament__category',
        'tournament__category__parent',
        'category',
        'category__parent',
        'venue',
        'performer_a',
        'performer_b',
    ).all()
    lookup_field = 'event_id'
    permission_classes = [AllowAny]
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_class = EventFilterSet
    ordering_fields = (
        'match_date',
        'match_name',
        'tournament_name',
        'city_name',
        'country_name',
        'price_start_from',
        'synced_at',
    )
    ordering = ('match_date',)

    def list(self, request, *args, **kwargs):
        from api.services.public_event_fields import stable_response, hydrate_response
        response = cached_public_response(
            public_read_key(request, 'events'),
            lambda: stable_response(super(EventViewSet, self).list(request, *args, **kwargs)),
            fresh=120, stale=300,
        )
        return hydrate_response(response, getattr(request, 'locale', 'en'))

    def paginate_queryset(self, queryset):
        if 'cursor' in self.request.query_params:
            from api.pagination import EventCursorPagination
            if not isinstance(self.paginator, EventCursorPagination):
                self._paginator = EventCursorPagination()
        return super().paginate_queryset(queryset)

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return EventDetailSerializer
        return EventListSerializer

    def get_object(self):
        lookup_url_kwarg = self.lookup_url_kwarg or self.lookup_field or 'pk'
        lookup = self.kwargs.get(lookup_url_kwarg)
        if self.action == 'retrieve' and self.request.query_params.get('view') == 'ticket-header':
            event = self.get_queryset().defer(
                'venue__blocks', 'venue__block_categories', 'venue__seat_categories'
            ).filter(pk=lookup).first()
            if event is not None:
                self.check_object_permissions(self.request, event)
                return event
        event = resolve_event(str(lookup))
        if event is None:
            return super().get_object()
        self.check_object_permissions(self.request, event)
        return event

    @action(detail=False, methods=['get'], url_path='inventory', url_name='inventory-batch')
    def inventory_batch(self, request):
        """GET /api/events/inventory/?ids=a,b,c — card prices for up to 30 events in one call:
        {"data": {event_id: {available, price, minimum_price, currency, stale}}}. Known results come
        back at once (`stale`: being refreshed, ask again in a few seconds); new events are checked
        in parallel. An id left out is still being checked (ask
        again shortly). See api/services/event_inventory.py get_inventory_summaries."""
        import re
        from rest_framework.response import Response
        from api.services.event_inventory import MAX_BATCH, get_inventory_summaries
        ids = [eid for eid in (request.query_params.get('ids') or '').split(',') if re.fullmatch(r'[A-Za-z0-9_-]{1,160}', eid)]
        if not ids:
            return Response({'error': 'Pass event ids as ?ids=a,b,c'}, status=400)
        from cms.event_lifecycle import public_state
        blocked = {str(e.pk):public_state(e) for e in Event.objects.select_related('seo_lifecycle').filter(pk__in=ids[:MAX_BATCH]) if not public_state(e)['can_purchase']}
        data = get_inventory_summaries([pk for pk in ids[:MAX_BATCH] if pk not in blocked])
        data.update({pk:{'available':False,'minimum_price':None,'price':'','lifecycle':state} for pk,state in blocked.items()})
        return Response({'data': data}, headers={'Cache-Control': 'no-store'})

    @action(detail=True, methods=['get'])
    def inventory(self, request, event_id=None):
        from rest_framework.response import Response
        from api.services.event_inventory import InventoryRefreshing, get_display_inventory, get_event_inventory
        from api.services.seatsbrokers import SeatsBrokersError
        event = self.get_object()
        from cms.event_lifecycle import public_state
        state = public_state(event)
        if not state['can_purchase']:
            return Response({'data':{'tickets': [], 'customer_listings_included': True, 'available':False,'minimum_price':None,'price':'','lifecycle':state}}, headers={'Cache-Control':'no-store'})
        try:
            load = get_display_inventory if request.query_params.get('view') == 'display' else get_event_inventory
            data = load(event.event_id)
        except InventoryRefreshing:
            # A big event's check is still running: the storefront keeps "Loading tickets…" and
            # asks again (the check carries on and the retry gets its result).
            return Response({'error': 'Ticket availability is being refreshed.', 'refreshing': True}, status=503, headers={'Cache-Control': 'no-store', 'Retry-After': '3'})
        except (SeatsBrokersError, OSError, TimeoutError):
            return Response({'error': 'Ticket availability is temporarily unavailable.'}, status=503, headers={'Cache-Control': 'no-store', 'Retry-After': '3'})
        return Response({'data': data}, headers={'Cache-Control': 'no-store'})
