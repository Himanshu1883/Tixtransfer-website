from django.core.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from api.authentication import JWTAuthentication
from api.services.request_ticket import create_ticket_request


class _RequestTicketThrottle(ScopedRateThrottle):
    pass


class TicketRequestSubmitView(APIView):
    """Submit a ticket request when an event is not listed on the marketplace."""

    authentication_classes = [JWTAuthentication]

    throttle_classes = [_RequestTicketThrottle]
    throttle_scope = 'request_ticket'

    def post(self, request):
        body = request.data if isinstance(request.data, dict) else {}
        locale = getattr(request, 'locale', None)
        if locale and 'locale' not in body:
            body = {**body, 'locale': locale}
        try:
            row = create_ticket_request(body)
        except ValidationError as exc:
            details = exc.message_dict if hasattr(exc, 'message_dict') else {'form': exc.messages}
            return Response(
                {
                    'error': {
                        'status_code': 400,
                        'message': 'Could not submit ticket request.',
                        'details': details,
                    }
                },
                status=400,
            )
        return Response(
            {
                'data': {
                    'id': row.pk,
                    'detail': 'Your ticket request has been received.',
                }
            },
            status=201,
        )
