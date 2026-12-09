import json
import logging
import secrets

import stripe
from django.core.exceptions import ValidationError
from django.http import FileResponse, HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.conf import settings
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from api.authentication import JWTAuthentication
from api.services.seatsbrokers import SeatsBrokersError
from checkout.abandoned import RecoveryLinkInvalid, recover_cart
from checkout.booking import mark_refunded_from_stripe
from checkout import supplier_webhooks
from checkout import onebox
from checkout.models import Booking, Cart, WebhookEvent
from checkout.payments import (
    PaymentNotReady,
    StripeNotConfigured,
    apply_payment_intent,
    booking_payload,
    refresh_booking,
    start_payment,
    webhook_signing_secrets,
)
from checkout.services import (
    CartUnavailable,
    cart_payload,
    create_cart,
    find_cart,
    refresh_attendee_fields,
    release_cart,
    save_attendees,
    save_details_and_hold,
)

logger = logging.getLogger(__name__)

# The storefront keeps the cart's token in an httpOnly cookie and forwards it in this header.
CART_TOKEN_HEADER = 'HTTP_X_CART_TOKEN'


def _error(status_code: int, message: str, *, code: str = '', details=None) -> Response:
    body = {'status_code': status_code, 'message': message}
    if code:
        body['code'] = code
    if details is not None:
        body['details'] = details
    return Response({'error': body}, status=status_code)


def _client_ip(request) -> str:
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '')


class _CartCreateThrottle(ScopedRateThrottle):
    pass


def _validation_error(exc: ValidationError) -> Response:
    details = exc.message_dict if hasattr(exc, 'message_dict') else {'form': exc.messages}
    first = next(iter(details.values()), ['Please check your details.'])
    return _error(400, str(first[0]), code='invalid', details=details)


class CartCreateView(APIView):
    """POST /api/cart/ — Buy Now: open a (pending) cart for a listing. Nothing is held yet; the
    tickets are held when the customer submits their details (``CartDetailsView``).

    Body: event_id, ticket_id, quantity (+ optional partner_token, click_ref, affiliate_*,
    reference_url). A logged-in customer's cart is linked to their account."""

    authentication_classes = [JWTAuthentication]
    throttle_classes = [_CartCreateThrottle]
    throttle_scope = 'cart_create'

    def post(self, request):
        body = request.data if isinstance(request.data, dict) else {}
        locale = str(body.get('locale') or getattr(request, 'locale', '') or 'en')
        try:
            cart, token = create_cart(
                body,
                user=request.user,
                ip_address=_client_ip(request),
                locale=locale,
            )
        except ValidationError as exc:
            return _validation_error(exc)
        except CartUnavailable as exc:
            return _error(409, str(exc), code='unavailable')
        except SeatsBrokersError as exc:
            logger.warning('cart create: SeatsBrokers unavailable: %s', exc)
            return _error(
                502, 'We could not reach the ticket provider. Please try again.', code='upstream',
                details={'reason': str(exc)[:500]} if settings.DEBUG else None,  # local debugging only
            )

        return Response(
            {
                'data': {
                    'cart_id': str(cart.id),
                    'cart_token': token,
                    'status': cart.effective_status,
                }
            },
            status=201,
        )


class CartDetailView(APIView):
    """GET /api/cart/<id>/ — checkout page data. DELETE — customer left checkout.

    Needs the cart token (``X-Cart-Token``) or the owning customer's access token; anything else
    is a 404 so cart ids can't be probed."""

    authentication_classes = [JWTAuthentication]

    def _cart(self, request, cart_id):
        return find_cart(cart_id, token=request.META.get(CART_TOKEN_HEADER, ''), user=request.user)

    def get(self, request, cart_id):
        cart = self._cart(request, cart_id)
        if cart is None:
            return _error(404, 'Cart not found.', code='not_found')
        return Response({'data': cart_payload(cart)})

    def delete(self, request, cart_id):
        cart = self._cart(request, cart_id)
        if cart is None:
            return _error(404, 'Cart not found.', code='not_found')
        release_cart(cart)
        return Response({'data': {'cart_id': str(cart.id), 'status': cart.effective_status}})


class _CartHoldThrottle(ScopedRateThrottle):
    pass


class CartDetailsView(APIView):
    """POST /api/cart/<id>/details/ — checkout step 1: save the contact details and hold the
    tickets for 10 minutes (the timer starts here). Body: first_name, last_name, email,
    dialing_code, mobile, newsletter, terms_accepted. Returns the updated cart."""

    authentication_classes = [JWTAuthentication]
    throttle_classes = [_CartHoldThrottle]
    throttle_scope = 'cart_hold'

    def post(self, request, cart_id):
        cart = find_cart(cart_id, token=request.META.get(CART_TOKEN_HEADER, ''), user=request.user)
        if cart is None:
            return _error(404, 'Cart not found.', code='not_found')
        body = request.data if isinstance(request.data, dict) else {}
        try:
            cart = save_details_and_hold(cart, body, user=request.user)
        except ValidationError as exc:
            return _validation_error(exc)
        except CartUnavailable as exc:
            return _error(409, str(exc), code='unavailable')
        except SeatsBrokersError as exc:
            logger.warning('cart hold: SeatsBrokers unavailable: %s', exc)
            return _error(502, 'We could not reach the ticket provider. Please try again.', code='upstream')
        return Response({'data': cart_payload(cart)})


class CartAttendeeFieldsView(APIView):
    """GET /api/cart/<id>/attendee-fields/ — which attendee details the event needs (SeatsBrokers
    attendee-post by the cart's event id). Called when the checkout page loads; an empty list
    means the checkout skips the attendee step."""

    authentication_classes = [JWTAuthentication]

    def get(self, request, cart_id):
        cart = find_cart(cart_id, token=request.META.get(CART_TOKEN_HEADER, ''), user=request.user)
        if cart is None:
            return _error(404, 'Cart not found.', code='not_found')
        try:
            fields = refresh_attendee_fields(cart)
        except SeatsBrokersError as exc:
            logger.warning('attendee fields: SeatsBrokers unavailable: %s', exc)
            return _error(502, 'We could not load the attendee requirements. Please try again.', code='upstream')
        return Response({'data': {'required': bool(fields), 'fields': fields}})


class CartAttendeesView(APIView):
    """POST /api/cart/<id>/attendees/ — checkout step 2. Body: {"attendees": [{field key: value},
    …]} with one entry per ticket. Returns the updated cart."""

    authentication_classes = [JWTAuthentication]

    def post(self, request, cart_id):
        cart = find_cart(cart_id, token=request.META.get(CART_TOKEN_HEADER, ''), user=request.user)
        if cart is None:
            return _error(404, 'Cart not found.', code='not_found')
        body = request.data if isinstance(request.data, dict) else {}
        try:
            cart = save_attendees(cart, body)
        except ValidationError as exc:
            return _validation_error(exc)
        except CartUnavailable as exc:
            return _error(409, str(exc), code='unavailable')
        except SeatsBrokersError as exc:
            logger.warning('attendees: SeatsBrokers unavailable: %s', exc)
            return _error(502, 'We could not load the attendee requirements. Please try again.', code='upstream')
        return Response({'data': cart_payload(cart)})


class _PaymentThrottle(ScopedRateThrottle):
    pass


class CartRecoverView(APIView):
    """POST /api/cart/recover/ — the abandoned-cart email's link (the old ``go-to-cart``). Body:
    ``token`` (from the email) and optional ``source_id``. Opens a new cart for the same tickets
    with the customer's details prefilled; returns ``cart_id``, ``cart_token``, ``event_id``.
    Errors carry ``code`` (invalid · expired · purchased · unavailable) and, when known, the
    ``event_id`` so the storefront can send the customer to the event page."""

    authentication_classes = [JWTAuthentication]
    throttle_classes = [_CartCreateThrottle]
    throttle_scope = 'cart_create'

    def post(self, request):
        body = request.data if isinstance(request.data, dict) else {}
        try:
            cart, token, original = recover_cart(
                str(body.get('token') or ''), user=request.user, ip_address=_client_ip(request)
            )
        except RecoveryLinkInvalid as exc:
            status = {'invalid': 404, 'unavailable': 409}.get(exc.code, 410)
            return _error(status, str(exc), code=exc.code, details={'event_id': exc.event_id})
        except SeatsBrokersError as exc:
            logger.warning('cart recover: SeatsBrokers unavailable: %s', exc)
            return _error(502, 'We could not reach the ticket provider. Please try again.', code='upstream')
        return Response(
            {'data': {'cart_id': str(cart.id), 'cart_token': token, 'event_id': cart.event_id,
                      'recovered_from': str(original.id)}},
            status=201,
        )


class CartPaymentIntentView(APIView):
    """POST /api/cart/<id>/payment-intent/ — checkout step 3 (the old ``create-payment-config``).
    Creates the order (``booking_no``) and a Stripe PaymentIntent for the held cart; the amount
    and the Stripe account (GBP / EUR / AED / default) are decided here. Returns ``client_secret``,
    ``publishable_key``, ``booking_no``, ``amount``, ``currency``."""

    authentication_classes = [JWTAuthentication]
    throttle_classes = [_PaymentThrottle]
    throttle_scope = 'cart_payment'

    def post(self, request, cart_id):
        cart = find_cart(cart_id, token=request.META.get(CART_TOKEN_HEADER, ''), user=request.user)
        if cart is None:
            return _error(404, 'Cart not found.', code='not_found')
        body = request.data if isinstance(request.data, dict) else {}
        try:
            data = start_payment(cart, refund_protection=body.get('refund_protection') is True)
        except PaymentNotReady as exc:
            return _error(409, str(exc), code=exc.code)
        except StripeNotConfigured as exc:
            logger.error('checkout payment: %s', exc)
            return _error(503, 'Payments are not available right now. Please try again later.', code='stripe_config')
        except stripe.error.StripeError as exc:
            logger.warning('checkout payment: Stripe error for cart %s: %s', cart.pk, exc)
            return _error(502, "We couldn't start the payment. Please try again.", code='stripe_error')
        except SeatsBrokersError as exc:  # 1Boxoffice checkout (checkout/onebox.py)
            logger.warning('checkout payment: 1Boxoffice error for cart %s: %s', cart.pk, exc)
            return _error(502, "We couldn't start the payment. Please try again.", code='upstream')
        return Response({'data': data}, status=201)


class CartBookingView(APIView):
    """GET /api/cart/<id>/booking/ — the order for the confirmation page. While it awaits payment
    the latest PaymentIntent is re-read from Stripe, so the page doesn't depend on the webhook."""

    authentication_classes = [JWTAuthentication]

    def get(self, request, cart_id):
        cart = find_cart(cart_id, token=request.META.get(CART_TOKEN_HEADER, ''), user=request.user)
        if cart is not None and cart.source == Cart.SOURCE_ONEBOX:
            try:
                data = onebox.booking_payload(cart)  # the order is 1Boxoffice's
            except SeatsBrokersError as exc:
                logger.warning('1Boxoffice booking-details failed for cart %s: %s', cart.pk, exc)
                return _error(502, 'We could not load your order. Please refresh in a moment.', code='upstream')
            return Response({'data': data}) if data else _error(404, 'Order not found.', code='not_found')
        booking = Booking.objects.filter(cart=cart).first() if cart else None
        if booking is None:
            return _error(404, 'Order not found.', code='not_found')
        return Response({'data': booking_payload(refresh_booking(booking))})


@csrf_exempt
@require_POST
def stripe_webhook(request):
    """POST /api/webhooks/stripe/ — Stripe events, verified with the signing secret of one of our
    Stripe accounts (GBP / EUR / AED / default). The accounts are shared with the old storefront, so
    PaymentIntents that aren't ours (``metadata.source``) are acknowledged and ignored."""
    signature = request.META.get('HTTP_STRIPE_SIGNATURE', '')
    signing_secrets = webhook_signing_secrets()
    if not signing_secrets:
        logger.error('stripe webhook rejected: no STRIPE_WEBHOOK_SECRET* is configured')
        return JsonResponse({'received': False, 'error': 'no_signing_secret_configured'}, status=400)
    if not signature:
        return JsonResponse({'received': False, 'error': 'missing_stripe_signature_header'}, status=400)
    event = None
    failures: list[str] = []
    for name, secret in signing_secrets:
        try:
            event = stripe.Webhook.construct_event(request.body, signature, secret)
            break
        except ValueError:
            return JsonResponse({'received': False, 'error': 'invalid_payload'}, status=400)
        except stripe.error.SignatureVerificationError as exc:
            failures.append(f'{name}: {exc.user_message or exc}')
    if event is None:
        # Names only, never the secrets: tells "wrong whsec" apart from "clock skew" in the logs.
        logger.warning('stripe webhook signature mismatch (tried %s)', '; '.join(failures))
        return JsonResponse(
            {'received': False, 'error': 'signature_mismatch',
             'tried': [name for name, _ in signing_secrets]},
            status=400,
        )

    record, created = WebhookEvent.objects.get_or_create(
        source='stripe',
        external_id=event['id'],
        defaults={'event_type': event['type'], 'payload': json.loads(request.body.decode('utf-8') or '{}')},
    )
    if not created and record.processed_at:
        return JsonResponse({'received': True, 'duplicate': True})

    try:
        obj = event['data']['object']
        if event['type'].startswith('payment_intent.'):
            metadata = obj.get('metadata') or {}
            # Ours: our own orders, and partner / affiliate payments we created for 1Boxoffice bookings
            # (source 1Boxoffice, v3_booking_id set). Unknown intents are ignored by apply_payment_intent.
            if metadata.get('source') == settings.STRIPE_PAYMENT_SOURCE or metadata.get('v3_booking_id'):
                apply_payment_intent(obj)
        elif event['type'] == 'charge.refunded' and obj.get('refunded'):
            # Only our own payments are known here; other storefronts' charges are ignored.
            mark_refunded_from_stripe(str(obj.get('payment_intent') or ''))
    except Exception as exc:  # noqa: BLE001 — record it; Stripe retries on non-2xx
        record.error = str(exc)[:2000]
        record.save(update_fields=['error'])
        logger.exception('stripe webhook %s failed', event['id'])
        return HttpResponse(status=500)

    record.processed_at = timezone.now()
    record.error = ''
    record.save(update_fields=['processed_at', 'error'])
    return JsonResponse({'received': True})


_WEBHOOK_OK = {'status': True, 'message': 'Webhook received successfully'}


@csrf_exempt
@require_POST
def seatsbrokers_webhook(request, secret, kind):
    """POST /api/webhooks/seatsbrokers/<secret>/<kind>/ — SeatsBrokers' webhooks (see
    checkout/supplier_webhooks.py). A wrong secret or kind is a plain 404."""
    expected = settings.SEATSBROKERS_WEBHOOK_SECRET
    if not expected or not secrets.compare_digest(secret, expected) or kind not in supplier_webhooks.KINDS:
        return HttpResponse(status=404)
    if settings.SEATSBROKERS_WEBHOOK_IPS and _client_ip(request) not in settings.SEATSBROKERS_WEBHOOK_IPS:
        logger.warning('SeatsBrokers webhook from unexpected IP %s', _client_ip(request))
        return HttpResponse(status=403)
    try:
        length = int(request.META.get('CONTENT_LENGTH') or 0)
    except ValueError:
        length = 0
    if length > settings.SEATSBROKERS_WEBHOOK_MAX_BYTES:
        return JsonResponse({'status': False, 'message': 'Payload too large'}, status=413)
    # Read the stream directly: request.body enforces DATA_UPLOAD_MAX_MEMORY_SIZE (2.5 MB), and
    # fulfilment webhooks carry the ticket PDFs base64-encoded.
    raw = request.read(settings.SEATSBROKERS_WEBHOOK_MAX_BYTES + 1)
    if len(raw) > settings.SEATSBROKERS_WEBHOOK_MAX_BYTES:
        return JsonResponse({'status': False, 'message': 'Payload too large'}, status=413)
    try:
        supplier_webhooks.receive(kind, raw, request.META)
    except supplier_webhooks.WebhookRejected as exc:
        return JsonResponse({'status': False, 'message': str(exc)}, status=exc.status)
    except Exception:  # noqa: BLE001 — logged; SeatsBrokers may retry on non-2xx
        logger.exception('SeatsBrokers %s webhook failed', kind)
        return JsonResponse({'status': False, 'message': 'Webhook could not be processed'}, status=500)
    return JsonResponse(_WEBHOOK_OK)


def ticket_file(request, token):
    """GET /api/tickets/<signed token>/ — one delivered ticket file (the link in the tickets email,
    opened through the storefront's /tickets/<token>). The token is signed and names one file."""
    file = supplier_webhooks.file_for_token(token)
    if file is None:
        return HttpResponse(status=404)
    try:
        handle = supplier_webhooks.open_file(file)
    except FileNotFoundError:
        return HttpResponse(status=404)
    return FileResponse(handle, content_type=file.mime_type or 'application/octet-stream',
                        as_attachment=False, filename=file.file_name or 'ticket.pdf')
