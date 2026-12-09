from rest_framework.response import Response
from rest_framework.views import APIView


class HealthView(APIView):
    """Lightweight readiness probe for load balancers and deploy checks."""

    authentication_classes = []
    permission_classes = []

    def get(self, request):
        return Response({'status': 'ok'})


class CacheHealthView(APIView):
    """Read-only operational summary; no credentials, keys, values or flushes."""
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        from api.services.cache_health import cache_health
        data = cache_health()
        response = Response(data, status=200 if data['status'] == 'ok' else 503)
        response['Cache-Control'] = 'no-store'
        return response
