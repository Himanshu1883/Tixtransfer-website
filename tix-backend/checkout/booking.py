"""Booking paid orders with SeatsBrokers (checkout phase 4).

After Stripe reports the payment (``payments.apply_payment_intent`` → ``schedule_booking``):

1. **Claim** the order: ``paid`` → ``booking`` under a row lock, so the webhook, the confirmation
   page and the retry job can never book the same order twice.
2. **Hold**: use the cart's hold, or hold the tickets again if it ran out (e.g. a slow 3-D Secure).
   A new hold that costs more than the customer paid fails the booking.
3. **Book**: SeatsBrokers ``order/create`` with our reference as ``externalOrderId``. Never retried
   blindly: from the second attempt we first look the order up (``order/order-history``), so a
   timed-out call that did go through is picked up instead of booking again.
4. **Record**: SeatsBrokers' ``booking_no`` (1BX…) stored, team alerted, and our status set from
   SeatsBrokers' own ``booking_status`` (read back from order-history): ``Pending`` → *awaiting seller
   confirmation* (re-checked every 15 min by the job), ``Confirmed`` → *confirmed* + the customer's
   confirmation email, ``Cancelled`` / ``Rejected`` → failed + refund.
5. **Attendees**: ``update-attendee`` when the event asked for attendee details (retried by the job
   if it fails — the booking stands).

SeatsBrokers said no (sold out, price up, rejected) → ``failed``, the payment is **refunded**, and the
customer and team are told. SeatsBrokers unreachable → back to ``paid`` and retried with back-off
(``process_bookings``, every minute); after the last attempt it's failed and refunded the same way.

Everything is behind ``settings.SEATSBROKERS_BOOKING_ENABLED`` (off by default): while it's off no
SeatsBrokers order is ever created and paid orders simply stay ``paid``.
"""

from __future__ import annotations

import logging
import threading
from datetime import timedelta
from decimal import Decimal
from typing import Any

import stripe
from django.conf import settings
from django.db import close_old_connections, transaction
from django.utils import timezone

from api.services.seatsbrokers import (
    SeatsBrokersClient,
    SeatsBrokersError,
    SeatsBrokersRejected,
    parse_api_datetime,
)
from checkout.models import Booking, BookingEvent, Cart
from checkout.partners import booking_api_key, make_client
from notifications.registry import label
from notifications.models import EmailMessage
from notifications.services import send as send_email, send_later, team_recipients

logger = logging.getLogger(__name__)

# Waits between attempts while SeatsBrokers is unreachable; after the last one the order fails.
RETRY_DELAYS = (timedelta(minutes=1), timedelta(minutes=2), timedelta(minutes=5),
                timedelta(minutes=10), timedelta(minutes=15))
MAX_ATTEMPTS = len(RETRY_DELAYS) + 1
# A booking left in "booking" this long (process died mid-call) is handed back to the retry job.
STALE_BOOKING_AFTER = timedelta(minutes=10)
# A hold this close to expiry is renewed before booking.
HOLD_SAFETY_MARGIN = timedelta(seconds=45)


class BookingFailed(Exception):
    """SeatsBrokers can't book this order (sold out, price went up…). The message is for people."""


def booking_enabled() -> bool:
    return bool(getattr(settings, 'SEATSBROKERS_BOOKING_ENABLED', False))


def log_event(booking: Booking, kind: str, message: str, **data: Any) -> None:
    BookingEvent.objects.create(booking=booking, kind=kind, message=message[:500], data=data)


# --------------------------------------------------------------------------------------------
# Triggering
# --------------------------------------------------------------------------------------------

def schedule_booking(booking_id: int) -> None:
    """Book a just-paid order once the surrounding transaction commits — in a background thread
    (so the Stripe webhook / confirmation page answer straight away), or inline when configured.
    No-op while booking is switched off."""
    if not booking_enabled():
        return

    def run() -> None:
        try:
            book_paid_order(booking_id)
        except Exception:  # noqa: BLE001 — the retry job picks it up
            logger.exception('booking of %s failed', booking_id)

    def run_in_thread() -> None:
        try:
            run()
        finally:
            close_old_connections()  # the thread's own DB connection

    if getattr(settings, 'BOOKING_RUN_IN_BACKGROUND', True):
        transaction.on_commit(lambda: threading.Thread(target=run_in_thread, daemon=True).start())
    else:
        transaction.on_commit(run)


def _claim(booking_id: int, *, force: bool = False) -> Booking | None:
    now = timezone.now()
    with transaction.atomic():
        booking = Booking.objects.select_for_update().filter(pk=booking_id).first()
        if booking is None or booking.status != Booking.STATUS_PAID or booking.source != Cart.SOURCE_SEATSBROKERS:
            return None  # customer-listing orders are never booked with SeatsBrokers
        if not force and booking.next_booking_attempt_at and booking.next_booking_attempt_at > now:
            return None
        booking.status = Booking.STATUS_BOOKING
        booking.booking_attempts += 1
        booking.next_booking_attempt_at = None
        booking.save(update_fields=['status', 'booking_attempts', 'next_booking_attempt_at', 'updated_at'])
        log_event(booking, 'booking_started', f'Booking with SeatsBrokers (attempt {booking.booking_attempts}).')
        return booking


# --------------------------------------------------------------------------------------------
# Booking
# --------------------------------------------------------------------------------------------

def book_paid_order(booking_id: int, *, force: bool = False) -> Booking | None:
    """Take one paid order through to confirmed (or failed + refunded). ``force`` ignores the
    retry back-off (admin "Retry booking"). Returns the booking when an attempt was made."""
    if not booking_enabled():
        return None
    booking = _claim(booking_id, force=force)
    if booking is None:
        return None
    # Partner orders are booked with the partner's api_key (the same key that placed the hold).
    client = _client_for(booking)
    try:
        order = _existing_order(booking, client) if booking.booking_attempts > 1 else None
        if order is None:
            order = client.create_order(_order_payload(booking, _live_hold_id(booking, client)))
    except (BookingFailed, SeatsBrokersRejected) as exc:
        fail_booking(booking, str(exc))
        return booking
    except SeatsBrokersError as exc:
        _retry_later(booking, client, str(exc))
        return booking

    _record_order(booking, order, client)
    sync_attendees(booking, client)
    return booking


def _client_for(booking: Booking) -> SeatsBrokersClient:
    """Our SeatsBrokers client — or, for a partner checkout, one using the partner's api_key."""
    return make_client(SeatsBrokersClient, booking_api_key(booking))


def _existing_order(booking: Booking, client: SeatsBrokersClient) -> dict | None:
    """After an attempt that may have gone through: the SeatsBrokers order with our reference."""
    orders = client.find_orders(booking.booking_no)
    if orders:
        log_event(booking, 'supplier_order_found', 'Found the SeatsBrokers order from an earlier attempt.',
                  supplier_booking_no=orders[0].get('booking_no'))
        return orders[0]
    return None


def _live_hold_id(booking: Booking, client: SeatsBrokersClient) -> str:
    """The cart's hold if it's still valid, otherwise a new hold at no more than the paid price."""
    cart = Cart.objects.get(pk=booking.cart_id)
    now = timezone.now()
    if cart.hold_id and cart.hold_expires_at and cart.hold_expires_at > now + HOLD_SAFETY_MARGIN:
        return cart.hold_id
    try:
        hold = client.hold_tickets(cart.ticket_id, cart.quantity)
    except SeatsBrokersRejected as exc:
        raise BookingFailed(f'The tickets are no longer available ({exc}).') from exc
    price = hold.get('price') if isinstance(hold.get('price'), dict) else {}
    new_total = Decimal(str(price.get('total') or '0'))
    # What was paid for the tickets: the refund protection premium goes to the insurer, not the seller.
    paid_for_tickets = booking.total - (booking.booking_protect_price or Decimal('0'))
    if new_total > paid_for_tickets + Decimal('0.01'):
        raise BookingFailed(f'The seller now charges {new_total} {price.get("currency") or ""} (paid {paid_for_tickets}).')
    cart.hold_id = str(hold['hold_id'])
    cart.hold_expires_at = parse_api_datetime(hold.get('expiry')) or (now + timedelta(minutes=10))
    cart.held_at = now
    cart.save(update_fields=['hold_id', 'hold_expires_at', 'held_at', 'updated_at'])
    log_event(booking, 'rehold', 'The reservation had run out; tickets held again.', hold_id=cart.hold_id)
    return cart.hold_id


def _order_payload(booking: Booking, hold_id: str) -> dict:
    return {
        'hold_id': hold_id,
        'first_name': booking.first_name,
        'last_name': booking.last_name,
        'email': booking.email,
        'phone': f'{booking.dialing_code}{booking.mobile}',
        'externalOrderId': booking.booking_no,
        'externalOrderStatus': 'Confirmed',
    }


# SeatsBrokers booking_status values (order/order-history).
_SUPPLIER_CONFIRMED = {'confirmed', 'completed', 'delivered', 'fulfilled'}
_SUPPLIER_CANCELLED = {'cancelled', 'canceled', 'rejected', 'declined', 'failed', 'refunded'}
_CLOSED_STATUSES = (Booking.STATUS_FAILED, Booking.STATUS_REFUNDED, Booking.STATUS_CANCELLED)
_DELIVERED_STATUSES = (Booking.STATUS_PARTIALLY_FULFILLED, Booking.STATUS_FULFILLED)
# How often an order awaiting the seller's confirmation is re-checked with SeatsBrokers.
SUPPLIER_CHECK_EVERY = timedelta(minutes=15)


def _record_order(booking: Booking, order: dict, client: SeatsBrokersClient) -> None:
    """SeatsBrokers created the order: store its number, then set our status from SeatsBrokers'
    own booking_status. order/create doesn't return one, so it's read back from order-history —
    never assumed (a new order is usually "Pending" until the seller confirms it)."""
    booking.supplier_booking_no = str(order.get('booking_no') or '')
    booking.supplier_response = order
    booking.supplier_error = ''
    booking.save(update_fields=['supplier_booking_no', 'supplier_response', 'supplier_error', 'updated_at'])
    log_event(booking, 'supplier_order_created', f'SeatsBrokers order {booking.supplier_booking_no} created.')
    _send(booking, 'order.team_alert', _team_inbox('order.team_alert'), email_context(booking))

    status = str(order.get('booking_status') or '')
    if not status:
        try:
            found = client.find_orders(booking.booking_no)
        except SeatsBrokersError:
            found = []
        status = str((found[0] if found else {}).get('booking_status') or 'Pending')
    apply_supplier_status(booking, status)


def apply_supplier_status(booking: Booking, supplier_status: str) -> None:
    """Our status follows SeatsBrokers' booking_status: Confirmed → confirmed (customer gets the
    confirmation email); Cancelled / Rejected → failed + refund; anything else (Pending) → awaiting
    the seller's confirmation, re-checked by process_bookings."""
    supplier_status = (supplier_status or 'Pending').strip()
    previous_supplier, previous_status = booking.supplier_status, booking.status
    booking.supplier_status = supplier_status
    booking.supplier_checked_at = timezone.now()
    booking.save(update_fields=['supplier_status', 'supplier_checked_at', 'updated_at'])
    if supplier_status != previous_supplier:
        log_event(booking, 'supplier_status', f'SeatsBrokers status: {supplier_status}.')

    key = supplier_status.lower()
    if previous_status in _CLOSED_STATUSES:
        # Already failed / refunded / cancelled on our side: never re-open it automatically.
        if key in _SUPPLIER_CONFIRMED and supplier_status != previous_supplier:
            log_event(booking, 'attention', f'SeatsBrokers reports "{supplier_status}" but this order is '
                      f'{booking.get_status_display().lower()} here — check with SeatsBrokers.')
        return
    if previous_status in _DELIVERED_STATUSES and key not in _SUPPLIER_CANCELLED:
        return  # tickets already delivered: a later "Confirmed" / "Pending" doesn't step back
    if key in _SUPPLIER_CONFIRMED:
        if previous_status != Booking.STATUS_CONFIRMED:
            booking.status = Booking.STATUS_CONFIRMED
            booking.confirmed_at = timezone.now()
            booking.save(update_fields=['status', 'confirmed_at', 'updated_at'])
            log_event(booking, 'confirmed', f'Booking confirmed by SeatsBrokers ({booking.supplier_booking_no}).')
            context = email_context(booking)
            _send(booking, 'order.confirmed', [booking.email] if booking.email else [], context)
    elif key in _SUPPLIER_CANCELLED:
        if previous_status not in (Booking.STATUS_FAILED, Booking.STATUS_REFUNDED):
            fail_booking(booking, f'SeatsBrokers {supplier_status.lower()} the order {booking.supplier_booking_no}.')
    elif previous_status != Booking.STATUS_AWAITING_CONFIRMATION:
        booking.status = Booking.STATUS_AWAITING_CONFIRMATION
        booking.confirmed_at = None
        booking.save(update_fields=['status', 'confirmed_at', 'updated_at'])
        log_event(booking, 'awaiting_confirmation', 'Booked — waiting for the seller to confirm.')


def check_supplier_status(booking: Booking, client: SeatsBrokersClient | None = None) -> str | None:
    """Re-read a booked order's status from SeatsBrokers (order/order-history by our reference) and
    apply it. Read-only at SeatsBrokers. Returns the status, or None if it couldn't be read."""
    if not booking.supplier_booking_no:
        return None
    try:
        found = (client or _client_for(booking)).find_orders(booking.booking_no)
    except SeatsBrokersError as exc:
        log_event(booking, 'supplier_check_failed', f'Could not read the SeatsBrokers status: {exc}')
        return None
    if not found:
        log_event(booking, 'supplier_check_failed', 'SeatsBrokers returned no order for this reference.')
        return None
    apply_supplier_status(booking, str(found[0].get('booking_status') or 'Pending'))
    return booking.supplier_status


def _retry_later(booking: Booking, client: SeatsBrokersClient, error: str) -> None:
    if booking.booking_attempts >= MAX_ATTEMPTS:
        # Last chance: did one of the attempts go through after all?
        try:
            order = _existing_order(booking, client)
        except SeatsBrokersError:
            order = None
        if order:
            _record_order(booking, order, client)
            sync_attendees(booking, client)
            return
        fail_booking(booking, f'SeatsBrokers could not be reached after {booking.booking_attempts} attempts ({error}).')
        return
    delay = RETRY_DELAYS[booking.booking_attempts - 1]
    booking.status = Booking.STATUS_PAID
    booking.supplier_error = error[:2000]
    booking.next_booking_attempt_at = timezone.now() + delay
    booking.save(update_fields=['status', 'supplier_error', 'next_booking_attempt_at', 'updated_at'])
    log_event(booking, 'booking_retry', f'SeatsBrokers unavailable — retrying in {int(delay.total_seconds() // 60)} min.',
              error=error[:500])


def sync_attendees(booking: Booking, client: SeatsBrokersClient | None = None) -> bool:
    """Send the attendee details to SeatsBrokers (when the event asked for them)."""
    tickets = [{key: value for key, value in attendee.items() if value} for attendee in booking.attendees or []]
    if booking.attendees_synced_at or not booking.supplier_booking_no or not any(tickets):
        return True
    try:
        (client or _client_for(booking)).update_attendees(booking.supplier_booking_no, tickets)
    except SeatsBrokersError as exc:
        log_event(booking, 'attendees_failed', 'Attendee details not sent yet — will retry.', error=str(exc)[:500])
        return False
    booking.attendees_synced_at = timezone.now()
    booking.save(update_fields=['attendees_synced_at', 'updated_at'])
    log_event(booking, 'attendees_sent', f'Attendee details sent for {len(tickets)} ticket(s).')
    return True


# --------------------------------------------------------------------------------------------
# Failure → refund
# --------------------------------------------------------------------------------------------

def fail_booking(booking: Booking, reason: str) -> None:
    booking.status = Booking.STATUS_FAILED
    booking.supplier_error = reason[:2000]
    booking.next_booking_attempt_at = None
    booking.save(update_fields=['status', 'supplier_error', 'next_booking_attempt_at', 'updated_at'])
    log_event(booking, 'failed', f'Booking failed: {reason}')
    # The failure emails say whether the refund went through; no separate refund emails.
    refunded = refund_booking(booking, reason='Tickets could not be booked', notify=False)
    _send_failure_emails(booking, reason, refunded=refunded)


def refund_booking(booking: Booking, *, reason: str, by: str = 'system', notify: bool = True) -> bool:
    """Refund the order's Stripe payment in full. True when the money is (now) refunded. With
    ``notify`` the customer gets the refund email, and the team an alert if it fails."""
    from checkout.payments import stripe_account  # avoid an import cycle

    if booking.status == Booking.STATUS_REFUNDED:
        return True
    if booking.source == Cart.SOURCE_ONEBOX:
        # Owned by 1Boxoffice (its booking, commission and emails): refund it in the 1Boxoffice admin,
        # which refunds the PaymentIntent recorded by create-payment (same Stripe account).
        log_event(booking, 'refund_failed', '1Boxoffice order — refund it in the 1Boxoffice admin.', by=by)
        return False
    payment = booking.payments.filter(status='succeeded').first()
    account = stripe_account(payment.stripe_account) if payment else None
    if payment is None or account is None:
        log_event(booking, 'refund_failed', 'No captured Stripe payment to refund.', by=by)
        if notify:
            _refund_failed_alert(booking, 'No captured Stripe payment to refund.', by)
        return False
    try:
        refund = stripe.Refund.create(
            api_key=account.secret_key,
            payment_intent=payment.payment_intent_id,
            metadata={'order_id': booking.booking_no, 'reason': reason[:400]},
            idempotency_key=f'refund-{booking.booking_no}',
        )
    except stripe.error.StripeError as exc:
        log_event(booking, 'refund_failed', f'Stripe refund failed: {exc}', by=by)
        if notify:
            _refund_failed_alert(booking, f'Stripe refund failed: {exc}', by)
        return False
    booking.status = Booking.STATUS_REFUNDED
    booking.refunded_at = timezone.now()
    booking.save(update_fields=['status', 'refunded_at', 'updated_at'])
    log_event(booking, 'refunded', f'Refunded {booking.currency} {booking.total} ({reason}).',
              refund_id=refund.get('id'), by=by)
    if notify:
        _send_refunded(booking)
    return True


def mark_refunded_from_stripe(payment_intent_id: str) -> None:
    """A refund made in the Stripe dashboard (charge.refunded webhook)."""
    booking = Booking.objects.filter(payments__payment_intent_id=payment_intent_id).first()
    if booking and booking.status != Booking.STATUS_REFUNDED:
        booking.status = Booking.STATUS_REFUNDED
        booking.refunded_at = timezone.now()
        booking.save(update_fields=['status', 'refunded_at', 'updated_at'])
        log_event(booking, 'refunded', 'Refunded in Stripe.')
        if booking.source != Cart.SOURCE_ONEBOX:  # 1Boxoffice emails its own buyers
            _send_refunded(booking)


# --------------------------------------------------------------------------------------------
# Emails (recipients follow settings: with EMAIL_TEST_RECIPIENT set, everything goes only there)
# --------------------------------------------------------------------------------------------

def _team_inbox(key: str) -> list[str]:
    """The recipients set for this email in Admin → Emails, else ORDER_ALERT_EMAIL."""
    return team_recipients(key, [settings.ORDER_ALERT_EMAIL or settings.EMAIL_TEST_RECIPIENT])


def email_context(booking: Booking) -> dict[str, Any]:
    event = booking.event_snapshot if isinstance(booking.event_snapshot, dict) else {}
    ticket = booking.ticket_snapshot if isinstance(booking.ticket_snapshot, dict) else {}
    start = parse_api_datetime(event.get('match_date'))
    seat = ' · '.join(p for p in (
        ticket.get('category') or ticket.get('seat_category'),
        f"Block {ticket['block']}" if ticket.get('block') else '',
        f"Row {ticket['row']}" if ticket.get('row') else '',
    ) if p)
    return {
        'booking': booking,
        'first_name': booking.first_name or 'there',
        'customer_name': f'{booking.first_name} {booking.last_name}'.strip(),
        'event_name': event.get('match_name') or booking.event_id,
        'event_date': start.strftime('%A, %d %B %Y · %H:%M') if start else '',
        'venue': ', '.join(p for p in (event.get('stadium_name'), event.get('city_name'), event.get('country_name')) if p),
        'seat': seat or 'Tickets',
        'ticket_type': ticket.get('ticket_type') or '',
        'attendees': [a for a in booking.attendees or [] if any(a.values())],
        'site_url': settings.FRONTEND_URL,
        'admin_url': (
            f"{settings.PUBLIC_API_BASE_URL.rstrip('/')}/admin/orders/{booking.pk}/"
            if getattr(settings, 'PUBLIC_API_BASE_URL', '') else ''
        ),
        **_order_card(booking, event, ticket, start),
    }


def _order_card(booking: Booking, event: dict, ticket: dict, start) -> dict[str, Any]:
    """The fields of the order-information / customer-information cards (payment received and
    the team's new-booking email)."""
    notes = [ticket.get('seat_arrangement'), *(ticket.get('benefits') or []), *(ticket.get('restrictions') or [])]
    purchased = timezone.localtime(booking.paid_at or booking.created_at) if (booking.paid_at or booking.created_at) else None
    cart = booking.cart
    sale = getattr(booking, 'listing_sale', None) if booking.source == Cart.SOURCE_LISTING else None
    delivery = booking.deliveries.order_by('-received_at').first() if booking.pk else None
    quantity = booking.quantity or 1
    return {
        'event_month': start.strftime('%b') if start else '',
        'event_day': start.strftime('%d') if start else '',
        'event_year': start.strftime('%Y') if start else '',
        'event_time': start.strftime('%H:%M') if start else '',
        'stadium': event.get('stadium_name') or '',
        'tournament': event.get('tournament_name') or event.get('category_name') or '',
        'ticket_category': ticket.get('category') or ticket.get('seat_category') or '',
        'section': ticket.get('section') or '',
        'block': ticket.get('block') or '',
        'row': ticket.get('row') or '',
        'listing_notes': ', '.join(str(n).strip() for n in notes if n and str(n).strip()),
        'phone': f'{booking.dialing_code} {booking.mobile}'.strip(),
        'purchase_date': purchased.strftime('%d %B %Y - %H:%M') if purchased else '',
        'purchase_datetime': purchased.strftime('%Y-%m-%d %H:%M:%S') if purchased else '',
        'payment_status': 'Paid' if booking.paid_at else booking.get_status_display(),
        'payment_method': 'Online',
        'ticket_total': booking.ticket_price,
        'service_fee': max(Decimal('0.00'), (booking.total or 0) - (booking.ticket_price or 0)
                           - (booking.booking_protect_price or 0)),
        'seller': _seller_name(sale.listing.user) if sale else 'SeatsBrokers',
        'cost_per_ticket': ((sale.amount if sale else booking.ticket_price or Decimal('0')) / quantity).quantize(Decimal('0.01')),
        'courier': delivery.delivery_provider if delivery else '',
        'tracking_number': delivery.tracking_number if delivery else '',
        'partner': cart.partner_name or cart.affiliate_name,
        'partner_fee': booking.partner_fee,
    }


def _seller_name(user) -> str:
    return user.name or f'{user.first_name} {user.last_name}'.strip() or user.email


def _send(booking: Booking, key: str, to: list[str], context: dict, *, later: bool = False, **options) -> None:
    """Through the email outbox, which writes email_sent / email_failed to the order history
    (checkout/email_hooks.py) and retries a failed delivery. ``later``: delivered after commit
    in the background (requests and webhooks that shouldn't wait for the mail server)."""
    if not to:
        log_event(booking, 'email_skipped', f'"{label(key)}" not sent — no recipient configured.')
        return
    try:
        (send_later if later else send_email)(key, to, context=context, booking=booking,
                                              user=booking.user if to == [booking.email] else None, **options)
    except Exception as exc:  # noqa: BLE001 — an email problem must never undo a booking
        logger.exception('email %s for %s failed', key, booking.booking_no)
        log_event(booking, 'email_failed', f'"{label(key)}" could not be prepared: {type(exc).__name__}')


def _send_failure_emails(booking: Booking, reason: str, *, refunded: bool) -> None:
    context = {**email_context(booking), 'reason': reason, 'refunded': refunded}
    _send(booking, 'order.failed', [booking.email] if booking.email else [], context)
    _send(booking, 'order.failed_team', _team_inbox('order.failed_team'), context)


def send_order_received(booking: Booking) -> None:
    """The payment receipt (once per order), right after payment."""
    if booking.email:
        _send(booking, 'order.received', [booking.email],
              {**email_context(booking), 'from_listing': booking.source == Cart.SOURCE_LISTING},
              later=True, idempotency_key=f'booking:{booking.pk}:received')


def _send_refunded(booking: Booking) -> None:
    if booking.email:
        _send(booking, 'order.refunded', [booking.email], email_context(booking), later=True,
              idempotency_key=f'booking:{booking.pk}:refunded')


def _refund_failed_alert(booking: Booking, error: str, by: str) -> None:
    _send(booking, 'order.refund_failed_team', _team_inbox('order.refund_failed_team'),
          {**email_context(booking), 'error': error[:500], 'requested_by': by}, later=True)


def late_ticket_alerts(now=None) -> list[str]:
    """Team alert, once per order, when an order's tickets still aren't delivered
    LATE_TICKETS_ALERT_HOURS before the event (run every minute by process_bookings). Returns the
    order numbers alerted."""
    now = now or timezone.now()
    to = _team_inbox('order.late_tickets_team')
    if not to:
        return []
    window = timedelta(hours=settings.LATE_TICKETS_ALERT_HOURS)
    alerted = EmailMessage.objects.filter(key='order.late_tickets_team', booking__isnull=False).values('booking_id')
    waiting = Booking.objects.filter(status__in=(
        Booking.STATUS_AWAITING_CONFIRMATION, Booking.STATUS_CONFIRMED, Booking.STATUS_PARTIALLY_FULFILLED,
    )).exclude(pk__in=alerted).exclude(source=Cart.SOURCE_ONEBOX)  # 1Boxoffice delivers its own orders
    sent = []
    for booking in waiting:
        start = parse_api_datetime((booking.event_snapshot or {}).get('match_date'))
        if start is None or not now < start <= now + window:
            continue
        _send(booking, 'order.late_tickets_team', to,
              {**email_context(booking), 'hours_left': int((start - now).total_seconds() // 3600)},
              idempotency_key=f'booking:{booking.pk}:late_tickets')
        sent.append(booking.booking_no)
    return sent


# --------------------------------------------------------------------------------------------
# Retry job (manage.py process_bookings)
# --------------------------------------------------------------------------------------------

def due_bookings(now=None) -> dict[str, list[int]]:
    now = now or timezone.now()
    # Customer-listing orders are fulfilled by an admin, never booked with SeatsBrokers.
    ours = Booking.objects.filter(source=Cart.SOURCE_SEATSBROKERS)
    stale = list(ours.filter(
        status=Booking.STATUS_BOOKING, updated_at__lte=now - STALE_BOOKING_AFTER
    ).values_list('pk', flat=True))
    paid = list(ours.filter(status=Booking.STATUS_PAID).exclude(
        next_booking_attempt_at__gt=now
    ).order_by('paid_at').values_list('pk', flat=True))
    attendees = list(ours.filter(
        status__in=(Booking.STATUS_AWAITING_CONFIRMATION, Booking.STATUS_CONFIRMED),
        attendees_synced_at__isnull=True,
    ).exclude(attendees=[]).values_list('pk', flat=True))
    awaiting = list(ours.filter(status=Booking.STATUS_AWAITING_CONFIRMATION).exclude(
        supplier_checked_at__gt=now - SUPPLIER_CHECK_EVERY
    ).values_list('pk', flat=True))
    return {'stale': stale, 'paid': paid, 'attendees': attendees, 'awaiting': awaiting}


def release_stale(booking_id: int) -> None:
    """A booking stuck in "booking" (the process died mid-call) goes back to paid; the next attempt
    checks SeatsBrokers for the order first, so it can't be booked twice."""
    with transaction.atomic():
        booking = Booking.objects.select_for_update().filter(pk=booking_id, status=Booking.STATUS_BOOKING).first()
        if booking:
            booking.status = Booking.STATUS_PAID
            booking.save(update_fields=['status', 'updated_at'])
            log_event(booking, 'booking_retry', 'Interrupted booking handed back to the retry job.')
