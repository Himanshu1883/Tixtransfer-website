from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from cms.models import SEORouteRule


class RoutingRulesView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        rows = SEORouteRule.objects.filter(enabled=True).values('source_path', 'destination_path', 'status_code')
        return Response({'data':list(rows)}, headers={'Cache-Control':'public, max-age=60'})
