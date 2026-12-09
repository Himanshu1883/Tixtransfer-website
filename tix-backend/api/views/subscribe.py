from django.core.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from api.authentication import JWTAuthentication
from api.services.newsletter import default_store_id, subscribe_email


class _SubscribeThrottle(ScopedRateThrottle):
    pass


class NewsletterSubscribeView(APIView):
    """Footer / homepage newsletter signup (idempotent per email and store)."""

    authentication_classes = [JWTAuthentication]

    throttle_classes = [_SubscribeThrottle]
    throttle_scope = 'newsletter_subscribe'

    def post(self, request):
        body = request.data if isinstance(request.data, dict) else {}
        if body.get('subscribe') is False:
            return Response(
                {
                    'error': {
                        'status_code': 400,
                        'message': 'Subscription is required.',
                        'details': {'subscribe': ['Must be true to subscribe.']},
                    }
                },
                status=400,
            )

        raw_store = body.get('store_id')
        store_id = None
        if raw_store is not None and raw_store != '':
            try:
                store_id = int(raw_store)
            except (TypeError, ValueError):
                return Response(
                    {
                        'error': {
                            'status_code': 400,
                            'message': 'Invalid store.',
                            'details': {'store_id': ['Must be an integer.']},
                        }
                    },
                    status=400,
                )

        try:
            subscribe_email(body.get('email') or '', store_id=store_id)
        except ValidationError as exc:
            details = exc.message_dict if hasattr(exc, 'message_dict') else {'email': exc.messages}
            return Response(
                {
                    'error': {
                        'status_code': 400,
                        'message': 'Enter a valid email address.',
                        'details': details,
                    }
                },
                status=400,
            )

        return Response(
            {
                'data': {
                    'detail': 'Thanks for subscribing!',
                    'store_id': store_id if store_id is not None else default_store_id(),
                }
            }
        )
