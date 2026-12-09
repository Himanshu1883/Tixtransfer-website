from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from checkout.models import Booking, Cart
from api.services.seatsbrokers import SeatsBrokersClient
from checkout.partners import cart_api_key, make_client
from checkout.services import CartUnavailable, create_cart, hash_token
from notifications.services import send as send_email, team_recipients

logger = logging.getLogger(__name__)

INTERNAL_ALERT_DELAY = timedelta(minutes=10)
CUSTOMER_REMINDER_DELAY = timedelta(minutes=21)
RECOVERY_LINK_LIFETIME = timedelta(days=7)
# Statuses of an unfinished checkout (converted = paid).
ABANDONED_STATUSES = (Cart.STATUS_PENDING, Cart.STATUS_ACTIVE, Cart.STATUS_RELEASED)
_CONTACT_FIELDS = ('first_name', 'last_name', 'email', 'dialing_code', 'mobile', 'newsletter')
_ATTRIBUTION_FIELDS = (
    'partner_token', 'click_ref', 'affiliate_token', 'affiliate_utm_medium', 'affiliate_utm_content',
    'reference_url', 'checkout_url',
)

STAGE_INTERNAL = 'internal'
STAGE_CUSTOMER = 'customer'


class RecoveryLinkInvalid(Exception):
    """The /go-to-cart link can't re-open the basket. ``code``: ``invalid`` (unknown link) ·
    ``expired`` · ``purchased`` (already bought) · ``unavailable`` (tickets sold out / gone)."""

    def __init__(self, message: str, code: str, event_id: str = ''):
        super().__init__(message)
        self.code = code
        self.event_id = event_id


# --------------------------------------------------------------------------------------------
# Who gets reminded
# --------------------------------------------------------------------------------------------

def _event_start(cart: Cart) -> datetime | None:
    """The event's date (venue-local wall time, treated as UTC — only the day matters here)."""
    raw = (cart.event_snapshot or {}).get('match_date') if isinstance(cart.event_snapshot, dict) else None
    if not raw:
        return None
    try:
        start = datetime.fromisoformat(str(raw).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    return start if timezone.is_aware(start) else start.replace(tzinfo=dt_timezone.utc)


def _is_upcoming(cart: Cart, now: datetime) -> bool:
    start = _event_start(cart)
    return start is not None and start.date() >= now.date()


def _already_bought(cart: Cart) -> bool:
    """A paid order for the same event and email since this cart was opened."""
    if not cart.email:
        return False
    return Booking.objects.filter(
        event_id=cart.event_id,
        email__iexact=cart.email,
        status__in=(Booking.STATUS_PAID, Booking.STATUS_CONFIRMED),
        created_at__gte=cart.created_at,
    ).exists()


def _replaced_by_newer_cart(cart: Cart) -> bool:
    """The customer came back for this event in a newer checkout — remind about that one only."""
    if not cart.email:
        return False
    return Cart.objects.filter(
        event_id=cart.event_id, email__iexact=cart.email, created_at__gt=cart.created_at
    ).exclude(pk=cart.pk).exists()


def skip_reason(cart: Cart, now: datetime) -> str:
    """Why this cart gets no (more) abandoned-cart email, or '' when it should get one."""
    if cart.status not in ABANDONED_STATUSES:
        return 'paid or closed'
    if cart.source == Cart.SOURCE_ONEBOX:
        return '1Boxoffice checkout (its own system sends any reminder)'
    if not cart.email:
        return 'no email (customer never reached the details step)'
    if cart.status == Cart.STATUS_ACTIVE and cart.hold_expires_at and cart.hold_expires_at > now:
        return 'still checking out (tickets held)'
    if cart.recovered_from_id:
        return 'already opened from a reminder'
    if not _is_upcoming(cart, now):
        return 'event has passed'
    if _already_bought(cart):
        return 'bought since'
    if _replaced_by_newer_cart(cart):
        return 'newer checkout for this event'
    return ''


def due_carts(stage: str, now: datetime, limit: int = 500):
    """Carts whose alert / reminder is due (before ``skip_reason`` is checked)."""
    if stage == STAGE_INTERNAL:
        status, delay = Cart.CART_EMAIL_NOT_STARTED, INTERNAL_ALERT_DELAY
    else:
        status, delay = Cart.CART_EMAIL_INTERNAL_SENT, CUSTOMER_REMINDER_DELAY
    return (
        Cart.objects.filter(cart_email_status=status, status__in=ABANDONED_STATUSES, created_at__lte=now - delay)
        .exclude(email='')
        .exclude(source=Cart.SOURCE_ONEBOX)
        .order_by('created_at')
        .values_list('pk', flat=True)[:limit]
    )


# --------------------------------------------------------------------------------------------
# Emails
# --------------------------------------------------------------------------------------------

def _context(cart: Cart) -> dict[str, Any]:
    event = cart.event_snapshot if isinstance(cart.event_snapshot, dict) else {}
    ticket = cart.ticket_snapshot if isinstance(cart.ticket_snapshot, dict) else {}
    price = cart.supplier_price if isinstance(cart.supplier_price, dict) else {}
    start = _event_start(cart)
    seat = ' · '.join(
        part for part in (
            ticket.get('category') or ticket.get('seat_category'),
            f"Block {ticket['block']}" if ticket.get('block') else '',
            f"Row {ticket['row']}" if ticket.get('row') else '',
        ) if part
    )
    return {
        'cart': cart,
        'customer_name': ' '.join(p for p in (cart.first_name, cart.last_name) if p).strip(),
        'first_name': cart.first_name or 'there',
        'event_name': event.get('match_name') or cart.event_id,
        'tournament': event.get('tournament_name') or '',
        'event_date': start.strftime('%A, %d %B %Y · %H:%M') if start else '',
        'venue': ', '.join(p for p in (event.get('stadium_name'), event.get('city_name'), event.get('country_name')) if p),
        'seat': seat or 'Tickets',
        'ticket_type': ticket.get('ticket_type') or '',
        'quantity': cart.quantity,
        'total': price.get('total') or '',
        'currency': cart.currency or price.get('currency') or '',
        'phone': f'{cart.dialing_code} {cart.mobile}'.strip(),
        'created_at': timezone.localtime(cart.created_at).strftime('%d %b %Y %H:%M %Z'),
        'stage_label': {
            Cart.STATUS_PENDING: 'Details entered, tickets not reserved',
            Cart.STATUS_ACTIVE: 'Tickets were reserved, payment not completed',
            Cart.STATUS_RELEASED: 'Customer released the tickets',
        }.get(cart.status, cart.status),
        'admin_url': (
            f"{settings.PUBLIC_API_BASE_URL.rstrip('/')}/admin/orders/?q={cart.pk}"
            if getattr(settings, 'PUBLIC_API_BASE_URL', '') else ''
        ),
        'site_url': settings.FRONTEND_URL,
    }


def _send(key: str, context: dict[str, Any], to: list[str]) -> None:
    """Through the email outbox: a failed delivery is retried there, so the cart moves on to its
    next stage either way (one email per cart and stage)."""
    cart = context['cart']
    send_email(key, to, context=context, cart=cart, idempotency_key=f'cart:{cart.pk}:{key}')


def internal_alert_recipients() -> list[str]:
    """Where internal alerts go: the list set in Admin → Emails, else CART_ABANDONMENT_ALERT_EMAIL.
    In test mode any value is fine — the mail is redirected anyway."""
    return team_recipients('cart.abandoned_alert',
                           [settings.CART_ABANDONMENT_ALERT_EMAIL or settings.EMAIL_TEST_RECIPIENT])


def send_internal_alert(cart: Cart) -> None:
    _send('cart.abandoned_alert', _context(cart), internal_alert_recipients())


def _new_recovery_link(cart: Cart, now: datetime) -> str:
    token = secrets.token_urlsafe(32)
    start = _event_start(cart)
    expires = now + RECOVERY_LINK_LIFETIME
    if start and start < expires:
        expires = start
    cart.recovery_token_hash = hash_token(token)
    cart.recovery_expires_at = expires
    locale = cart.locale if cart.locale in ('en', 'ar') else 'en'
    return f'{settings.FRONTEND_URL}/{locale}/go-to-cart?token={token}&source_id=abandoned_cart'


def send_customer_reminder(cart: Cart, now: datetime) -> None:
    """Sends the reminder and stores the hash of its link's token on the cart (caller saves)."""
    context = _context(cart)
    context['resume_url'] = _new_recovery_link(cart, now)
    _send('cart.abandoned_reminder', context, [cart.email])


@dataclass
class ReminderResult:
    cart_id: Any
    stage: str
    action: str  # sent · skipped · would-send


def process_cart(cart_id, stage: str, now: datetime, *, send: bool) -> ReminderResult | None:
    """One cart, one stage. With ``send=False`` nothing is sent and nothing changes (dry run)."""
    expected = Cart.CART_EMAIL_NOT_STARTED if stage == STAGE_INTERNAL else Cart.CART_EMAIL_INTERNAL_SENT
    following = Cart.CART_EMAIL_INTERNAL_SENT if stage == STAGE_INTERNAL else Cart.CART_EMAIL_REMINDER_PROCESSED
    with transaction.atomic():
        cart = Cart.objects.select_for_update().filter(pk=cart_id).first()
        if cart is None or cart.cart_email_status != expected:
            return None
        reason = skip_reason(cart, now)
        if reason == 'still checking out (tickets held)':
            return None  # try again next run
        if not send:
            return ReminderResult(cart_id, stage, f'would skip ({reason})' if reason else 'would send')
        if reason:
            cart.cart_email_status = Cart.CART_EMAIL_REMINDER_PROCESSED
            cart.save(update_fields=['cart_email_status', 'updated_at'])
            return ReminderResult(cart_id, stage, f'skipped ({reason})')
        if stage == STAGE_INTERNAL:
            send_internal_alert(cart)
            update_fields = ['cart_email_status', 'updated_at']
        else:
            send_customer_reminder(cart, now)
            update_fields = ['cart_email_status', 'recovery_token_hash', 'recovery_expires_at', 'updated_at']
        cart.cart_email_status = following
        cart.save(update_fields=update_fields)
        return ReminderResult(cart_id, stage, 'sent')


# --------------------------------------------------------------------------------------------
# /go-to-cart — re-open a basket from the reminder email
# --------------------------------------------------------------------------------------------

def recover_cart(token: str, *, user=None, ip_address: str | None = None) -> tuple[Cart, str, Cart]:
    """New cart for the same tickets as the reminded one, with the customer's details prefilled
    (they accept the terms again). The listing is re-read from SeatsBrokers; a sold-out listing
    raises RecoveryLinkInvalid('unavailable'). The event details come from the original cart. Returns (new cart, its access token, the original cart)."""
    token = (token or '').strip()
    original = Cart.objects.filter(recovery_token_hash=hash_token(token)).first() if token else None
    if original is None:
        raise RecoveryLinkInvalid('This link is not valid.', 'invalid')
    now = timezone.now()
    if not original.recovery_expires_at or original.recovery_expires_at <= now or not _is_upcoming(original, now):
        raise RecoveryLinkInvalid('This link has expired.', 'expired', original.event_id)
    if original.status == Cart.STATUS_CONVERTED or _already_bought(original):
        raise RecoveryLinkInvalid('These tickets have already been bought.', 'purchased', original.event_id)

    # Only availability needs checking: the event details are already on the original cart, so
    # just the listing is re-read from SeatsBrokers (one call) and passed in as the snapshot.
    tickets = make_client(SeatsBrokersClient, cart_api_key(original)).get_event_tickets(original.event_id)  # SeatsBrokersError → 502
    ticket = next((row for row in tickets if str(row.get('ticket_id')) == original.ticket_id), None)
    if ticket is None:
        raise RecoveryLinkInvalid('These tickets are no longer available.', 'unavailable', original.event_id)
    event = {**(original.event_snapshot or {}), 'event_id': original.event_id}
    payload = {
        'event_id': original.event_id,
        'ticket_id': original.ticket_id,
        'quantity': original.quantity,
        'snapshot': {'event': event, 'ticket': ticket},
        **{field: getattr(original, field) for field in _ATTRIBUTION_FIELDS},
    }
    try:
        cart, cart_token = create_cart(payload, user=user, ip_address=ip_address, locale=original.locale or 'en')
    except (CartUnavailable, ValidationError) as exc:  # sold out / gone / quantity no longer sold
        raise RecoveryLinkInvalid(
            'These tickets are no longer available.', 'unavailable', original.event_id
        ) from exc
    for field in _CONTACT_FIELDS:
        setattr(cart, field, getattr(original, field))
    cart.recovered_from = original
    # Opened from the reminder: no further abandoned-cart emails for the new cart.
    cart.cart_email_status = Cart.CART_EMAIL_REMINDER_PROCESSED
    cart.save()
    return cart, cart_token, original
