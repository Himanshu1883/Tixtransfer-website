from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from cms.api.base import APIView
from cms.api.views import envelope, _request_locale, _envelope_published_page
from cms.public_cache import serialize_public_page
from cms.venue_pages import resolve_venue_page
from cms.venue_seat_map import build_seat_map
from api.models import Venue

class CmsVenueDetailView(APIView):
    permission_classes = [AllowAny]
    def get(self, request, slug, seating=False):
        page=resolve_venue_page(slug, 'seating-plan' if seating else 'detail')
        if not page:
            return Response({'error':'Venue page not found.'},status=404)
        if request.query_params.get('events_only') in ('1', 'true'):
            return _envelope_published_page(request, page)
        # Live fixture availability uses the existing shared event-card serializer.
        payload = serialize_public_page(page, locale=_request_locale(request), refresh_inventory=False)
        from cms.venue_pages import venue_ticket_href, venue_seating_href
        venue_slug = (page.extra or {}).get('venue_slug') or page.slug
        ticket_href = venue_ticket_href(venue_slug)
        payload['extra'] = {**payload.get('extra', {})}
        payload['extra']['public_href'] = venue_seating_href(venue_slug) if seating else ticket_href
        payload['extra']['tabs'] = [
            {**tab, 'href': ticket_href} if index == 0 else
            {**tab, 'href': venue_seating_href(venue_slug)}
            for index, tab in enumerate(payload['extra'].get('tabs', []))
        ]
        venue = Venue.objects.filter(pk=str((page.extra or {}).get('catalog_id') or '')).first()
        # The venue's own map, coloured by its blocks (see cms/venue_seat_map.py).
        seat_map = build_seat_map(venue, page.sections.filter(key='seating-map').first())
        payload['seat_categories'] = seat_map['categories']
        payload['seat_map'] = seat_map
        if venue:
            from api.serializers.catalog import VenueSerializer
            payload['venue'] = VenueSerializer(venue).data
        return envelope(payload, request)
