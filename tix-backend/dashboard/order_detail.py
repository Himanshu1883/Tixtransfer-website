"""Presentation data for an order, without contacting payment or supplier services."""

import json
import re
from decimal import Decimal
from urllib.parse import quote

from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from api.models import Event
from checkout.models import Booking
from checkout.payments import to_minor_units
from dashboard.orders import PAYMENT_LABELS


def _display(value):
    if value is None or value == '':
        return '—'
    return json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)


def order_detail_context(booking):
    event = booking.event_snapshot if isinstance(booking.event_snapshot, dict) else {}
    ticket = booking.ticket_snapshot if isinstance(booking.ticket_snapshot, dict) else {}
    history = list(booking.events.all())
    stamps = {entry.kind: entry.created_at for entry in history}
    terminal = booking.status in (Booking.STATUS_FAILED, Booking.STATUS_CANCELLED, Booking.STATUS_REFUNDED)
    delivered = booking.status == Booking.STATUS_FULFILLED
    partly_delivered = booking.status == Booking.STATUS_PARTIALLY_FULFILLED
    # Confirmed by SeatsBrokers — and still so once tickets start arriving.
    confirmed = booking.status == Booking.STATUS_CONFIRMED or delivered or partly_delivered
    deliveries = list(booking.deliveries.prefetch_related('files'))
    current = 4 if confirmed and not delivered else 2 if booking.supplier_booking_no else 0
    steps = [
        ('Booking started', stamps.get('booking_started'), bool(stamps.get('booking_started') or booking.booking_attempts)),
        ('Supplier order created', stamps.get('supplier_order_created') or stamps.get('supplier_order_found'), bool(booking.supplier_booking_no)),
        ('Awaiting confirmation', stamps.get('awaiting_confirmation'), confirmed),
        ('Confirmed', booking.confirmed_at, confirmed),
        ('Tickets delivered', booking.fulfilled_at if delivered else None, delivered),
        ('Completed', None, False),
    ]
    progress = []
    for index, (label, timestamp, complete) in enumerate(steps):
        state = 'done' if complete else 'current' if index == current and not terminal else 'upcoming'
        caption = 'In progress' if state == 'current' else 'Not recorded' if index >= 4 else '—'
        if index == 0 and booking.status == Booking.STATUS_PENDING_PAYMENT:
            state, caption = 'upcoming', 'Awaiting payment'
        if index == 4 and partly_delivered:
            caption = 'Partly delivered'
        progress.append({'label': label, 'timestamp': timestamp, 'state': state, 'caption': caption})

    attendees = [row for row in (booking.attendees or []) if isinstance(row, dict) and any(row.values())]
    available = {key for row in attendees for key in row}
    preferred = ('first_name', 'firstName', 'last_name', 'lastName', 'name', 'email', 'nationality', 'date_of_birth')
    keys = [key for key in preferred if key in available] + sorted(available.difference(preferred))
    headers = [re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', key).replace('_', ' ').title() for key in keys]
    payments = []
    for payment in booking.payments.all():
        divisor = to_minor_units(Decimal('1'), payment.currency)
        amount = Decimal(payment.amount) / divisor
        config = (getattr(settings, 'STRIPE_ACCOUNTS', {}) or {}).get(payment.stripe_account) or {}
        secret = config.get('secret_key', '')
        stripe_url = ''
        if payment.provider == 'stripe' and secret.startswith(('sk_test_', 'sk_live_', 'rk_test_', 'rk_live_')):
            mode = 'test/' if '_test_' in secret[:8] else ''
            stripe_url = f'https://dashboard.stripe.com/{mode}payments/{quote(payment.payment_intent_id, safe="")}'
        payments.append({'record': payment, 'amount': f'{amount:,.0f}' if divisor == 1 else f'{amount:,.2f}',
                         'label': PAYMENT_LABELS.get(payment.status, payment.status.replace('_', ' ').title()),
                         'tone': 'green' if payment.status == 'succeeded' else 'red' if payment.status == 'canceled' else 'amber',
                         'stripe_url': stripe_url})
    event_date = event.get('match_date') or ''
    if isinstance(event_date, str):
        try:
            parsed = parse_datetime(event_date)
        except ValueError:
            parsed = None
        if parsed:
            if timezone.is_aware(parsed):
                parsed = timezone.localtime(parsed)
            event_date = parsed.strftime('%d %b %Y, %H:%M')
    for entry in history:
        entry.tone = ('red' if 'fail' in entry.kind or entry.kind == 'refunded' else
                      'green' if entry.kind in ('confirmed', 'paid', 'attendees_sent', 'delivery') else 'blue')
    cart = booking.cart
    return {
        'order_detail_modern': True, 'orders_modern': True, 'booking': booking, 'event': event, 'ticket': ticket,
        'event_date': event_date, 'timezone_label': timezone.get_current_timezone_name(),
        'ticket_category': ticket.get('category') or ticket.get('seat_category') or 'Ticket',
        'ticket_note': ticket.get('listing_note') or ticket.get('ticket_note') or 'Ticket details captured at checkout',
        'event_url': reverse('dashboard:event-detail', args=[booking.event_id]) if Event.objects.filter(pk=booking.event_id).exists() else '',
        'attendees': attendees, 'attendee_headers': headers,
        'attendee_rows': [[_display(row.get(key)) for key in keys] for row in attendees],
        'payments': payments, 'events': history, 'progress': progress,
        'deliveries': deliveries, 'latest_delivery': deliveries[0] if deliveries else None,
        'delivered_files': ([f for f in deliveries[0].files.all() if f.kind == f.KIND_TICKET] if deliveries else []),
        'terminal_status': terminal,
        'status_tone': 'green' if confirmed else 'red' if terminal else 'amber',
        'amounts': [('Tickets', f'{booking.ticket_price:,.2f}'), ('Fees', f'{booking.tax_fees:,.2f}')]
                  + ([('Delivery', f'{booking.delivery_fee:,.2f}')] if booking.delivery_fee else [])
                  + ([('Refund protection', f'{booking.booking_protect_price:,.2f}')] if booking.booking_protect_price else []),
        'formatted_total': f'{booking.total:,.2f}',
        # Partner / affiliate checkouts (checkout/partners.py): the names External-Api returned.
        'attribution': {'Partner': cart.partner_name or (f'Partner #{cart.partner_id}' if cart.partner_id else ''),
                        'Partner token': cart.partner_token, 'Click ref': cart.click_ref,
                        'Affiliate': cart.affiliate_name or (f'Affiliate #{cart.affiliate_id}' if cart.affiliate_id else ''),
                        'Affiliate token': cart.affiliate_token, 'UTM medium': cart.affiliate_utm_medium,
                        'UTM content': cart.affiliate_utm_content, 'Reference URL': cart.reference_url,
                        'Checkout URL': cart.checkout_url},
        # Partner / affiliate orders placed on 1Boxoffice (checkout/onebox.py): read-only copy.
        'onebox': {
            'booking_no': booking.booking_no,
            'booking_id': cart.onebox_booking_id,
            'currency': booking.currency,
            'partner_fee': f'{booking.partner_fee:,.2f}',
            'partner_commission': f'{booking.partner_commission:,.2f}',
            'synced_at': booking.onebox_synced_at,
        } if booking.source == cart.SOURCE_ONEBOX else None,
        'supplier_response': json.dumps(booking.supplier_response, indent=2, ensure_ascii=False) if booking.supplier_response else '',
        'dashboard_today': timezone.localdate(),
    }
