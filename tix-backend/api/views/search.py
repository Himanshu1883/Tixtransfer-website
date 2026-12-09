from django.core.cache import cache
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from cms.locale import DEFAULT_LOCALE
from api.services.search import search_catalog
from api.services.public_read_cache import public_read_key, cached_public_response


class CatalogSearchView(APIView):
    """
    Global site search (hero bar and every page). Same handler at /api/search/ and /search/.

    Query params: q (or search), limit (per entity group, default 10, max 25).
    """

    permission_classes = [AllowAny]

    def get(self, request):
        from api.services.public_event_fields import stable_response, hydrate_response
        response = cached_public_response(public_read_key(request, 'search'),
                                      lambda: stable_response(self._build_response(request)), fresh=300, stale=600)
        return hydrate_response(response, getattr(request, 'locale', 'en'))

    def _build_response(self, request):
        query = (
            request.query_params.get('q')
            or request.query_params.get('search')
            or ''
        )
        limit_raw = request.query_params.get('limit')
        limit = int(limit_raw) if limit_raw is not None and str(limit_raw).isdigit() else None
        payload = search_catalog(
            query,
            limit_per_type=limit,
            suggestions=request.query_params.get('view') == 'suggestions',
            locale=getattr(request, 'locale', DEFAULT_LOCALE),
        )
        data = {'data': payload['data'], 'meta': payload['meta']}
        return Response(data)
