"""Emails about customer listings: received, live / not approved, upload reminder, delivered,
card hold failed. The sold and card-charged emails are sent from sales.py / seller_card.py.
Seller emails go after commit in the background (``send_later``); the outbox retries failures."""

from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.db.models import Count, F
from django.utils import timezone

from notifications.models import EmailMessage
from notifications.services import send, send_later, team_recipients

from .models import Listing, ListingSale

logger = logging.getLogger(__name__)


def _context(listing: Listing) -> dict:
    origin = getattr(settings, 'PUBLIC_API_BASE_URL', '').rstrip('/')
    seat = ' · '.join(part for part in (
        listing.seat_category, f'Block {listing.block}' if listing.block else '',
        f'Row {listing.row}' if listing.row else '') if part)
    return {'listing': listing, 'event': listing.event_snapshot.get('match_name') or 'your event',
            'seat': seat or 'Tickets', 'site_url': settings.FRONTEND_URL,
            'admin_url': f'{origin}/admin/listings/{listing.pk}/' if origin else ''}


def _to_seller(key: str, listing: Listing, context: dict, **options) -> None:
    try:
        send_later(key, [listing.user.email], context=context, listing=listing, user=listing.user, **options)
    except Exception:  # noqa: BLE001 — an email problem must never undo the listing change
        logger.exception('%s email for listing %s failed', key, listing.public_ref)


def _to_team(key: str, listing: Listing, context: dict, fallback: str) -> None:
    to = team_recipients(key, [getattr(settings, fallback, '') or settings.EMAIL_TEST_RECIPIENT])
    if not to:
        return
    try:
        send_later(key, to, context=context, listing=listing)
    except Exception:  # noqa: BLE001
        logger.exception('%s email for listing %s failed', key, listing.public_ref)


def listing_submitted(listing: Listing) -> None:
    """Receipt to the seller and a review alert to the team."""
    context = _context(listing)
    _to_seller('listing.submitted', listing, context, idempotency_key=f'listing:{listing.pk}:submitted')
    _to_team('listing.review_team', listing, context, 'SELLER_APPLICATION_ADMIN_EMAIL')


def listing_reviewed(listing: Listing, review) -> None:
    """Tell the seller their listing is live, or why it wasn't approved (never the internal note)."""
    if listing.status == Listing.STATUS_ACTIVE:
        _to_seller('listing.approved', listing, _context(listing), idempotency_key=f'listing:{listing.pk}:approved')
    elif listing.status == Listing.STATUS_REJECTED:
        _to_seller('listing.rejected', listing, _context(listing),
                   idempotency_key=f'listing:{listing.pk}:rejected:{review.pk}')


def listing_delivered(sale: ListingSale) -> None:
    """The buyer has the tickets; says whether the hold on the seller's card was released."""
    listing = sale.listing
    context = {**_context(listing), 'sale': sale, 'hold_released': sale.hold_status == ListingSale.HOLD_RELEASED}
    _to_seller('listing.delivered', listing, context, ref=f'sale:{sale.pk}', idempotency_key=f'sale:{sale.pk}:delivered')


def hold_failed(sale: ListingSale, reason: str) -> None:
    """The guarantee hold failed: the seller is asked to check the card, the team is alerted."""
    listing = sale.listing
    context = {**_context(listing), 'sale': sale, 'booking': sale.booking, 'reason': reason}
    key = f'sale:{sale.pk}:hold_failed:{sale.hold_attempts}'
    _to_seller('listing.hold_failed', listing, context, ref=f'sale:{sale.pk}', idempotency_key=key)
    _to_team('listing.hold_failed_team', listing, context, 'ORDER_ALERT_EMAIL')


def upload_reminders(today=None) -> list[str]:
    """Once per sale: LISTING_UPLOAD_REMINDER_DAYS before the in-hand date, remind sellers whose
    ticket files are still missing (run every minute by process_bookings). Returns listing refs."""
    today = today or timezone.localdate()
    due = (ListingSale.objects.select_related('listing__user', 'listing__ticket_type')
           .filter(delivery_status=ListingSale.DELIVERY_PENDING, listing__ticket_type__allows_upload=True,
                   listing__in_hand_date__lte=today + timedelta(days=settings.LISTING_UPLOAD_REMINDER_DAYS),
                   listing__in_hand_date__gte=today)
           .annotate(file_count=Count('listing__files')).filter(file_count__lt=F('listing__quantity')))
    reminded = set(EmailMessage.objects.filter(key='listing.upload_reminder').values_list('idempotency_key', flat=True))
    sent = []
    for sale in due:
        once_key = f'sale:{sale.pk}:upload_reminder'
        if once_key in reminded:
            continue
        listing = sale.listing
        send('listing.upload_reminder', [listing.user.email],
             context={**_context(listing), 'sale': sale, 'upload_by': listing.in_hand_date},
             listing=listing, user=listing.user, ref=f'sale:{sale.pk}', idempotency_key=once_key)
        sent.append(listing.public_ref)
    return sent
