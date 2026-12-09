from django.utils.crypto import constant_time_compare
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from cms.api_key import get_effective_api_key
from cms.desktop_standings import validate, save


class DesktopStandingsUploadView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        # A write remains protected even when general API-key middleware is disabled.
        expected = get_effective_api_key()
        if not expected:
            return Response({'detail': 'API key is not configured.'}, status=503)
        provided = request.META.get('HTTP_X_API_KEY', '').strip()
        if not provided or not constant_time_compare(provided, expected):
            return Response({'detail': 'Missing or invalid API key.'}, status=401)
        try:
            data = validate(request.data)
            save(data)
        except (ValueError, TypeError, KeyError):
            return Response({'detail': 'Invalid standings or tournament page not found.'}, status=400)
        return Response({'data': {'competition': data['competition'], 'groups': len(data['groups']), 'synced_at': data['synced_at']}})
