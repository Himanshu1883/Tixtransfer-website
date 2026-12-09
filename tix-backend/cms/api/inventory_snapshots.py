from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError
from cms.inventory_snapshots import summaries


class InventorySummaryView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        ids = [value.strip() for value in request.query_params.get('ids', '').split(',') if value.strip()]
        if not ids or len(ids) > 100 or any(len(value) > 64 for value in ids):
            raise ValidationError({'ids': 'Provide 1–100 catalogue event IDs separated by commas.'})
        response = Response({'data': summaries(ids)})
        response['Cache-Control'] = 'public, max-age=60'
        return response
