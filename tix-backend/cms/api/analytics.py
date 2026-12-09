from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from cms.api.base import APIView
from cms.analytics import public_configuration


class AnalyticsConfigurationView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        response = Response({'data': public_configuration()})
        response['Cache-Control'] = 'no-store'
        return response
