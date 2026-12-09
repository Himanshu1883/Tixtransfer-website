from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from cms.redirects import active_redirects, app_mode


class RedirectUrlsView(APIView):
    """GET /api/cms/redirect-urls/ - active storefront redirects (same payload as the previous API).

    Like every /api/ route, it needs the x-api-key header when API keys are enforced.
    """

    permission_classes = [AllowAny]

    def get(self, request):
        return Response({
            'success': True,
            'data': {
                'redirect_urls': active_redirects(),
                'meta': {'mode': app_mode(), 'type': 'Redirect URL List'},
            },
            'message': 'Redirect URL list fetched successfully.',
        }, headers={'Cache-Control': 'public, max-age=60'})
