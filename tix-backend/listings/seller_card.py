"""The seller's guarantee card (Stripe card pre-authorisation).

When listing, the seller saves a card (a SetupIntent for off-session use, on the checkout Stripe
account for the listing's currency; Stripe stores the card, we keep its id and last four digits).
Nothing is charged then. When the tickets sell, the sale value is *held* on that card (a
PaymentIntent with ``capture_method=manual``). An admin releases the hold once the tickets are
delivered, or charges it (in full or part) if the seller doesn't deliver. Card holds expire after
about a week, so a hold can be placed again while delivery is still to come.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from decimal import Decimal

import stripe
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from checkout.payments import to_minor_units
from checkout.saved_cards import account_for, card_summary, customer_for, owned_method
from notifications.services import send as send_email

from .emails import hold_failed
from .models import Listing, ListingSale

logger = logging.getLogger(__name__)


class CardError(Exception):
    """Stripe refused or couldn't be reached. The message is safe to show."""


def _message(exc: Exception, fallback: str) -> str:
    return (getattr(exc, 'user_message', None) or str(exc) or fallback)[:500]


# Saving the card ------------------------------------------------------------------------------

def start_setup(user, currency: str) -> dict:
    """A SetupIntent for an off-session card on the account for ``currency``."""
    account = account_for(currency)
    row = customer_for(user, account, create=True)
    intent = stripe.SetupIntent.create(
        customer=row.customer_id, payment_method_types=['card'], usage='off_session',
        metadata={'purpose': 'listing_guarantee', 'user_id': str(user.pk), 'source': settings.STRIPE_PAYMENT_SOURCE},
        api_key=account.secret_key,
    )
    return {'setup_intent_id': intent.id, 'client_secret': intent.client_secret,
            'publishable_key': account.publishable_key, 'currency': currency.upper()}


def saved_cards(user, currency: str) -> list[dict]:
    account = account_for(currency)
    row = customer_for(user, account)
    if not row:
        return []
    methods = stripe.PaymentMethod.list(customer=row.customer_id, type='card', limit=20, api_key=account.secret_key)
    return [card_summary(method) for method in methods.data]


def attach_to_listing(listing: Listing, user, payment_method_id: str) -> None:
    """Check the card belongs to the seller (on the account for the listing's currency) and keep
    a reference to it. Raises NotFound for someone else's card."""
    account = account_for(listing.currency)
    _, method = owned_method(user, account, payment_method_id)
    card = method.get('card') or {}
    listing.card_account = account.name
    listing.card_payment_method_id = method['id']
    listing.card_brand = str(card.get('brand') or '')[:20]
    listing.card_last4 = str(card.get('last4') or '')[:4]
    listing.card_exp_month = card.get('exp_month')
    listing.card_exp_year = card.get('exp_year')


def card_payload(listing: Listing) -> dict | None:
    if not listing.card_payment_method_id:
        return None
    return {'brand': listing.card_brand, 'last4': listing.card_last4,
            'exp_month': listing.card_exp_month, 'exp_year': listing.card_exp_year}


# The hold -------------------------------------------------------------------------------------

def _account(listing: Listing):
    from checkout.payments import stripe_account
    account = stripe_account(listing.card_account) if listing.card_account else None
    return account or account_for(listing.currency)


def place_hold(sale: ListingSale) -> ListingSale:
    """Hold the sale value on the seller's card (off-session; the seller isn't there). Records a
    failure instead of raising, so the order itself is never affected."""
    listing = sale.listing
    if not listing.card_payment_method_id:
        return _hold_failed(sale, 'The listing has no guarantee card.')
    account = _account(listing)
    customer = customer_for(listing.user, account)
    if customer is None:
        return _hold_failed(sale, 'The seller has no Stripe customer for this card.')
    sale.hold_attempts += 1
    try:
        intent = stripe.PaymentIntent.create(
            amount=to_minor_units(sale.amount, sale.currency), currency=sale.currency.lower(),
            customer=customer.customer_id, payment_method=listing.card_payment_method_id,
            capture_method='manual', off_session=True, confirm=True,
            description=f'1BoxOffice seller guarantee · listing {listing.public_ref} · order {sale.booking.booking_no}',
            metadata={'purpose': 'listing_guarantee', 'listing_ref': listing.public_ref,
                      'booking_no': sale.booking.booking_no, 'source': settings.STRIPE_PAYMENT_SOURCE},
            idempotency_key=f'listing-hold:{sale.pk}:{sale.hold_attempts}',
            api_key=account.secret_key,
        )
    except stripe.error.StripeError as exc:
        logger.warning('seller hold failed for sale %s', sale.pk, exc_info=True)
        return _hold_failed(sale, _message(exc, 'The card was declined.'))
    if intent.get('status') != 'requires_capture':
        return _hold_failed(sale, f'Stripe returned "{intent.get("status")}" instead of a hold.', intent_id=intent.get('id'))
    now = timezone.now()
    sale.hold_status = ListingSale.HOLD_AUTHORIZED
    sale.hold_payment_intent_id = intent['id']
    sale.hold_amount = sale.amount
    sale.hold_authorized_at = now
    sale.hold_expires_at = now + timedelta(days=settings.LISTING_HOLD_DAYS)
    sale.hold_error = ''
    sale.save()
    _log(sale, 'seller_hold', f'Held {sale.currency} {sale.amount} on the seller\'s card '
                              f'({listing.card_brand} ···· {listing.card_last4}).', payment_intent_id=intent['id'])
    return sale


def _hold_failed(sale: ListingSale, reason: str, intent_id: str | None = None) -> ListingSale:
    sale.hold_status = ListingSale.HOLD_FAILED
    sale.hold_error = reason[:500]
    if intent_id:
        sale.hold_payment_intent_id = intent_id
    sale.save()
    _log(sale, 'attention', f'Seller card hold failed: {reason}')
    hold_failed(sale, reason)
    return sale


def release_hold(sale: ListingSale, actor) -> ListingSale:
    if sale.hold_status != ListingSale.HOLD_AUTHORIZED:
        raise CardError('There is no active hold to release.')
    try:
        stripe.PaymentIntent.cancel(sale.hold_payment_intent_id, api_key=_account(sale.listing).secret_key)
    except stripe.error.StripeError as exc:
        raise CardError(_message(exc, 'Stripe couldn’t release the hold.')) from exc
    sale.hold_status = ListingSale.HOLD_RELEASED
    sale.save(update_fields=['hold_status', 'updated_at'])
    _log(sale, 'seller_hold', f'Seller card hold released by {actor.email}.')
    return sale


def capture_hold(sale: ListingSale, amount: Decimal, actor, reason: str = '') -> ListingSale:
    """Charge the seller (e.g. tickets not delivered): up to the amount held."""
    if sale.hold_status != ListingSale.HOLD_AUTHORIZED:
        raise CardError('There is no active hold to charge.')
    if not (Decimal('0') < amount <= sale.hold_amount):
        raise CardError(f'The amount must be more than 0 and at most {sale.currency} {sale.hold_amount}.')
    try:
        stripe.PaymentIntent.capture(sale.hold_payment_intent_id, amount_to_capture=to_minor_units(amount, sale.currency),
                                     api_key=_account(sale.listing).secret_key)
    except stripe.error.StripeError as exc:
        raise CardError(_message(exc, 'Stripe couldn’t charge the card.')) from exc
    sale.hold_status = ListingSale.HOLD_CAPTURED
    sale.captured_amount = amount
    sale.captured_at = timezone.now()
    sale.save(update_fields=['hold_status', 'captured_amount', 'captured_at', 'updated_at'])
    _log(sale, 'seller_hold', f'Seller charged {sale.currency} {amount} by {actor.email}' + (f': {reason}' if reason else '.'))
    _email_seller_charged(sale, amount, reason)
    return sale


def _email_seller_charged(sale: ListingSale, amount: Decimal, reason: str) -> None:
    """Tell the seller we took money from their card, and why."""
    listing = sale.listing
    context = {'sale': sale, 'listing': listing, 'event': listing.event_snapshot.get('match_name') or 'your event',
               'currency': sale.currency, 'amount': amount, 'reason': reason}
    try:
        send_email('listing.seller_charged', [listing.user.email], context=context,
                   listing=listing, user=listing.user, ref=f'sale:{sale.pk}', idempotency_key=f'sale:{sale.pk}:charged')
    except Exception:  # noqa: BLE001 — the charge stands; the outbox retries delivery
        logger.exception('charged email for sale %s failed', sale.pk)


def renew_hold(sale: ListingSale, actor) -> ListingSale:
    """Place the hold again (it failed, or is about to expire while delivery is still due)."""
    if sale.hold_status in (ListingSale.HOLD_CAPTURED, ListingSale.HOLD_RELEASED):
        raise CardError('This hold is finished.')
    if sale.hold_status == ListingSale.HOLD_AUTHORIZED:
        try:
            stripe.PaymentIntent.cancel(sale.hold_payment_intent_id, api_key=_account(sale.listing).secret_key)
        except stripe.error.StripeError:
            logger.warning('could not cancel old hold %s', sale.hold_payment_intent_id, exc_info=True)
    _log(sale, 'seller_hold', f'Seller card hold placed again by {actor.email}.')
    return place_hold(sale)


class _System:
    pk = 'system'
    email = 'automatic renewal'


RENEW_BEFORE = timedelta(days=1)


def renew_expiring_holds(now=None) -> list[tuple[str, str]]:
    """Holds last about a week, but delivery can be weeks away: place a new hold a day before the
    old one lapses while the tickets are still to be delivered (run every minute by
    process_bookings). Returns (order, new hold status) per renewal."""
    now = now or timezone.now()
    due = ListingSale.objects.select_related('listing__user', 'booking').filter(
        hold_status=ListingSale.HOLD_AUTHORIZED, delivery_status=ListingSale.DELIVERY_PENDING,
        hold_expires_at__lte=now + RENEW_BEFORE)
    results = []
    for sale in due:
        sale = renew_hold(sale, _System())
        results.append((sale.booking.booking_no, sale.hold_status))
    return results


def refresh_hold(sale: ListingSale) -> ListingSale:
    """Read the hold's state from Stripe (it may have expired or been cancelled there)."""
    if sale.hold_status != ListingSale.HOLD_AUTHORIZED or not sale.hold_payment_intent_id:
        return sale
    try:
        intent = stripe.PaymentIntent.retrieve(sale.hold_payment_intent_id, api_key=_account(sale.listing).secret_key)
    except stripe.error.StripeError:
        return sale
    if intent.get('status') == 'canceled':
        sale.hold_status = ListingSale.HOLD_EXPIRED
        sale.save(update_fields=['hold_status', 'updated_at'])
    elif intent.get('status') == 'succeeded':
        sale.hold_status = ListingSale.HOLD_CAPTURED
        sale.captured_amount = Decimal(intent.get('amount_received') or 0) / 100
        sale.save(update_fields=['hold_status', 'captured_amount', 'updated_at'])
    return sale


def _log(sale: ListingSale, kind: str, message: str, **data) -> None:
    from checkout.booking import log_event
    log_event(sale.booking, kind, message, listing=sale.listing.public_ref, **data)


def place_hold_after_commit(sale_id: int) -> None:
    """Place the hold once the payment's transaction commits, off the request thread."""
    import threading

    from django.db import close_old_connections

    def run():
        try:
            sale = ListingSale.objects.select_related('listing__user', 'booking').get(pk=sale_id)
            place_hold(sale)
        except Exception:  # noqa: BLE001 — the admin can place it again from the dashboard
            logger.exception('placing seller hold for sale %s failed', sale_id)

    def run_in_thread():
        try:
            run()
        finally:
            close_old_connections()  # the thread's own DB connection

    if getattr(settings, 'BOOKING_RUN_IN_BACKGROUND', True):
        transaction.on_commit(lambda: threading.Thread(target=run_in_thread, daemon=True).start())
    else:
        transaction.on_commit(run)
