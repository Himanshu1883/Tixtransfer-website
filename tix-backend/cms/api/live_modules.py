from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from cms.seo_routes import page_for_path, is_private_path


class LiveModulesView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        path = request.query_params.get('path','/')
        if is_private_path(path): return Response({'data':None})
        locale = 'ar' if request.query_params.get('lang') == 'ar' else 'en'
        from cms.live_modules import module_payload
        page=page_for_path(path)
        payload=module_payload(page,locale)
        from cms.http import localize_response_display
        response = Response({'data':localize_response_display(payload, locale)})
        response['Cache-Control']='public, max-age=60'
        return response
