from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from cms.not_found import record_not_found, safe_path


class NotFoundReportThrottle(SimpleRateThrottle):
    scope = 'not_found_report'
    rate = '120/min'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class StorefrontNotFoundView(APIView):
    """API-key protected by the same middleware as other CMS endpoints."""
    permission_classes = [AllowAny]
    throttle_classes = [NotFoundReportThrottle]

    def post(self, request):
        if not isinstance(request.data, dict):
            raise ValidationError('Provide a JSON object with a same-site path.')
        path = request.data.get('path', '')
        if not isinstance(path, str) or len(path) > 2048 or not path.startswith('/') or path.startswith('//') or not safe_path(path):
            raise ValidationError('Provide a same-site path, up to 2048 characters.')
        record_not_found(path, source='storefront', referrer=str(request.data.get('referrer', ''))[:2048])
        return Response(status=204)
