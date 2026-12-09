"""Stripe payments for checkout (step 3) — the same flow as the old storefront's
``create-payment-config``, with the amount and Stripe account decided here, never by the browser.

1. ``start_payment(cart)`` — the payment step opens: create (or reuse) the cart's ``Booking`` with
   our ``booking_no``, then a Stripe PaymentIntent on the account for the checkout currency
   (GBP / EUR / AED / default, the old site's keys). Returns its ``client_secret`` and that account's
   publishable key, so the browser always pays on the account the intent lives on.
2. The browser confirms the card / Apple Pay / Google Pay with Stripe.js.
3. ``apply_payment_intent`` records the result — called by the Stripe webhook, and by
   ``refresh_booking`` when the confirmation page asks (so a missed or delayed webhook can't leave
   a paid order looking unpaid). A succeeded payment marks the booking ``paid`` and the cart
   ``converted``; booking the tickets with SeatsBrokers is the next step.
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any

import stripe
from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from checkout.models import Booking, Cart, Payment
from checkout.services import _money

logger = logging.getLogger(__name__)

# PaymentIntent statuses that can still be paid — such an intent is reused instead of a new one.
_OPEN_STATUSES = {'requires_payment_method', 'requires_confirmation', 'requires_action'}
# Statuses after which the intent will not change by itself.
_FINAL_STATUSES = {'succeeded', 'canceled'}
_ZERO_DECIMAL_CURRENCIES = {'JPY', 'KRW', 'VND', 'CLP', 'ISK', 'UGX', 'XAF', 'XOF'}
_BOOKING_NO_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'  # no 0/O, 1/I


class PaymentNotReady(Exception):
    """The cart can't be paid yet (or any more). ``code`` tells the storefront what to do:
    ``expired`` · ``details_missing`` · ``attendees_missing`` · ``already_paid``."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


class StripeNotConfigured(Exception):
    pass


@dataclass(frozen=True)
class StripeAccount:
    name: str
    secret_key: str
    publishable_key: str
    webhook_secret: str


# Every Stripe account checkout can use (settings.STRIPE_ACCOUNTS). AED is the TixTransfer AED account.
STRIPE_ACCOUNT_NAMES = ('default', 'gbp', 'eur', 'aed')


def stripe_account(name: str) -> StripeAccount | None:
    config = (getattr(settings, 'STRIPE_ACCOUNTS', {}) or {}).get(name) or {}
    if not config.get('secret_key'):
        return None
    return StripeAccount(
        name=name,
        secret_key=config['secret_key'],
        publishable_key=config.get('publishable_key', ''),
        webhook_secret=config.get('webhook_secret', ''),
    )


def stripe_account_for(currency: str) -> StripeAccount | None:
    """GBP → the GBP account, EUR → the EUR account, AED → the AED account, anything else (or a currency without its own
    keys) → the default account. Same choice the old checkout made for the publishable key."""
    specific = stripe_account((currency or '').lower())
    return specific or stripe_account('default')


def configured_stripe_accounts() -> list[StripeAccount]:
    return [account for name in STRIPE_ACCOUNT_NAMES if (account := stripe_account(name))]


def webhook_signing_secrets() -> list[tuple[str, str]]:
    """(account name, whsec) for every configured webhook signing secret — whether or not that
    account also has its own secret key (a currency without keys pays through the default account,
    but its endpoint's signing secret must still verify)."""
    seen: set[str] = set()
    found: list[tuple[str, str]] = []
    for name in STRIPE_ACCOUNT_NAMES:
        config = (getattr(settings, 'STRIPE_ACCOUNTS', {}) or {}).get(name) or {}
        secret = (config.get('webhook_secret') or '').strip()
        if secret and secret not in seen:
            seen.add(secret)
            found.append((name, secret))
    return found


def to_minor_units(amount: Decimal, currency: str) -> int:
    if currency.upper() in _ZERO_DECIMAL_CURRENCIES:
        return int(amount.quantize(Decimal('1')))
    return int((amount * 100).quantize(Decimal('1')))


def _new_booking_no() -> str:
    return '1BO-' + ''.join(secrets.choice(_BOOKING_NO_ALPHABET) for _ in range(6))


def _refund_protection_offer(cart: Cart) -> dict | None:
    """The refund protection offer the customer took for this order, if any."""
    if not cart.refund_protection_selected:
        return None
    from checkout import refund_protection

    return refund_protection.current_offer(cart)


def _order_amounts(cart: Cart) -> dict[str, Decimal]:
    """What the customer pays: SeatsBrokers' confirmed hold price, plus the refund protection premium
    when the customer took it."""
    price = cart.supplier_price or {}
    ticket_price = _money(price.get('ticket_amount'))
    tax_fees = _money(price.get('tax_fees'))
    delivery_fee = _money(price.get('delivery_fee'))
    offer = _refund_protection_offer(cart)
    booking_protect = _money(offer['premium']) if offer else Decimal('0.00')
    return {
        'ticket_price': ticket_price,
        'tax_fees': tax_fees,
        'delivery_fee': delivery_fee,
        'booking_protect_price': booking_protect,
        'total': ticket_price + tax_fees + delivery_fee + booking_protect,
    }


def _check_payable(cart: Cart) -> None:
    status = cart.effective_status
    if status == Cart.STATUS_CONVERTED:
        raise PaymentNotReady('This order has already been paid.', 'already_paid')
    if status != Cart.STATUS_ACTIVE:
        raise PaymentNotReady('Your reservation has expired. Reserve the tickets again to pay.', 'expired')
    from cms.event_lifecycle import require_purchasable
    from cms.editorial import EditorialError
    try: require_purchasable(cart.event_id)
    except EditorialError as exc: raise PaymentNotReady(str(exc), 'event_unavailable') from exc
    if not cart.terms_accepted_at or not cart.email:
        raise PaymentNotReady('Please complete your details first.', 'details_missing')
    if not cart.price_confirmed:
        raise PaymentNotReady('Please reserve your tickets first.', 'expired')
    if cart.attendee_fields and not cart.attendees_saved_at:
        raise PaymentNotReady('Please complete the attendee details first.', 'attendees_missing')


def _sync_booking_from_cart(booking: Booking, cart: Cart) -> None:
    for field in ('first_name', 'last_name', 'email', 'dialing_code', 'mobile', 'attendees', 'source',
                  'event_id', 'ticket_id', 'quantity', 'event_snapshot', 'ticket_snapshot', 'currency', 'locale'):
        setattr(booking, field, getattr(cart, field))
    for field, value in _order_amounts(cart).items():
        setattr(booking, field, value)
    offer = _refund_protection_offer(cart)
    booking.refund_protection = {'offer': offer, 'status': 'pending', 'attempts': 0} if offer else {}
    if booking.user_id is None and cart.user_id:
        booking.user_id = cart.user_id


def _booking_for(cart: Cart) -> Booking:
    """The cart's booking, created on first use (with a unique booking_no) and refreshed from
    the cart while it's still awaiting payment."""
    booking = Booking.objects.select_for_update().filter(cart=cart).first()
    if booking is None:
        for _ in range(5):
            booking = Booking(cart=cart, booking_no=_new_booking_no())
            _sync_booking_from_cart(booking, cart)
            try:
                with transaction.atomic():
                    booking.save()
                _log(booking, 'created', 'Order created — customer reached payment.',
                     cart_id=str(cart.pk), total=str(booking.total), currency=booking.currency)
                return booking
            except IntegrityError:  # booking_no collision — try another
                continue
        raise RuntimeError('Could not allocate a booking number.')
    if booking.status == Booking.STATUS_PENDING_PAYMENT:
        _sync_booking_from_cart(booking, cart)
        booking.save()
    return booking


def _intent_params(booking: Booking, cart: Cart, amount: int) -> dict[str, Any]:
    event = booking.event_snapshot or {}
    ticket = booking.ticket_snapshot or {}
    label = ' · '.join(part for part in (
        event.get('match_name'),
        f"{booking.quantity} × {ticket.get('category') or 'ticket'}",
        booking.booking_no,
    ) if part)
    params = {
        'amount': amount,
        'currency': booking.currency.lower(),
        # Card (incl. Apple Pay / Google Pay through the Payment Request button), like the old site.
        'payment_method_types': ['card'],
        'receipt_email': booking.email or None,
        'description': label[:1000],
        'metadata': {
            'order_id': booking.booking_no,
            # Never 'booking_id' on our own orders: the Stripe accounts are shared with the old 1Boxoffice
            # storefront, whose webhook (seller.listmyticket.com) receives our payments too and confirms
            # *its own* booking with metadata.booking_id — our id would hit an unrelated 1Boxoffice order.
            'v3_booking_id': str(booking.pk),
            'source': settings.STRIPE_PAYMENT_SOURCE,
            'cart_id': str(cart.id),
            'event_id': booking.event_id,
            'ticket_id': booking.ticket_id,
        },
    }
    offer = (booking.refund_protection or {}).get('offer') if booking.booking_protect_price else None
    if offer:
        # The cover this intent pays for, so the paid intent decides it (_match_refund_protection).
        params['metadata'].update({
            'refund_protection_offering': offer['id'],
            'refund_protection_products': ','.join(offer.get('product_offering_ids') or [])[:500],
            'refund_protection_premium': str(booking.booking_protect_price),
        })
    if booking.source == Cart.SOURCE_ONEBOX:
        from checkout import onebox

        # Partner / affiliate order owned by 1Boxoffice: booking_id is *its* booking, on purpose, so its
        # webhook confirms it (as when its create-payment-config made the intent). It emails the buyer
        # itself, so no Stripe receipt either (it never asked for one).
        params['metadata'].update(onebox.intent_metadata(cart))
        params.pop('receipt_email')
    return params


def _choose_refund_protection(cart: Cart, wanted: bool) -> None:
    """Record whether the customer took refund protection. Ticked but no longer on offer (the price
    changed, or the quote failed) → stop, rather than charge without the cover they chose."""
    if wanted:
        from checkout import refund_protection

        if not refund_protection.current_offer(cart):
            raise PaymentNotReady(
                'Refund protection is no longer available for this order. Untick it to continue.',
                'refund_protection_unavailable',
            )
    if cart.refund_protection_selected != wanted:
        cart.refund_protection_selected = wanted
        cart.save(update_fields=['refund_protection_selected', 'updated_at'])


@transaction.atomic
def start_payment(cart: Cart, *, refund_protection: bool = False) -> dict[str, Any]:
    """Payment step: the PaymentIntent to confirm in the browser (with the refund protection premium
    when ``refund_protection``). Raises PaymentNotReady, StripeNotConfigured or
    stripe.error.StripeError."""
    cart = Cart.objects.select_for_update().get(pk=cart.pk)
    onebox = None
    if cart.source == Cart.SOURCE_ONEBOX:
        from checkout import onebox

        # Partner / affiliate: 1Boxoffice's booking (its total, partner fee and commission), our copy
        # of it, paid with our Stripe PaymentIntent below.
        booking = onebox.prepare_payment(cart)
    else:
        _check_payable(cart)
        _choose_refund_protection(cart, refund_protection)
        booking = _booking_for(cart)
    if booking.status != Booking.STATUS_PENDING_PAYMENT:
        raise PaymentNotReady('This order has already been paid.', 'already_paid')

    account = stripe_account_for(booking.currency)
    if account is None:
        raise StripeNotConfigured('No Stripe keys are configured for checkout payments.')
    amount = to_minor_units(booking.total, booking.currency)
    from checkout.models import StripeCustomer
    customer = (StripeCustomer.objects.filter(user_id=booking.user_id, account=account.name)
                .exclude(customer_id='').first()) if booking.user_id else None

    params = _intent_params(booking, cart, amount)
    # Reuse an open intent for the same amount / currency / account (e.g. after a page reload).
    for payment in booking.payments.filter(
        stripe_account=account.name, amount=amount, currency=booking.currency, status__in=_OPEN_STATUSES
    ):
        intent = stripe.PaymentIntent.retrieve(payment.payment_intent_id, api_key=account.secret_key)
        if (intent.get('metadata') or {}).get('booking_id') != params['metadata'].get('booking_id'):
            continue  # made for an earlier 1Boxoffice booking of this cart (details changed since)
        if ((intent.get('metadata') or {}).get('refund_protection_offering') or '') != (
                params['metadata'].get('refund_protection_offering') or ''):
            continue  # made with the other refund protection choice
        apply_payment_intent(intent)
        if intent['status'] == 'succeeded':
            raise PaymentNotReady('This order has already been paid.', 'already_paid')
        if intent['status'] in _OPEN_STATUSES:
            if customer and not intent.get('customer'):
                intent = stripe.PaymentIntent.modify(intent['id'], customer=customer.customer_id, api_key=account.secret_key)
            if onebox and not cart.onebox_payment_started_at:
                onebox.record_payment(cart, intent['id'])
            return _start_payload(booking, account, intent, amount)

    if customer:
        params['customer'] = customer.customer_id
    intent = stripe.PaymentIntent.create(
        api_key=account.secret_key,
        idempotency_key=f'{booking.booking_no}:{amount}:{booking.currency}:{booking.payments.count()}',
        **params,
    )
    Payment.objects.create(
        booking=booking,
        stripe_account=account.name,
        payment_intent_id=intent['id'],
        amount=amount,
        currency=booking.currency,
        status=intent['status'],
    )
    _log(booking, 'payment_started', f'Stripe payment started ({account.name.upper()} account).',
         payment_intent_id=intent['id'], amount=amount)
    if onebox:
        onebox.record_payment(cart, intent['id'])  # 1Boxoffice's pending payment row (its webhook needs it)
    return _start_payload(booking, account, intent, amount)


def _start_payload(booking: Booking, account: StripeAccount, intent: Any, amount: int) -> dict[str, Any]:
    return {
        'booking_no': booking.booking_no,
        'payment_intent_id': intent['id'],
        'client_secret': intent['client_secret'],
        'publishable_key': account.publishable_key,
        'amount': str(booking.total),
        'amount_minor': amount,
        'currency': booking.currency,
        # The intent belongs to the signed-in customer's Stripe customer, so their saved cards
        # (My Account → Payment Methods) can pay it.
        'saved_cards': bool(intent.get('customer')),
    }


def _match_refund_protection(booking: Booking, intent: Any, payment: Payment) -> None:
    """Make the order's refund protection what the paid intent paid for. The customer can change the
    choice after an intent was made (another tab); the order then follows the intent actually paid."""
    metadata = intent.get('metadata') or {}
    offering = str(metadata.get('refund_protection_offering') or '')
    current = (booking.refund_protection or {}).get('offer') or {}
    if offering == str(current.get('id') or '') and (offering or not booking.booking_protect_price):
        return
    base = booking.ticket_price + booking.tax_fees + booking.delivery_fee
    if offering:
        premium = _money(metadata.get('refund_protection_premium'))
        offer = {**current, 'id': offering, 'premium': str(premium), 'currency': booking.currency,
                 'product_offering_ids': [p for p in str(metadata.get('refund_protection_products') or '').split(',') if p]}
        booking.refund_protection = {'offer': offer, 'status': 'pending', 'attempts': 0}
    else:
        premium = Decimal('0.00')
        booking.refund_protection = {}
    booking.booking_protect_price = premium
    booking.total = base + premium
    if to_minor_units(booking.total, booking.currency) != payment.amount:
        logger.error('booking %s: total %s after matching refund protection differs from the paid intent %s (%s)',
                     booking.booking_no, booking.total, payment.payment_intent_id, payment.amount)
    _log(booking, 'refund_protection_changed',
         f"Refund protection {'added' if offering else 'removed'} to match the payment made "
         f"({booking.currency} {booking.total}).", payment_intent_id=payment.payment_intent_id)


def apply_payment_intent(intent: Any) -> Booking | None:
    """Record a PaymentIntent's latest state (webhook or polling). A succeeded intent for the full
    amount marks the booking paid and the cart converted. Unknown intents are ignored."""
    intent_id = intent.get('id') if hasattr(intent, 'get') else None
    if not intent_id:
        return None
    with transaction.atomic():
        payment = Payment.objects.select_for_update().select_related('booking').filter(
            payment_intent_id=intent_id
        ).first()
        if payment is None:
            return None
        previous_status = payment.status
        status = str(intent.get('status') or payment.status)
        error = intent.get('last_payment_error') or {}
        payment.status = status
        payment.last_error = str(error.get('message') or '') if hasattr(error, 'get') else ''
        payment.save(update_fields=['status', 'last_error', 'updated_at'])

        booking = Booking.objects.select_for_update().get(pk=payment.booking_id)
        if status != previous_status and status in ('requires_payment_method', 'canceled') and payment.last_error:
            _log(booking, 'payment_failed', f'Payment not completed: {payment.last_error}', payment_intent_id=intent_id)
        received = int(intent.get('amount_received') or 0)
        currency = str(intent.get('currency') or '').upper()
        if (
            status == 'succeeded'
            and booking.status == Booking.STATUS_PENDING_PAYMENT
            and received >= payment.amount
            and currency == payment.currency.upper()
        ):
            if booking.source != Cart.SOURCE_ONEBOX:
                _match_refund_protection(booking, intent, payment)
            booking.status = Booking.STATUS_PAID
            booking.paid_at = timezone.now()
            booking.save(update_fields=['status', 'paid_at', 'booking_protect_price', 'total',
                                        'refund_protection', 'updated_at'])
            Cart.objects.filter(pk=booking.cart_id).update(status=Cart.STATUS_CONVERTED, updated_at=timezone.now())
            from api.services.inventory_invalidation import invalidate_event_inventory
            invalidate_event_inventory(booking.event_id)
            _log(booking, 'paid', f'Payment received: {currency} {received / 100:.2f}.', payment_intent_id=intent_id)
            if booking.source == Cart.SOURCE_ONEBOX:
                # 1Boxoffice's own Stripe webhook (metadata.booking_id) confirms its booking, emails the
                # buyer and notifies the partner. Nothing is booked or sent from here.
                return booking
            from checkout.booking import send_order_received  # avoid an import cycle

            send_order_received(booking)  # after commit, in the background
            if booking.booking_protect_price and (booking.refund_protection or {}).get('offer'):
                from checkout.refund_protection import schedule_sale  # avoid an import cycle

                schedule_sale(booking.pk)  # issue the refund protection policy
            if booking.source == Cart.SOURCE_LISTING:
                # A customer listing: no SeatsBrokers booking. Record the sale and hold the seller's card.
                from listings.sales import record_sale  # avoid an import cycle

                record_sale(booking)
            else:
                from checkout.booking import schedule_booking  # avoid an import cycle

                schedule_booking(booking.pk)
        elif status == 'succeeded' and booking.status == Booking.STATUS_PENDING_PAYMENT:
            logger.error(
                'payment %s succeeded for %s %s but booking %s expects %s %s',
                intent_id, received, currency, booking.booking_no, payment.amount, payment.currency,
            )
        return booking


# Backstop for orders whose payment nobody re-checks: the buyer closed the tab after paying, or the
# Stripe webhook is late / not set up. process_bookings (every minute) asks Stripe about them.
RECHECK_AFTER = timedelta(minutes=2)       # the confirmation page usually catches it first
RECHECK_EVERY = timedelta(minutes=10)      # per order, so abandoned payments don't hammer Stripe
RECHECK_WINDOW = timedelta(hours=24)       # PaymentIntents left unpaid longer are given up on
_UNSETTLED_STATUSES = _OPEN_STATUSES | {'processing'}


def recheck_pending_payments(now=None, limit: int = 50) -> list[tuple[str, str]]:
    """Re-read from Stripe the open payments of orders still awaiting payment (2 min – 24 h old, each
    at most every 10 min). A payment that went through marks the order paid exactly as the webhook
    would (for a 1Boxoffice partner order, only our copy: 1Boxoffice's webhook confirms its booking).
    Returns (order number, new status) for each order whose status changed."""
    now = now or timezone.now()
    due = (
        Booking.objects.filter(
            status=Booking.STATUS_PENDING_PAYMENT,
            created_at__gte=now - RECHECK_WINDOW,
            created_at__lte=now - RECHECK_AFTER,
            payments__status__in=_UNSETTLED_STATUSES,
        )
        .distinct()
        .order_by('created_at')
    )
    changed = []
    for booking in due[:limit * 4]:
        if len(changed) >= limit:
            break
        throttle_key = f'checkout:payment-recheck:{booking.pk}'
        if not cache.add(throttle_key, 1, int(RECHECK_EVERY.total_seconds())):
            continue  # checked within the last 10 minutes
        refreshed = refresh_booking(booking)
        if refreshed.status != Booking.STATUS_PENDING_PAYMENT:
            changed.append((refreshed.booking_no, refreshed.status))
    return changed


def _log(booking: Booking, kind: str, message: str, **data: Any) -> None:
    from checkout.booking import log_event  # avoid an import cycle

    log_event(booking, kind, message, **data)


def refresh_booking(booking: Booking) -> Booking:
    """While a booking awaits payment, ask Stripe about its latest open payment — so the
    confirmation page is right even if the webhook is late or not set up (e.g. locally)."""
    if booking.status != Booking.STATUS_PENDING_PAYMENT:
        return booking
    payment = booking.payments.exclude(status__in=_FINAL_STATUSES).first()
    account = stripe_account(payment.stripe_account) if payment else None
    if payment is None or account is None:
        return booking
    try:
        intent = stripe.PaymentIntent.retrieve(payment.payment_intent_id, api_key=account.secret_key)
    except stripe.error.StripeError as exc:
        logger.warning('could not refresh payment %s: %s', payment.payment_intent_id, exc)
        return booking
    return apply_payment_intent(intent) or booking


def _delivery(booking: Booking) -> dict | None:
    from checkout.supplier_webhooks import delivery_payload  # avoid an import cycle

    return delivery_payload(booking)


def booking_payload(booking: Booking) -> dict[str, Any]:
    """GET /api/cart/<id>/booking/ — what the confirmation page shows."""
    payment = booking.payments.first()
    return {
        'booking_no': booking.booking_no,
        'status': booking.status,
        'email': booking.email,
        'first_name': booking.first_name,
        'last_name': booking.last_name,
        'dialing_code': booking.dialing_code,
        'mobile': booking.mobile,
        'created_at': booking.created_at.isoformat().replace('+00:00', 'Z') if booking.created_at else None,
        'quantity': booking.quantity,
        'currency': booking.currency,
        'ticket_price': str(booking.ticket_price),
        'tax_fees': str(booking.tax_fees + booking.delivery_fee),
        'booking_protect_price': str(booking.booking_protect_price),
        'total': str(booking.total),
        'event': booking.event_snapshot,
        'ticket': booking.ticket_snapshot,
        'paid_at': booking.paid_at.isoformat().replace('+00:00', 'Z') if booking.paid_at else None,
        'confirmed_at': booking.confirmed_at.isoformat().replace('+00:00', 'Z') if booking.confirmed_at else None,
        'supplier_booking_no': booking.supplier_booking_no,
        'refunded_at': booking.refunded_at.isoformat().replace('+00:00', 'Z') if booking.refunded_at else None,
        'delivery': _delivery(booking),
        'payment': {
            'status': payment.status if payment else None,
            'error': payment.last_error if payment else '',
        },
    }
