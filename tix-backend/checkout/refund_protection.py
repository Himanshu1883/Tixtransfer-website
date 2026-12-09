"""Refund protection at checkout (shown to customers as XCover) — Booking Protect's InsuranceHub API,
the same integration the old storefront used (Listmyticket-Seller-Api ``BookingProtectionService``
with the ``booking-protect/insurance-hub-client`` PHP SDK), reimplemented here.

1. Quote: when the checkout opens, the order total (tickets + fees + delivery) is quoted for the
   event date (``ensure_quote``, from ``cart_payload``) — like the old storefront, which quoted at
   add-to-cart. The box is on checkout step 1, before the tickets are held, so the first quote is on
   the listing's estimated price; when the hold confirms a different price it is quoted again. The
   offer is kept on the cart, so the API is asked again only when the price changes, and payment
   only ever uses an offer for the confirmed price. No offer (not configured, unsupported currency, price outside the insurer's pricing, API
   down) simply means the option isn't shown.
2. The customer ticks the box: ``start_payment(cart, refund_protection=True)`` adds the premium to
   the order (``booking_protect_price``) and the PaymentIntent.
3. After payment the sale is reported to InsuranceHub (offering result, ``sold``), which issues the
   policy (``schedule_sale``). A failed report is retried by ``process_bookings``.

Not offered on 1Boxoffice partner / affiliate orders: 1Boxoffice owns those amounts.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import threading
import uuid
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal, InvalidOperation
from typing import Any

import requests
from django.conf import settings
from django.core.cache import cache
from django.db import close_old_connections, transaction
from django.utils import timezone
from django.utils.html import escape, strip_tags

logger = logging.getLogger(__name__)

# From the SDK's DefaultApiClientUrlBuilder: exactly "PRODUCTION" is live, anything else is UAT.
_URLS = {
    True: ('https://quote.insure-hub.net/quote', 'https://sales.insure-hub.net/sales'),
    False: ('https://quote.uat.insure-hub.net/quote', 'https://sales.uat.insure-hub.net/sales'),
}
# Currencies the old storefront accepted an offer in.
SUPPORTED_CURRENCIES = {'GBP', 'EUR', 'USD', 'AED'}
TIMEOUT_SECONDS = 8
# A quote is asked while the checkout page loads: don't hold the page up for long.
QUOTE_TIMEOUT_SECONDS = 4
# After a failed quote, don't ask again for the same cart and price for this long.
QUOTE_FAILURE_BACKOFF_SECONDS = 600
# Reporting a sold policy: attempts, and the wait before each retry (process_bookings, every minute).
MAX_SALE_ATTEMPTS = 6
SALE_RETRY_AFTER = timedelta(minutes=5)

STATUS_PENDING = 'pending'
STATUS_SUBMITTING = 'submitting'
STATUS_SOLD = 'sold'
STATUS_FAILED = 'failed'


class RefundProtectionError(Exception):
    pass


# --------------------------------------------------------------------------------------------
# InsuranceHub client
# --------------------------------------------------------------------------------------------

def configured() -> bool:
    return bool(_vendor_id() and _api_key())


def _vendor_id() -> str:
    return (getattr(settings, 'BOOKING_PROTECT_VENDOR_ID', '') or '').strip()


def _api_key() -> str:
    return (getattr(settings, 'BOOKING_PROTECT_API_KEY', '') or '').strip()


def _live() -> bool:
    return (getattr(settings, 'BOOKING_PROTECT_ENVIRONMENT', '') or '').strip().upper() == 'PRODUCTION'


def auth_token(vendor_id: str, api_key: str, now: datetime | None = None) -> str:
    """The SDK's AuthTokenGenerator: base64(HMAC-SHA256(key=api key, msg=vendor id + ddmmYYYY UTC)),
    with both ids lower-cased and their dashes removed."""
    day = (now or datetime.now(dt_timezone.utc)).astimezone(dt_timezone.utc).strftime('%d%m%Y')
    vendor = vendor_id.lower().replace('-', '')
    key = api_key.lower().replace('-', '')
    digest = hmac.new(key.encode(), (vendor + day).encode(), hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


def _post(url: str, body: dict, timeout: float = TIMEOUT_SECONDS) -> requests.Response:
    vendor_id = _vendor_id()
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {vendor_id}|{auth_token(vendor_id, _api_key())}',
    }
    try:
        response = requests.post(url, json=body, headers=headers, timeout=timeout)
    except requests.RequestException as exc:
        raise RefundProtectionError(f'InsuranceHub unreachable: {exc}') from exc
    if 200 <= response.status_code < 300:
        return response
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.status_code == 400 and isinstance(data, dict) and data.get('validationMessages'):
        detail = ', '.join(str(m) for m in data['validationMessages'])
    elif isinstance(data, dict) and data.get('message'):
        detail = str(data['message'])
    else:
        detail = {401: 'authentication failed', 403: 'not authorised', 404: 'not found'}.get(
            response.status_code, response.text[:300])
    raise RefundProtectionError(f'InsuranceHub HTTP {response.status_code}: {detail}')


def request_offering(price: Decimal, currency: str, completion_date: str, reference: str) -> dict:
    """POST /quote — an offering for one ticket product (the SDK's getOffering)."""
    body = {
        'vendorId': _vendor_id(),
        'vendorRequestReference': reference,
        'products': [{
            'categoryCode': 'TKT',
            'languageCode': 'eng',
            'currencyCode': currency.upper(),
            'price': float(price),
            'completionDate': completion_date,
        }],
        'premiumAsSummary': True,
    }
    data = _post(_URLS[_live()][0], body, timeout=QUOTE_TIMEOUT_SECONDS).json()
    if not isinstance(data, dict):
        raise RefundProtectionError('InsuranceHub returned an unexpected offering')
    return data


def submit_offering_result(offer: dict, *, reference: str, forename: str, surname: str,
                           email: str, phone: str) -> None:
    """POST /sales — report the offering as sold, which issues the policy (submitOfferingResult)."""
    body = {
        'vendorId': _vendor_id(),
        'offeringId': offer['id'],
        'vendorSaleReference': reference,
        'customerForename': forename or None,
        'customerSurname': surname or None,
        'emailAddress': email or None,
        'phoneNumber': phone or None,
        'sales': [{'productOfferingId': pid, 'sold': True} for pid in offer['product_offering_ids']],
    }
    _post(_URLS[_live()][1], body)


# --------------------------------------------------------------------------------------------
# Quote (checkout)
# --------------------------------------------------------------------------------------------

def _money(value: Any) -> Decimal:
    try:
        return Decimal(str(value or '0')).quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError):
        return Decimal('0.00')


def order_total(cart) -> Decimal:
    """What the customer pays without protection — what the old storefront quoted (total_amount)."""
    price = cart.supplier_price or {}
    return _money(price.get('ticket_amount')) + _money(price.get('tax_fees')) + _money(price.get('delivery_fee'))


def _event_start(cart) -> datetime | None:
    event = cart.event_snapshot or {}
    raw = str(event.get('match_date') or '').strip()
    if not raw:
        return None
    try:
        start = datetime.fromisoformat(raw.replace('Z', '+00:00'))
    except ValueError:
        return None
    if start.tzinfo is None:
        start = start.replace(tzinfo=dt_timezone.utc)
    return start


def _completion_date(start: datetime) -> str:
    # The SDK sends PHP's 'Y-m-d\TH:i:sO', e.g. 2026-12-20T15:00:00+0000.
    return start.astimezone(dt_timezone.utc).strftime('%Y-%m-%dT%H:%M:%S+0000')


def _quote_key(cart, total: Decimal, start: datetime) -> str:
    return f'{cart.currency.upper()}:{total}:{start.isoformat()}'


def _offer_from(data: dict, currency: str) -> dict | None:
    offerings = data.get('productOfferings') or []
    first = offerings[0] if offerings and isinstance(offerings[0], dict) else None
    if not first or not data.get('id'):
        return None  # e.g. productsOutsideOfPricing: the price is outside the insurer's pricing
    offer_currency = str(first.get('currencyCode') or '').upper()
    premium = _money(first.get('premium'))
    if offer_currency != currency.upper() or premium <= 0:
        return None
    wording = first.get('wording') or {}
    return {
        'id': str(data['id']),
        'product_offering_ids': [str(o['id']) for o in offerings if isinstance(o, dict) and o.get('id')],
        'premium': str(premium),
        'currency': offer_currency,
        'sales_message': str(wording.get('salesMessage') or ''),
        'terms_url': str(wording.get('termsAndConditionsUrl') or ''),
    }


def offerable(cart) -> bool:
    from checkout.models import Cart

    return (
        configured()
        and cart.source != Cart.SOURCE_ONEBOX
        and (cart.currency or '').upper() in SUPPORTED_CURRENCIES
    )


def current_offer(cart) -> dict | None:
    """The stored offer, if it is still for the cart's current price and event date (no API call)."""
    if not offerable(cart):
        return None
    start = _event_start(cart)
    total = order_total(cart)
    stored = cart.refund_protection or {}
    if start is None or total <= 0 or stored.get('key') != _quote_key(cart, total, start):
        return None
    return stored.get('offer') or None


def ensure_quote(cart) -> dict | None:
    """The offer for the cart's current price, asking InsuranceHub when there is none yet. Never
    raises: without an offer the checkout just doesn't show refund protection."""
    if not offerable(cart):
        return None
    start = _event_start(cart)
    total = order_total(cart)
    if start is None or total <= 0 or start <= timezone.now():
        return None
    key = _quote_key(cart, total, start)
    stored = cart.refund_protection or {}
    if stored.get('key') == key:
        return stored.get('offer') or None
    backoff = f'checkout:refund-protection:failed:{cart.pk}:{key}'
    if cache.get(backoff):
        return None
    try:
        data = request_offering(total, cart.currency, _completion_date(start), f'{cart.pk}-{uuid.uuid4().hex[:8]}')
    except RefundProtectionError as exc:
        logger.warning('refund protection quote failed for cart %s: %s', cart.pk, exc)
        cache.set(backoff, 1, QUOTE_FAILURE_BACKOFF_SECONDS)
        return None
    offer = _offer_from(data, cart.currency)
    cart.refund_protection = {'key': key, 'offer': offer, 'quoted_at': timezone.now().isoformat()}
    type(cart).objects.filter(pk=cart.pk).update(refund_protection=cart.refund_protection)
    return offer


def content_html(offer: dict, premium_label: str) -> str:
    """The "What's covered?" popup. Plain text from the insurer (tags stripped and escaped), or the
    old storefront's wording."""
    message = strip_tags(offer.get('sales_message') or '').strip()
    if message:
        return f'<p>{escape(message)}</p>'
    return (
        f'<p>All ticket sales are final. Make your tickets refundable for only <strong>{escape(premium_label)}</strong>. '
        'You’re covered if you can’t attend for medical reasons (including COVID-19), due to emergency '
        'services requiring you to be at home or if authorities issue a travel warning. Provided by our '
        'award-winning partner XCover.</p>'
    )


# --------------------------------------------------------------------------------------------
# Sale (after payment)
# --------------------------------------------------------------------------------------------

def schedule_sale(booking_id: int) -> None:
    """Report a just-paid order's policy once the surrounding transaction commits (in the background,
    like the SeatsBrokers booking)."""
    def run() -> None:
        try:
            report_sale(booking_id)
        except Exception:  # noqa: BLE001 — process_bookings retries it
            logger.exception('refund protection sale for booking %s failed', booking_id)

    def run_in_thread() -> None:
        try:
            run()
        finally:
            close_old_connections()

    if getattr(settings, 'BOOKING_RUN_IN_BACKGROUND', True):
        transaction.on_commit(lambda: threading.Thread(target=run_in_thread, daemon=True).start())
    else:
        transaction.on_commit(run)


def _claim_sale(booking_id: int, now: datetime):
    from checkout.models import Booking

    with transaction.atomic():
        booking = Booking.objects.select_for_update().filter(pk=booking_id).first()
        if booking is None or booking.status in (Booking.STATUS_PENDING_PAYMENT, Booking.STATUS_REFUNDED):
            return None
        data = dict(booking.refund_protection or {})
        if not data.get('offer') or data.get('status') not in (STATUS_PENDING, STATUS_FAILED, STATUS_SUBMITTING):
            return None
        if data.get('status') == STATUS_SUBMITTING and data.get('next_attempt_at', '') > now.isoformat():
            return None  # another worker is reporting it right now
        if data.get('status') == STATUS_FAILED and (
            int(data.get('attempts') or 0) >= MAX_SALE_ATTEMPTS or data.get('next_attempt_at', '') > now.isoformat()
        ):
            return None
        data['status'] = STATUS_SUBMITTING
        data['attempts'] = int(data.get('attempts') or 0) + 1
        data['next_attempt_at'] = (now + SALE_RETRY_AFTER).isoformat()  # stale claim → retried
        booking.refund_protection = data
        booking.save(update_fields=['refund_protection', 'updated_at'])
        return booking


def report_sale(booking_id: int, now: datetime | None = None) -> str | None:
    """Report the order's refund protection as sold. Returns the new status, or None when there was
    nothing to do."""
    from checkout.booking import log_event  # avoid an import cycle
    from checkout.models import Booking

    now = now or timezone.now()
    booking = _claim_sale(booking_id, now)
    if booking is None:
        return None
    data = booking.refund_protection
    try:
        submit_offering_result(
            data['offer'],
            reference=booking.booking_no,
            forename=booking.first_name,
            surname=booking.last_name,
            email=booking.email,
            phone=f'{booking.dialing_code}{booking.mobile}' if booking.mobile else '',
        )
    except RefundProtectionError as exc:
        data.update(status=STATUS_FAILED, error=str(exc)[:500],
                    next_attempt_at=(now + SALE_RETRY_AFTER * data['attempts']).isoformat())
        Booking.objects.filter(pk=booking.pk).update(refund_protection=data)
        final = data['attempts'] >= MAX_SALE_ATTEMPTS
        (logger.error if final else logger.warning)(
            'refund protection sale for %s failed (attempt %s): %s', booking.booking_no, data['attempts'], exc)
        log_event(booking, 'refund_protection_failed',
                  f"Refund protection policy not issued (attempt {data['attempts']}"
                  f"{', giving up' if final else ', will retry'}): {exc}")
        return STATUS_FAILED
    data.update(status=STATUS_SOLD, error='', sold_at=now.isoformat())
    data.pop('next_attempt_at', None)
    Booking.objects.filter(pk=booking.pk).update(refund_protection=data)
    log_event(booking, 'refund_protection_sold', 'Refund protection policy issued (InsuranceHub).',
              offering_id=data['offer']['id'])
    return STATUS_SOLD


def retry_sales(now: datetime | None = None, limit: int = 20) -> list[tuple[str, str]]:
    """process_bookings: report policies whose earlier report failed or was interrupted."""
    from checkout.models import Booking

    if not configured():
        return []
    now = now or timezone.now()
    due = (Booking.objects
           .filter(booking_protect_price__gt=0, paid_at__isnull=False,
                   refund_protection__status__in=[STATUS_PENDING, STATUS_FAILED, STATUS_SUBMITTING],
                   paid_at__lte=now - timedelta(minutes=2))
           .order_by('paid_at').values_list('pk', 'booking_no')[:limit])
    results = []
    for pk, booking_no in due:
        status = report_sale(pk, now)
        if status:
            results.append((booking_no, status))
    return results
