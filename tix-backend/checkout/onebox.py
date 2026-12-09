"""Partner / affiliate checkouts on the 1Boxoffice storefront API (Listmyticket-Seller-Api).

The old 1Boxoffice storefront sent every buyer through ``<ONEBOX_API_BASE_URL>`` (its
``/storefront`` routes). Its ``checkout`` step works out the partner / affiliate fee and the
partner commission from the 1Boxoffice database and saves them on the booking, so partner and
affiliate buyers go through it here too. Everyone else keeps using our own checkout.

    Buy Now / partner link  → add-to-cart       (cart_id; the API records partner / affiliate)
    checkout page           → get-cart-data     (event, ticket, prices incl. partner fee)
    step 1 (details)        → update-cart + checkout   (booking_id / 1BX… booking_no)
    step 2 (attendees)      → update-nominee
    step 3 (payment)        → our Stripe PaymentIntent (payments.start_payment, same accounts) for
                              1Boxoffice's booking total, with metadata.booking_id; create-payment
                              records it there. 1Boxoffice's Stripe webhook confirms the booking.
    confirmation page       → booking-details
    customer leaves         → delete-cart

1Boxoffice owns the order: it is a booking in its database / admin, not a 1boxV3 Booking. Our Cart
row (``source = onebox``) only links our checkout page to it. Requests carry ``x-api-key`` (the
store's SITE_DOMAIN key) and, like the old storefront's server calls, ``domainkey``.
"""

from __future__ import annotations

import logging
import re
import secrets
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import requests
from django.conf import settings
from django.utils import timezone
from requests.exceptions import RequestException

from api.services.seatsbrokers import SeatsBrokersError

logger = logging.getLogger(__name__)

_TIMEOUT_SECONDS = 30
# add-to-cart / checkout hold the cart for 10 minutes; update-cart restarts that.
CART_MINUTES = 10
_NUMERIC = re.compile(r'^[1-9][0-9]{0,18}$')
# Old booking_status values (Listmyticket SalesHelper::booking_status).
_FAILED, _CONFIRMED, _PENDING, _CANCELLED = 0, 1, 2, 3
_DELIVERED = (4, 5, 6)  # shipped / delivered / downloaded
_REJECTED, _REPLACED = 8, 9  # 9: replaced by a later checkout of the same cart
_PAID = 1  # payment_status


class OneboxError(SeatsBrokersError):
    """The 1Boxoffice API couldn't be reached or answered unexpectedly (shown as "try again")."""


def enabled() -> bool:
    return bool(settings.ONEBOX_API_BASE_URL and settings.ONEBOX_API_KEY)


def _unavailable(message: str):
    from checkout.services import CartUnavailable

    return CartUnavailable(message)


# --------------------------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------------------------

def _message(body: Any) -> str:
    """The API's message: a string, or Laravel validation errors {field: [messages]}."""
    message = body.get('message') if isinstance(body, dict) else ''
    if isinstance(message, dict):
        first = next(iter(message.values()), '')
        message = first[0] if isinstance(first, list) and first else first
    return str(message or '')[:300]


def _call(method: str, path: str, *, params: dict | None = None, json: dict | None = None,
          form: dict | None = None) -> tuple[int, dict]:
    """One request → (HTTP status, JSON body). Raises OneboxError when the API can't be reached,
    refuses our key or fails (5xx). 4xx bodies are returned: they carry customer-facing messages."""
    url = f'{settings.ONEBOX_API_BASE_URL}/{path.lstrip("/")}'
    headers = {'Accept': 'application/json', 'x-api-key': settings.ONEBOX_API_KEY}
    if settings.ONEBOX_DOMAIN_KEY:
        headers['domainkey'] = settings.ONEBOX_DOMAIN_KEY
    try:
        response = requests.request(method, url, params=params, json=json, data=form, headers=headers,
                                    timeout=_TIMEOUT_SECONDS)
    except RequestException as exc:
        raise OneboxError(f'1Boxoffice {path} failed: {exc}') from exc
    try:
        body = response.json()
    except ValueError:
        body = None
    if response.status_code in (401, 403) or response.status_code >= 500 or not isinstance(body, dict):
        raise OneboxError(f'1Boxoffice {path} failed: HTTP {response.status_code} {response.text[:300]}')
    return response.status_code, body


def _data(body: dict) -> dict:
    data = body.get('data')
    return data if isinstance(data, dict) else {}


def _num(value: Any) -> Decimal:
    """'1,234.50' / '£ 1,234.50' / 12.5 → Decimal('1234.50')."""
    text = re.sub(r'[^0-9.\-]', '', str(value if value is not None else ''))
    try:
        return Decimal(text or '0').quantize(Decimal('0.01'))
    except InvalidOperation:
        return Decimal('0.00')


# --------------------------------------------------------------------------------------------
# Ids
# --------------------------------------------------------------------------------------------

def source_ids(event_id: str, ticket_id: str) -> tuple[int, int]:
    """Our md5 event / ticket ids → 1Boxoffice's numeric match id and ticket s_no (External-Api
    get-source-ids, which reads the same database)."""
    from checkout.partners import _lookup_bearer

    try:
        response = requests.get(
            settings.SEATSBROKERS_SOURCE_IDS_URL,
            params={'event_id': event_id, 'ticket_id': ticket_id},
            headers={'Accept': 'application/json', 'Authorization': f'Bearer {_lookup_bearer()}'},
            timeout=10,
        )
    except RequestException as exc:
        raise OneboxError(f'source id lookup failed: {exc}') from exc
    try:
        body = response.json()
    except ValueError:
        body = None
    data = body.get('data') if isinstance(body, dict) and str(body.get('status')) == '1' else None
    if isinstance(data, dict) and data.get('match_id') and data.get('ticket_id'):
        return int(data['match_id']), int(data['ticket_id'])
    if response.status_code == 404 and isinstance(body, dict) and str(body.get('status')) == '0':
        raise _unavailable('These tickets are no longer available.')
    raise OneboxError(f'source id lookup failed: HTTP {response.status_code} {response.text[:200]}')


def _numeric_ids(payload: dict, event_id: str, ticket_id: str) -> tuple[int, int]:
    """A partner checkout link carries the numbers already (m_id / ticket_id); Buy Now on our
    event page has only the md5 ids."""
    raw_event, raw_ticket = str(payload.get('event_id') or '').strip(), str(payload.get('ticket_id') or '').strip()
    if _NUMERIC.match(raw_event) and _NUMERIC.match(raw_ticket):
        return int(raw_event), int(raw_ticket)
    return source_ids(event_id, ticket_id)


# --------------------------------------------------------------------------------------------
# Cart
# --------------------------------------------------------------------------------------------

def _cart_ip(cart) -> str:
    """The buyer's IP, as the old storefront sent it: add-to-cart clears that IP's older carts and
    delete-cart removes by IP, so it must never be our server's address."""
    return str(cart.ip_address or '') or f'1boxv3-{cart.pk}'


def _cart_data(onebox_cart_id: str, locale: str, currency: str = '') -> dict:
    """get-cart-data, with every amount in the currency the order is charged in (the ticket's own
    currency — 1Boxoffice's checkout saves the booking in it). Empty when the cart has expired."""
    params = {'cartId': onebox_cart_id, 'language': locale or 'en', 'currency': currency or 'GBP'}
    _, body = _call('GET', 'get-cart-data', params=params)
    data = _data(body)
    branch = (data.get('price_details') or {}).get('without_booking_protect') or {}
    charged = str(branch.get('payment_currency') or branch.get('payement_currency') or '').upper()
    if data and charged and charged != params['currency']:
        params['currency'] = charged
        _, body = _call('GET', 'get-cart-data', params=params)
        data = _data(body)
    return data


def _price(data: dict) -> dict:
    """supplier_price (our cart's price fields) from get-cart-data — 1Boxoffice's figures,
    including the partner / affiliate fee in tax_fees."""
    details = data.get('price_details') or {}
    branch = details.get('without_booking_protect') or {}
    currency = str(branch.get('payment_currency') or branch.get('payement_currency')
                   or details.get('currency_code') or '').upper()
    quantity = int((data.get('cart_details') or {}).get('quantity') or 0)
    return {
        'ticket_quantity': quantity,
        'ticket_amount': str(_num(branch.get('ticket_price'))),
        'tax_fees': str(_num(branch.get('tax_fees'))),
        'delivery_fee': str(_num(branch.get('delivery_price'))),
        'total': str(_num(branch.get('payment_price') or branch.get('total_amount'))),
        'currency': currency,
    }


def _event_snapshot(event_id: str, data: dict) -> dict:
    from checkout.services import _catalog_event_snapshot

    catalog = _catalog_event_snapshot(event_id)
    if catalog:
        return catalog
    match = data.get('match_details') or {}
    date = str(match.get('event_date') or '')
    return {
        'event_id': event_id,
        'match_name': match.get('event_name') or '',
        'tournament_name': match.get('tournament') or '',
        'category_name': '',
        'event_type': '',
        'match_date': date,
        'match_time': date[11:16] if len(date) >= 16 else '',
        'stadium_name': match.get('stadium_name') or '',
        'city_name': match.get('stadium_city') or match.get('city_name') or '',
        'country_name': match.get('stadium_country') or match.get('country_name') or '',
        'team_name_a': match.get('team_a') or '',
        'team_name_b': match.get('team_b') or '',
        'team_image_a': match.get('team_a_image') or '',
        'team_image_b': match.get('team_b_image') or '',
        'bg_image': match.get('event_image') or '',
    }


def _ticket_snapshot(payload: dict, event_id: str, ticket_id: str, data: dict, price: dict) -> dict:
    """What the checkout shows about the listing: the SeatsBrokers copy (sent with Buy Now, or read
    now), else 1Boxoffice's ticket_info. The price is always 1Boxoffice's."""
    from checkout.services import _supplied_snapshot, _verified_ticket_snapshot, ticket_snapshot

    info = data.get('ticket_info') or {}
    supplied = _supplied_snapshot(payload, event_id, ticket_id)
    snapshot = ticket_snapshot(supplied[1]) if supplied else _verified_ticket_snapshot(event_id, ticket_id)
    if snapshot and not snapshot.get('category'):
        snapshot['category'] = str(info.get('seat_category') or '')
    if not snapshot:
        # 1Boxoffice's seat_category is the category's name (e.g. "VIP & Hospitality").
        snapshot = {
            'ticket_id': ticket_id, 'category': str(info.get('seat_category') or ''), 'category_id': None,
            'block': str(info.get('block') or ''), 'row': str(info.get('row') or ''),
            'ticket_type': str(info.get('ticket_type_name') or ''), 'split_type': '', 'split_list': [],
            'seat_arrangement': '', 'restrictions': [], 'benefits': [], 'block_color': '',
        }
    quantity = max(1, int(price.get('ticket_quantity') or 1))
    snapshot['unit_price'] = str((_num(price.get('ticket_amount')) / quantity).quantize(Decimal('0.01')))
    snapshot['currency'] = price.get('currency') or snapshot.get('currency') or ''
    return snapshot


def create_cart(payload: dict, *, event_id: str, ticket_id: str, quantity: int, attribution: dict,
                partner, user, ip_address: str | None, locale: str):
    """Buy Now / partner link for a partner or affiliate buyer: add-to-cart on 1Boxoffice (which
    records the partner / affiliate, as the old storefront's add-to-cart did), then our Cart row
    pointing at it. Raises CartUnavailable / ValidationError / OneboxError."""
    from checkout.models import Cart
    from checkout.services import _partner_fields, hash_token

    match_id, s_no = _numeric_ids(payload, event_id, ticket_id)
    cart = Cart(
        source=Cart.SOURCE_ONEBOX,
        user=user if getattr(user, 'is_authenticated', False) else None,
        event_id=event_id,
        ticket_id=ticket_id,
        quantity=quantity,
        locale=locale,
        ip_address=ip_address or None,
        source_event_ref=str(match_id),
        source_ticket_ref=str(s_no),
        price_confirmed=True,  # 1Boxoffice's own figures (partner fee included)
        snapshot_verified=True,
        **attribution,
        **_partner_fields(partner),
    )
    params = {
        'matchId': match_id,
        'ticketId': s_no,
        'quantity': quantity,
        # Same fields as the old storefront's add-to-cart; 1Boxoffice prefers the affiliate token.
        'partner_token': cart.partner_token,
        'affiliate_token': cart.affiliate_token,
        'click_ref': cart.click_ref,
        'affiliate_utm_medium': cart.affiliate_utm_medium,
        'affiliate_utm_content': cart.affiliate_utm_content,
        'reference_url': cart.reference_url,
        'checkout_url': cart.checkout_url,
        'ip_address': _cart_ip(cart),
        'language': locale or 'en',
    }
    status, body = _call('GET', 'add-to-cart', params=params)
    onebox_cart_id = str(_data(body).get('cart_id') or '')
    if not body.get('success') or not onebox_cart_id:
        logger.info('1Boxoffice add-to-cart refused (HTTP %s): %s', status, _message(body))
        if status == 422 and 'quantity' in _message(body).lower():
            from django.core.exceptions import ValidationError

            raise ValidationError({'quantity': [_message(body)]})
        raise _unavailable('These tickets are no longer available.')

    data = _cart_data(onebox_cart_id, locale)
    if not data:
        raise _unavailable('These tickets are no longer available.')
    price = _price(data)
    token = secrets.token_urlsafe(32)
    cart.access_token_hash = hash_token(token)
    cart.onebox_cart_id = onebox_cart_id
    cart.currency = price['currency']
    cart.supplier_price = price
    cart.event_snapshot = _event_snapshot(event_id, data)
    cart.ticket_snapshot = _ticket_snapshot(payload, event_id, ticket_id, data, price)
    cart.save()
    return cart, token


def checkout_step(cart):
    """Checkout step 1 on 1Boxoffice: restart its 10-minute cart (update-cart), then ``checkout``,
    which creates the booking with the partner fee and commission (and holds the tickets with
    the supplier, as the old storefront did). The details are already saved on ``cart``."""
    from checkout.models import Cart

    if not settings.ONEBOX_ORDERS_ENABLED:
        logger.warning('1Boxoffice checkout step blocked for cart %s: ONEBOX_ORDERS_ENABLED is off', cart.pk)
        raise _unavailable('Partner checkout is in test mode — orders are switched off (ONEBOX_ORDERS_ENABLED).')
    status, body = _call('GET', 'update-cart', params={'cartId': cart.onebox_cart_id})
    if not body.get('success'):
        logger.info('1Boxoffice update-cart refused (HTTP %s): %s', status, _message(body))
        raise _unavailable('This checkout has expired. Please pick your tickets again.')

    request = {
        'cartId': cart.onebox_cart_id,
        'title': 'Mr',  # the old storefront always sent Mr
        'first_name': cart.first_name,
        'last_name': cart.last_name,
        'email': cart.email,
        'dialing_code': cart.dialing_code,
        'mobile': cart.mobile,
        'subscribe': 1 if cart.newsletter else 0,
        'booking_protect': 0,  # refund protection isn't offered by our checkout
        'ip_address': _cart_ip(cart),
        'currency': cart.currency or 'GBP',
        'language': cart.locale or 'en',
    }
    if cart.onebox_booking_no:
        request['order_number'] = cart.onebox_booking_no  # 1Boxoffice closes the earlier booking
    status, body = _call('POST', 'checkout', json=request)
    data = _data(body)
    if not body.get('success') or not data.get('booking_id'):
        logger.info('1Boxoffice checkout refused (HTTP %s): %s', status, _message(body))
        message = _message(body)
        if 'not found or expired' in message.lower() or not message:
            message = 'This checkout has expired. Please pick your tickets again.'
        raise _unavailable(message)

    now = timezone.now()
    cart.onebox_booking_id = int(data['booking_id'])
    cart.onebox_booking_no = str(data.get('booking_no') or '')
    cart.onebox_payment_started_at = None
    refreshed = _cart_data(cart.onebox_cart_id, cart.locale, cart.currency)
    if refreshed:
        cart.supplier_price = _price(refreshed)
        cart.currency = cart.supplier_price['currency'] or cart.currency
    cart.hold_id = f'onebox:{cart.onebox_booking_no or cart.onebox_booking_id}'
    cart.hold_expires_at = now + timedelta(minutes=CART_MINUTES)
    cart.held_at = now
    cart.status = Cart.STATUS_ACTIVE
    cart.price_confirmed = True
    cart.save()
    return cart


def _attendee_rows(data: dict) -> tuple[list[dict], dict]:
    """The attendee form rows 1Boxoffice asks for, and the id update-nominee needs with them — the
    same choice the old checkout page made (match fields win when both are switched on)."""
    details = data.get('attendee_details') or {}
    tournament_on = int(details.get('tournament_attendee_status') or 0) == 1
    match_on = int(details.get('match_attendee_status') or 0) == 1
    if match_on:
        return list(details.get('match_attendee_fields') or []), {'match_id': (data.get('cart_details') or {}).get('match_id')}
    if tournament_on:
        return list(details.get('tournament_attendee_fields') or []), {'tournament_id': (data.get('match_details') or {}).get('tournament_id')}
    return [], {}


def attendee_fields(cart) -> list[dict]:
    """Our attendee field list from 1Boxoffice's form rows; ``source`` keeps its own field name
    for update-nominee."""
    from checkout.services import attendee_fields as clean_fields

    rows, _ = _attendee_rows(_cart_data(cart.onebox_cart_id, cart.locale, cart.currency))
    fields = clean_fields(rows)
    by_key = {}
    for row in rows:
        raw = str(row.get('attendee_form_field') or '').strip()
        if raw:
            from checkout.services import _attendee_key

            by_key.setdefault(_attendee_key(raw), 'dob' if raw.lower() == 'dob' else raw)
    for field in fields:
        field['source'] = by_key.get(field['key'], field['key'])
    return fields


def save_attendees(cart, attendees: list[dict]) -> None:
    """update-nominee: attendee_data[<1Boxoffice field>][<ticket index>] for the booking."""
    if not cart.onebox_booking_id:
        raise _unavailable('Your reservation has expired. Reserve the tickets again to continue.')
    _, target = _attendee_rows(_cart_data(cart.onebox_cart_id, cart.locale, cart.currency))
    form: dict[str, str] = {'booking_id': str(cart.onebox_booking_id)}
    form.update({key: str(value) for key, value in target.items() if value})
    sources = {field['key']: field.get('source') or field['key'] for field in cart.attendee_fields or []}
    for index, attendee in enumerate(attendees):
        for key, value in attendee.items():
            form[f'attendee_data[{sources.get(key, key)}][{index}]'] = str(value or '')
    status, body = _call('POST', 'update-nominee', form=form)
    if not body.get('success'):
        logger.info('1Boxoffice update-nominee refused (HTTP %s): %s', status, _message(body))
        raise _unavailable(_message(body) or 'We could not save the attendee details. Please try again.')


def release(cart) -> None:
    """Customer left checkout: delete-cart (by the buyer's IP, as the old storefront did)."""
    try:
        _call('GET', 'delete-cart', params={'ip_address': _cart_ip(cart)})
    except OneboxError as exc:
        logger.warning('1Boxoffice delete-cart failed for cart %s: %s', cart.pk, exc)


# --------------------------------------------------------------------------------------------
# Payment and confirmation
# --------------------------------------------------------------------------------------------

def prepare_payment(cart):
    """Checkout step 3, before our Stripe PaymentIntent (payments.start_payment): check the
    1Boxoffice booking can still be paid and return our copy of it, holding 1Boxoffice's own total
    and currency (booking_global.total_amount / currency_type — what its create-payment-config
    used to charge). The copy shows in our admin from now on (awaiting payment)."""
    from checkout.models import Booking, Cart
    from checkout.payments import PaymentNotReady

    if not settings.ONEBOX_ORDERS_ENABLED:
        raise PaymentNotReady('Partner checkout is in test mode — payments are switched off.', 'orders_disabled')
    if cart.effective_status == Cart.STATUS_CONVERTED:
        raise PaymentNotReady('This order has already been paid.', 'already_paid')
    if cart.effective_status != Cart.STATUS_ACTIVE or not cart.onebox_booking_id:
        raise PaymentNotReady('Your reservation has expired. Reserve the tickets again to continue.', 'expired')
    if cart.attendee_fields and not cart.attendees_saved_at:
        raise PaymentNotReady('Please complete the attendee details first.', 'attendees_missing')
    summary = booking_summary(cart.onebox_booking_id)
    if summary is None:
        raise PaymentNotReady('Your reservation has expired. Reserve the tickets again to continue.', 'expired')
    booking = mirror_order(cart, summary)
    if booking.status in (Booking.STATUS_FAILED, Booking.STATUS_CANCELLED):
        raise PaymentNotReady('Your reservation has expired. Reserve the tickets again to continue.', 'expired')
    if booking.status != Booking.STATUS_PENDING_PAYMENT:
        raise PaymentNotReady('This order has already been paid.', 'already_paid')
    if booking.total <= 0 or not booking.currency:
        raise OneboxError(f'1Boxoffice booking {cart.onebox_booking_id} has no total / currency')
    shown = _num((cart.supplier_price or {}).get('total'))
    if shown != booking.total:
        logger.warning('1Boxoffice booking %s total %s differs from the checkout total %s; charging 1Boxoffice\'s',
                       booking.booking_no, booking.total, shown)
    return booking


def intent_metadata(cart) -> dict:
    """What our PaymentIntent carries for 1Boxoffice: the same keys its create-payment-config set.
    1Boxoffice's Stripe webhook (same Stripe accounts) confirms the booking named by booking_id —
    commission, partner webhooks and the buyer's emails stay with 1Boxoffice."""
    return {
        'order_id': cart.onebox_booking_no or f'1BX{cart.onebox_booking_id}',
        'booking_id': str(cart.onebox_booking_id),
        'source': settings.ONEBOX_PAYMENT_SOURCE,
    }


def record_payment(cart, payment_intent_id: str) -> None:
    """create-payment: 1Boxoffice records our PaymentIntent against its booking (payment pending).
    Its webhook confirms only a booking with this pending payment row, so it must happen before the
    buyer can pay."""
    status, body = _call('POST', 'create-payment', json={
        'bookingId': cart.onebox_booking_id, 'paymentMethod': 'stripe', 'paymentId': payment_intent_id,
    })
    if not body.get('success'):
        raise OneboxError(f'create-payment: HTTP {status} {_message(body)}')
    cart.onebox_payment_started_at = timezone.now()
    cart.save(update_fields=['onebox_payment_started_at', 'updated_at'])


def _status(booking_status: int, payment_status: int) -> str:
    if booking_status in (_FAILED, _REJECTED):
        return 'failed'
    if booking_status in (_CANCELLED, _REPLACED):
        return 'cancelled'
    if booking_status == _CONFIRMED:
        return 'confirmed'
    if booking_status in _DELIVERED:
        return 'fulfilled'
    if payment_status == _PAID:
        return 'awaiting_confirmation' if booking_status == _PENDING else 'paid'
    return 'pending_payment'


# --------------------------------------------------------------------------------------------
# Read-only copy in our admin (Orders): a Booking with source = onebox
# --------------------------------------------------------------------------------------------

# Copies still worth refreshing, and for how long after the order was placed.
_OPEN_STATUSES = ('pending_payment', 'paid', 'awaiting_confirmation', 'confirmed', 'partially_fulfilled')
_SYNC_WINDOW = timedelta(days=30)
_UNPAID_WINDOW = timedelta(days=2)
_SYNC_EVERY = timedelta(minutes=5)


def booking_summary(booking_id: int) -> dict | None:
    """External-Api get-booking-summary: the 1Boxoffice booking's status, payment status, totals,
    partner fee and commission. None when it doesn't exist; OneboxError when unreachable."""
    from checkout.partners import _lookup_bearer

    try:
        response = requests.get(
            settings.SEATSBROKERS_BOOKING_SUMMARY_URL,
            params={'booking_id': booking_id},
            headers={'Accept': 'application/json', 'Authorization': f'Bearer {_lookup_bearer()}'},
            timeout=10,
        )
    except RequestException as exc:
        raise OneboxError(f'booking summary failed: {exc}') from exc
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict) and str(body.get('status')) == '1' and isinstance(body.get('data'), dict):
        return body['data']
    if response.status_code == 404 and isinstance(body, dict) and str(body.get('status')) == '0':
        return None
    raise OneboxError(f'booking summary failed: HTTP {response.status_code} {response.text[:200]}')


def mirror_order(cart, summary: dict | None = None):
    """Create / refresh our read-only Booking for a 1Boxoffice cart that reached payment. With a
    summary, its status and figures (partner fee, commission) are copied in. Never sends anything."""
    from checkout.models import Booking, Cart

    booking = Booking.objects.filter(cart=cart).first()
    price = cart.supplier_price or {}
    if booking is None:
        booking = Booking(
            cart=cart, source=Cart.SOURCE_ONEBOX, user=cart.user, status=Booking.STATUS_PENDING_PAYMENT,
            event_id=cart.event_id, ticket_id=cart.ticket_id, quantity=cart.quantity,
            event_snapshot=cart.event_snapshot, ticket_snapshot=cart.ticket_snapshot, locale=cart.locale,
        )
    booking.booking_no = cart.onebox_booking_no or booking.booking_no or f'1BX{cart.onebox_booking_id}'
    for field in ('first_name', 'last_name', 'email', 'dialing_code', 'mobile', 'attendees'):
        setattr(booking, field, getattr(cart, field))
    if not booking.onebox_synced_at:  # until 1Boxoffice's own figures arrive
        booking.currency = cart.currency or price.get('currency') or ''
        booking.ticket_price = _num(price.get('ticket_amount'))
        booking.tax_fees = _num(price.get('tax_fees'))
        booking.delivery_fee = _num(price.get('delivery_fee'))
        booking.total = _num(price.get('total'))
    if summary:
        _apply_summary(booking, cart, summary)
    booking.save()
    return booking


def _apply_summary(booking, cart, summary: dict) -> None:
    from checkout.models import Booking, Cart

    def number(value, default: int) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    now = timezone.now()
    status = _status(number(summary.get('booking_status'), 7), number(summary.get('payment_status'), -1))
    if booking.status == Booking.STATUS_REFUNDED:
        status = booking.status  # refunded in Stripe (charge.refunded)
    elif (status == Booking.STATUS_PENDING_PAYMENT and booking.pk
          and booking.payments.filter(status='succeeded').exists()):
        status = Booking.STATUS_PAID  # our Stripe payment went through; 1Boxoffice's webhook hasn't caught up yet
    booking.status = status
    if summary.get('booking_no'):
        booking.booking_no = str(summary['booking_no'])[:16]
    booking.currency = str(summary.get('currency') or booking.currency)
    total, ticket = _num(summary.get('total_amount')), _num(summary.get('ticket_amount'))
    delivery, premium = _num(summary.get('delivery_fee')), _num(summary.get('premium_price'))
    booking.ticket_price, booking.delivery_fee, booking.booking_protect_price, booking.total = ticket, delivery, premium, total
    booking.tax_fees = max(Decimal('0.00'), total - ticket - delivery - premium)  # store + partner fees, less discount
    booking.partner_fee = _num(summary.get('partner_fee'))
    booking.partner_commission = _num(summary.get('partner_commission'))
    booking.onebox_summary = summary
    booking.onebox_synced_at = now
    if status not in (Booking.STATUS_PENDING_PAYMENT, Booking.STATUS_FAILED, Booking.STATUS_CANCELLED):
        booking.paid_at = booking.paid_at or now
        if cart.status != Cart.STATUS_CONVERTED:
            cart.status = Cart.STATUS_CONVERTED
    if status in (Booking.STATUS_CONFIRMED, Booking.STATUS_FULFILLED):
        booking.confirmed_at = booking.confirmed_at or now
    if summary.get('partner_name') and not (cart.partner_name or cart.affiliate_name):
        if summary.get('affiliate_id') and not summary.get('partner_id'):
            cart.affiliate_name = str(summary['partner_name'])[:255]
        else:
            cart.partner_name = str(summary['partner_name'])[:255]
    cart.save(update_fields=['status', 'partner_name', 'affiliate_name', 'updated_at'])


def booking_payload(cart) -> dict | None:
    """The confirmation page's order (payments.booking_payload's shape) from our copy, refreshed
    from 1Boxoffice first. None before payment started. If 1Boxoffice can't be read, the last
    copy is shown (or OneboxError when there is none yet)."""
    from checkout.models import Booking
    from checkout.payments import booking_payload as payload_for, refresh_booking

    if not cart.onebox_booking_id or not cart.onebox_payment_started_at:
        return None
    booking = Booking.objects.filter(cart=cart).first()
    if booking is not None:
        refresh_booking(booking)  # our Stripe payment, in case the webhook is late
    try:
        summary = booking_summary(cart.onebox_booking_id)
    except OneboxError:
        booking = Booking.objects.filter(cart=cart).first()
        if booking is None:
            raise
        logger.warning('1Boxoffice booking summary unavailable for %s; showing the last copy', booking.booking_no)
        return payload_for(booking)
    return payload_for(mirror_order(cart, summary))


def sync_open_orders(now=None) -> list[tuple[str, str]]:
    """Refresh our copies of 1Boxoffice orders that can still change (process_bookings, every
    minute; each copy at most every 5 minutes). Returns (booking no, status) per refreshed copy."""
    from django.db.models import Q

    from checkout.models import Booking, Cart

    now = now or timezone.now()
    due = (
        Booking.objects.select_related('cart')
        .filter(source=Cart.SOURCE_ONEBOX, status__in=_OPEN_STATUSES, created_at__gte=now - _SYNC_WINDOW)
        .exclude(status=Booking.STATUS_PENDING_PAYMENT, created_at__lt=now - _UNPAID_WINDOW)
        .filter(Q(onebox_synced_at__isnull=True) | Q(onebox_synced_at__lte=now - _SYNC_EVERY))
        .order_by('onebox_synced_at')[:100]
    )
    refreshed = []
    for booking in due:
        cart = booking.cart
        if not cart.onebox_booking_id:
            continue
        try:
            summary = booking_summary(cart.onebox_booking_id)
        except OneboxError as exc:
            logger.warning('1Boxoffice order %s not refreshed: %s', booking.booking_no, exc)
            continue
        if summary:
            booking = mirror_order(cart, summary)
            refreshed.append((booking.booking_no, booking.status))
    return refreshed


