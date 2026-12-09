"""Customer listings on sale: shown next to SeatsBrokers tickets on the event page, bought through
the normal checkout, and fulfilled by an admin (never by SeatsBrokers).

- The event page gets live listings in the same shape as SeatsBrokers' GET /api/tickets rows
  (``public_ticket``), so they look and behave exactly like SeatsBrokers tickets.
- A cart's ``ticket_id`` is the listing's id (32 hex characters, like SeatsBrokers ids).
- The checkout "hold" reserves the quantity in our own database for 10 minutes (``reserve``).
- Buyers pay the seller's price plus the service fee (ListingSettings).
- Payment received → ``record_sale``: the sale is recorded, the listing's stock goes down, and the
  seller's guarantee card is held for the sale value (seller_card).
- An admin delivers the seller's tickets to the buyer (``deliver``) with the same "your tickets"
  email and download links as SeatsBrokers deliveries.
"""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from checkout.models import Booking, BookingDelivery, BookingTicketFile, Cart
from notifications.services import send as send_email

from . import services
from .emails import listing_delivered
from .models import Listing, ListingFile, ListingOption, ListingSale, ListingSettings

logger = logging.getLogger(__name__)

HOLD_MINUTES = 10
_NOTE_RESTRICTION = 1  # SeatsBrokers ticket_details types: restriction / benefit / seating
_NOTE_BENEFIT = 2
_NOTE_SEATING = 3


class ListingUnavailable(Exception):
    pass


# Lookup + stock -------------------------------------------------------------------------------

def _uuid(ticket_id: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(hex=ticket_id)
    except (TypeError, ValueError):
        return None


def listing_for_ticket(ticket_id: str, event_id: str | None = None) -> Listing | None:
    """The live customer listing a cart's ticket id points to, or None (a SeatsBrokers ticket)."""
    pk = _uuid(ticket_id)
    if pk is None:
        return None
    listing = Listing.objects.select_related('user', 'split', 'seating', 'ticket_type').filter(pk=pk).first()
    if listing is None:
        return None
    if listing.effective_status != Listing.STATUS_ACTIVE or (event_id and listing.event_id != event_id):
        from checkout.services import CartUnavailable
        raise CartUnavailable('These tickets are no longer available.')
    return listing


def held_quantity(listing: Listing, exclude_cart_id=None) -> int:
    """Tickets reserved by checkouts still inside their 10-minute hold."""
    carts = Cart.objects.filter(source=Cart.SOURCE_LISTING, ticket_id=listing.pk.hex, status=Cart.STATUS_ACTIVE,
                                hold_expires_at__gt=timezone.now())
    if exclude_cart_id:
        carts = carts.exclude(pk=exclude_cart_id)
    return carts.aggregate(total=Sum('quantity'))['total'] or 0


def available(listing: Listing, exclude_cart_id=None) -> int:
    return max(0, listing.quantity - listing.quantity_sold - held_quantity(listing, exclude_cart_id))


def split_list(listing: Listing, quantity: int) -> list[int]:
    """Quantities a buyer may take, following the seller's split rule."""
    if quantity <= 0:
        return []
    code = listing.split.code
    if code == 'all':
        return [quantity]
    if code == 'pairs':
        return [n for n in range(2, quantity + 1, 2)]
    if code == 'no_single':
        return [n for n in range(1, quantity + 1) if quantity - n != 1]
    return list(range(1, quantity + 1))


# Price ----------------------------------------------------------------------------------------

def service_fee_percent() -> Decimal:
    return ListingSettings.load().service_fee_percent


def unit_price_with_fee(listing: Listing, fee: Decimal | None = None) -> Decimal:
    fee = service_fee_percent() if fee is None else fee
    return (listing.price * (Decimal('100') + fee) / Decimal('100')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def price_for(listing: Listing, quantity: int) -> dict:
    """The cart's price: seller price × quantity plus the service fee (shown as "Booking & service fee")."""
    ticket_amount = (listing.price * quantity).quantize(Decimal('0.01'))
    total = unit_price_with_fee(listing) * quantity
    return {
        'ticket_quantity': quantity,
        'ticket_amount': str(ticket_amount),
        'tax_fees': str(total - ticket_amount),
        'delivery_fee': '0.00',
        'total': str(total),
        'currency': listing.currency,
    }


# What the event page shows --------------------------------------------------------------------

def _notes(listing: Listing) -> list[dict]:
    seating = [listing.seating] if listing.seating_id else []
    return [
        *[{'id': o.pk, 'ticket_name': o.name, 'ticket_type': _NOTE_SEATING, 'ticket_image': ''} for o in seating],
        *[{'id': o.pk, 'ticket_name': o.name, 'ticket_type': _NOTE_RESTRICTION, 'ticket_image': ''} for o in listing.disclosures.all()],
        *[{'id': o.pk, 'ticket_name': o.name, 'ticket_type': _NOTE_BENEFIT, 'ticket_image': ''} for o in listing.attributes.all()],
    ]


def public_ticket(listing: Listing, *, quantity: int | None = None, fee: Decimal | None = None,
                  category_colors: dict | None = None) -> dict:
    """A listing in the shape of a SeatsBrokers GET /api/tickets row."""
    quantity = available(listing) if quantity is None else quantity
    unit = unit_price_with_fee(listing, fee)
    if category_colors is None:
        category_colors = {c['id']: c['color'] for c in services.seat_categories_for_event_id(listing.event_id)}
    category = int(listing.seat_category_id) if listing.seat_category_id.isdigit() else None
    return {
        'ticket_id': listing.pk.hex,
        'seat_category': listing.seat_category,
        'seat_block_id': '',
        'block_name': listing.block,
        'row': listing.row,
        'quantity': quantity,
        'split_list': split_list(listing, quantity),
        'split_type_name': listing.split.name,
        'maxSeatsTogether': 0,
        'ticket_type_name': listing.ticket_type.name,
        'price': str(listing.price),
        'currency_code': listing.currency,
        'price_with_symbol': f'{listing.currency} {listing.price}',
        'price_brekdown': {'price': float(listing.price), 'total_price': float(unit), 'currency': listing.currency},
        'payable_price': {'amount': float(unit), 'currency': listing.currency},
        'block_color': category_colors.get(listing.seat_category_id) or None,
        'category': category,
        'restricted': 0,
        'restriction': None,
        'ticket_details': _notes(listing),
    }


def public_tickets(event_id: str) -> list[dict]:
    """Live customer listings for an event, with stock left, as SeatsBrokers-style ticket rows."""
    rows = (Listing.objects.filter(event_id=event_id, status=Listing.STATUS_ACTIVE)
            .exclude(event_starts_at__lte=timezone.now())
            .select_related('split', 'seating', 'ticket_type').prefetch_related('disclosures', 'attributes'))
    if not rows:
        return []
    fee = service_fee_percent()
    colors = {c['id']: c['color'] for c in services.seat_categories_for_event_id(event_id)}
    tickets = []
    for listing in rows:
        left = available(listing)
        if left > 0:
            tickets.append(public_ticket(listing, quantity=left, fee=fee, category_colors=colors))
    return tickets


# Checkout -------------------------------------------------------------------------------------

def reserve(cart: Cart) -> Cart:
    """Checkout step 1 for a customer listing: hold the quantity for 10 minutes in our database and
    confirm the price. Raises CartUnavailable when the tickets have gone."""
    from checkout.services import CartUnavailable

    with transaction.atomic():
        listing = Listing.objects.select_for_update().select_related('split').filter(pk=_uuid(cart.ticket_id)).first()
        if listing is None or listing.effective_status != Listing.STATUS_ACTIVE:
            raise CartUnavailable('These tickets are no longer available.')
        left = available(listing, exclude_cart_id=cart.pk)
        if cart.quantity > left or cart.quantity not in split_list(listing, left):
            raise CartUnavailable('These tickets are no longer available in that quantity. Please choose again.')
        now = timezone.now()
        cart.hold_id = f'listing-{uuid.uuid4().hex[:16]}'
        cart.held_at = now
        cart.hold_expires_at = now + timedelta(minutes=HOLD_MINUTES)
        cart.status = Cart.STATUS_ACTIVE
        cart.price_confirmed = True
        cart.currency = listing.currency
        cart.supplier_price = price_for(listing, cart.quantity)
        from api.services.inventory_invalidation import invalidate_event_inventory
        invalidate_event_inventory(cart.event_id)
        cart.save()
        from .sb_sync import schedule
        schedule(listing.pk)  # fewer left: lower the SeatsBrokers copy too
    return cart


def record_sale(booking: Booking) -> ListingSale | None:
    """Payment received for a customer-listing order (called inside the payment transaction)."""
    from checkout.booking import log_event

    listing = Listing.objects.select_for_update().filter(pk=_uuid(booking.ticket_id)).first()
    if listing is None:
        log_event(booking, 'attention', 'Paid for a customer listing that no longer exists — check and refund.')
        return None
    if hasattr(booking, 'listing_sale'):
        return booking.listing_sale
    listing.quantity_sold = min(listing.quantity, listing.quantity_sold + booking.quantity)
    if listing.quantity_sold >= listing.quantity:
        listing.set_status(Listing.STATUS_SOLD)
    from api.services.inventory_invalidation import invalidate_event_inventory
    invalidate_event_inventory(listing.event_id)
    listing.save(update_fields=['quantity_sold', 'status', 'status_changed_at', 'updated_at'])
    from .sb_sync import schedule
    schedule(listing.pk)  # lower (or take down) the SeatsBrokers copy
    sale = ListingSale.objects.create(
        listing=listing, booking=booking, quantity=booking.quantity, currency=listing.currency,
        amount=(listing.price * booking.quantity).quantize(Decimal('0.01')),
    )
    log_event(booking, 'listing_sale', f'Customer listing {listing.public_ref} sold ({booking.quantity} ticket(s)). '
                                       'An admin delivers the seller\'s tickets from Customer listings.',
              listing=listing.public_ref)
    from .seller_card import place_hold_after_commit
    place_hold_after_commit(sale.pk)
    transaction.on_commit(lambda: _email_seller_sold(sale.pk))
    return sale


def _email_seller_sold(sale_id: int) -> None:
    sale = ListingSale.objects.select_related('listing__user', 'listing__ticket_type', 'booking').filter(pk=sale_id).first()
    if sale is None:
        return
    listing = sale.listing
    needs_upload = listing.ticket_type.allows_upload and listing.files.count() < listing.quantity
    context = {'sale': sale, 'listing': listing, 'event': listing.event_snapshot.get('match_name') or 'your event',
               'upload_by': listing.in_hand_date if needs_upload else None}
    try:
        send_email('listing.sold', [listing.user.email], context=context,
                   listing=listing, user=listing.user, ref=f'sale:{sale.pk}', idempotency_key=f'sale:{sale.pk}:sold')
    except Exception:  # noqa: BLE001 — the dashboard shows the sale either way; the outbox retries delivery
        logger.exception('sold email for sale %s failed', sale_id)


# Fulfilment (admin) ---------------------------------------------------------------------------

def deliver(sale: ListingSale, files: list[ListingFile], actor, *, note: str = '', release_hold: bool = True) -> BookingDelivery:
    """Send the seller's tickets to the buyer: the files are copied onto the order (same storage,
    download links and "your tickets" email as SeatsBrokers deliveries) and the order is fulfilled.
    With no files (mobile transfer, paper), it records that the tickets were handed over."""
    from checkout.booking import log_event
    from checkout.supplier_webhooks import _in_background, send_tickets_email, ticket_storage

    booking = sale.booking
    if booking.status in (Booking.STATUS_CANCELLED, Booking.STATUS_REFUNDED, Booking.STATUS_FAILED, Booking.STATUS_PENDING_PAYMENT):
        raise ListingUnavailable(f'The order is {booking.get_status_display().lower()}; tickets can’t be delivered.')
    listing_storage = services.file_storage()
    with transaction.atomic():
        delivery = BookingDelivery.objects.create(
            booking=booking, event=f'listing.{sale.listing.ticket_type.code}', delivery_provider='1BoxOffice',
            triggered_at=timezone.now())
        for serial, row in enumerate(files, start=1):
            with listing_storage.open(row.path, 'rb') as handle:
                content = handle.read()
            path = ticket_storage().save(f'{booking.booking_no}/{delivery.pk}/ticket-{serial}-{row.file_name}'[-200:],
                                         ContentFile(content))
            BookingTicketFile.objects.create(delivery=delivery, kind=BookingTicketFile.KIND_TICKET, serial=serial,
                                             file_name=row.file_name, mime_type=row.mime_type, path=path, size=len(content))
        booking.status = Booking.STATUS_FULFILLED
        booking.fulfilled_at = timezone.now()
        booking.save(update_fields=['status', 'fulfilled_at', 'updated_at'])
        sale.delivery_status = ListingSale.DELIVERY_DELIVERED
        sale.delivered_at = timezone.now()
        sale.save(update_fields=['delivery_status', 'delivered_at', 'updated_at'])
        what = f'{len(files)} ticket file(s)' if files else 'no files (handed over another way)'
        log_event(booking, 'delivery', f'Customer-listing tickets delivered by {actor.email}: {what}.'
                                       + (f' Note: {note}' if note else ''), delivery=delivery.pk)
    _in_background(lambda: send_tickets_email(delivery.pk))
    if release_hold and sale.hold_status == ListingSale.HOLD_AUTHORIZED:
        from .seller_card import CardError, release_hold as release
        try:
            release(sale, actor)
        except CardError as exc:
            log_event(booking, 'attention', f'Tickets delivered, but the seller hold could not be released: {exc}')
    listing_delivered(sale)
    return delivery
