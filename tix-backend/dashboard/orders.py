"""Read-only filters, summaries and exports for the orders dashboard (bookings only)."""

import csv
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.db.models import Count, Exists, OuterRef, Q, Subquery, Sum
from django.db.models.functions import TruncDate, Upper
from django.http import HttpResponse
from django.utils import timezone

from api.models import Event
from checkout.models import Booking, Cart, Payment


STATUS_OPTIONS = Booking.STATUS_CHOICES
PENDING_STATUSES = (Booking.STATUS_PENDING_PAYMENT, Booking.STATUS_PAID, Booking.STATUS_BOOKING, Booking.STATUS_AWAITING_CONFIRMATION)
PAYMENT_LABELS = {'succeeded': 'Successful', 'processing': 'Processing', 'requires_action': 'Action required',
                  'requires_payment_method': 'Payment method needed', 'requires_confirmation': 'Awaiting confirmation',
                  'requires_capture': 'Authorized', 'canceled': 'Cancelled'}


def filter_orders(params):
    queryset = Booking.objects.prefetch_related('payments').annotate(
        has_successful_payment=Exists(Payment.objects.filter(booking_id=OuterRef('pk'), status='succeeded')),
        latest_payment_status=Subquery(Payment.objects.filter(booking_id=OuterRef('pk')).order_by('-created_at', '-pk').values('status')[:1]),
    )
    search = (params.get('q') or '').strip()
    status = params.get('status', '')
    currency = (params.get('currency') or '').strip().upper()
    errors = []
    dates = {}
    for key in ('start_date', 'end_date'):
        value = params.get(key, '')
        try:
            dates[key] = date.fromisoformat(value) if value else None
        except ValueError:
            dates[key] = None
            errors.append('Enter a valid date in YYYY-MM-DD format.')
    if dates['start_date'] and dates['end_date'] and dates['start_date'] > dates['end_date']:
        errors.append('The end date must be on or after the start date.')

    if search:
        queryset = queryset.filter(
            Q(booking_no__icontains=search) | Q(supplier_booking_no__icontains=search)
            | Q(email__icontains=search) | Q(first_name__icontains=search)
            | Q(last_name__icontains=search) | Q(event_id__icontains=search)
            | Q(ticket_id__icontains=search) | Q(event_snapshot__match_name__icontains=search)
            | Q(ticket_snapshot__seat_category__icontains=search)
            | Q(ticket_snapshot__category__icontains=search)
            | Q(payments__payment_intent_id=search)
        ).distinct()

    if status not in dict(STATUS_OPTIONS):
        status = ''
    if status:
        queryset = queryset.filter(status=status)
    if currency:
        queryset = queryset.filter(currency__iexact=currency)
    bucket = params.get('bucket', '')
    if bucket == 'pending':
        queryset = queryset.filter(status__in=PENDING_STATUSES)
    elif bucket in ('confirmed', 'failed', 'refunded'):
        queryset = queryset.filter(status=bucket)
    else:
        bucket = ''
    selections = {key: (params.get(key) or '').strip() for key in ('event', 'delivery', 'payment', 'supplier', 'country')}
    if selections['event']:
        queryset = queryset.filter(event_id=selections['event'])
    if selections['delivery']:
        queryset = queryset.filter(ticket_snapshot__ticket_type=selections['delivery'])
    if selections['supplier']:
        queryset = queryset.filter(supplier_status=selections['supplier'])
    if selections['country']:
        queryset = queryset.filter(event_snapshot__country_name=selections['country'])
    if selections['payment'] == 'successful':
        queryset = queryset.filter(Q(paid_at__isnull=False) | Q(has_successful_payment=True))
    elif selections['payment'] == 'unpaid':
        queryset = queryset.filter(paid_at__isnull=True, has_successful_payment=False)
    elif selections['payment'] in PAYMENT_LABELS:
        queryset = queryset.filter(latest_payment_status=selections['payment'])
    else:
        selections['payment'] = ''
    if errors:
        queryset = queryset.none()
    else:
        if dates['start_date']:
            queryset = queryset.filter(created_at__date__gte=dates['start_date'])
        if dates['end_date']:
            queryset = queryset.filter(created_at__date__lte=dates['end_date'])
    sort = 'oldest' if params.get('sort') == 'oldest' else 'newest'
    queryset = queryset.order_by('created_at' if sort == 'oldest' else '-created_at', 'pk')
    per_page = params.get('per_page', '10')
    per_page = int(per_page) if per_page in ('10', '25', '50', '100') else 10
    return queryset, {
        'search': search, 'selected_status': status, 'selected_currency': currency,
        'start_date': dates['start_date'].isoformat() if dates['start_date'] else '',
        'end_date': dates['end_date'].isoformat() if dates['end_date'] else '',
        'filter_errors': errors, 'sort': sort, 'per_page': per_page,
        'selected_bucket': bucket, **{f'selected_{key}': value for key, value in selections.items()},
    }


def order_stats():
    counts = {row['status']: row['n'] for row in Booking.objects.values('status').annotate(n=Count('pk'))}
    stats = {
        'total': sum(counts.values()),
        'in_progress': counts.get(Booking.STATUS_PAID, 0) + counts.get(Booking.STATUS_BOOKING, 0)
        + counts.get(Booking.STATUS_AWAITING_CONFIRMATION, 0),
        'confirmed': counts.get(Booking.STATUS_CONFIRMED, 0) + counts.get(Booking.STATUS_PARTIALLY_FULFILLED, 0)
        + counts.get(Booking.STATUS_FULFILLED, 0),
        'awaiting_payment': counts.get(Booking.STATUS_PENDING_PAYMENT, 0),
        'problems': counts.get(Booking.STATUS_FAILED, 0) + counts.get(Booking.STATUS_REFUNDED, 0),
        'pending': sum(counts.get(status, 0) for status in PENDING_STATUSES),
        'failed': counts.get(Booking.STATUS_FAILED, 0), 'refunded': counts.get(Booking.STATUS_REFUNDED, 0),
    }
    for key in ('in_progress', 'confirmed', 'pending', 'problems'):
        stats[f'{key}_percent'] = round(stats[key] * 100 / stats['total']) if stats['total'] else 0
    return stats


def order_activity():
    """Seven daily order counts for the summary sparklines (never synthetic trends)."""
    today = timezone.localdate()
    days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
    series = {key: dict.fromkeys(days, 0) for key in ('total', 'confirmed', 'pending', 'problems', 'paid')}
    rows = Booking.objects.filter(created_at__date__gte=days[0], created_at__date__lte=today).annotate(
        day=TruncDate('created_at'),
    ).values('day', 'status').annotate(count=Count('pk'), paid=Count('pk', filter=Q(paid_at__isnull=False))).order_by()
    for row in rows:
        day, status = row['day'], row['status']
        series['total'][day] += row['count']
        series['paid'][day] += row['paid']
        key = 'confirmed' if status == Booking.STATUS_CONFIRMED else 'pending' if status in PENDING_STATUSES else 'problems' if status in (Booking.STATUS_FAILED, Booking.STATUS_REFUNDED) else None
        if key:
            series[key][day] += row['count']
    return {key: [{'label': day.strftime('%d %b'), 'count': count, 'height': max(6, round(count / (max(values.values()) or 1) * 100))}
                  for day, count in values.items()] for key, values in series.items()}


def order_filter_options():
    bookings = Booking.objects.order_by()
    events = {}
    for event_id, snapshot in bookings.values_list('event_id', 'event_snapshot').iterator(chunk_size=500):
        events[event_id] = (snapshot.get('match_name') if isinstance(snapshot, dict) else '') or event_id
    def options(field):
        return sorted({str(value) for value in bookings.values_list(field, flat=True).distinct() if value}, key=str.casefold)
    return {'event_options': sorted(events.items(), key=lambda pair: pair[1].casefold()),
            'delivery_options': options('ticket_snapshot__ticket_type'), 'supplier_options': options('supplier_status'),
            'country_options': options('event_snapshot__country_name'),
            'payment_options': [('successful', 'Payment received'), ('unpaid', 'No successful payment'),
                                *[(key, label) for key, label in PAYMENT_LABELS.items() if key != 'succeeded']]}


def order_currencies():
    return Booking.objects.annotate(code=Upper('currency')).exclude(code='').values_list('code', flat=True).order_by('code').distinct()


def revenue_summary(period):
    period = period if period in ('all', 'month', '30days', 'today') else 'all'
    # Only paid bookings are revenue. Refunded/cancelled bookings are excluded.
    bookings = Booking.objects.filter(
        paid_at__isnull=False,
        status__in=(Booking.STATUS_PAID, Booking.STATUS_BOOKING, Booking.STATUS_AWAITING_CONFIRMATION,
                    Booking.STATUS_CONFIRMED, Booking.STATUS_PARTIALLY_FULFILLED, Booking.STATUS_FULFILLED,
                    Booking.STATUS_FAILED),
    )
    today = timezone.localdate()
    start = {'today': today, 'month': today.replace(day=1), '30days': today - timedelta(days=29)}.get(period)
    if start:
        bookings = bookings.filter(paid_at__date__gte=start)
    totals = bookings.annotate(code=Upper('currency')).values('code').annotate(amount=Sum('total')).order_by('code')
    return period, [{'currency': row['code'], 'amount': f"{row['amount']:,.2f}"} for row in totals]


def _local(value):
    return timezone.localtime(value).strftime('%d %b %Y, %H:%M') if value else '—'


def enrich_order_rows(rows):
    events = {
        event.event_id: event for event in Event.objects.filter(
            event_id__in={row['booking'].event_id for row in rows}
        ).only('event_id', 'bg_image', 'stadium_image', 'team_image_a')
    }
    # Orders opened through a partner's or affiliate's link: the name resolved at checkout.
    partners = {
        booking_pk: partner or (f'{affiliate} (affiliate)' if affiliate else '')
        for booking_pk, partner, affiliate in Cart.objects.filter(booking__in=[row['booking'].pk for row in rows])
        .exclude(partner_name='', affiliate_name='').values_list('booking__pk', 'partner_name', 'affiliate_name')
    }
    details = {}
    for row in rows:
        booking = row['booking']
        row['partner'] = partners.get(booking.pk, '')
        row['initials'] = ''.join(part[0] for part in row['customer'].split()[:2]).upper() or 'G'
        event = events.get(booking.event_id)
        snapshot = booking.event_snapshot if isinstance(booking.event_snapshot, dict) else {}
        ticket = booking.ticket_snapshot if isinstance(booking.ticket_snapshot, dict) else {}
        payments = list(booking.payments.all())
        row['payment_received'] = bool(booking.paid_at or any(p.status == 'succeeded' for p in payments))
        row['payment_label'] = 'Successful' if row['payment_received'] else PAYMENT_LABELS.get(row['payment_status'], row['payment_status'] or 'Not started')
        row['payment_provider'] = (
            payments[0].provider.title() if payments
            else '1Boxoffice' if booking.source == Cart.SOURCE_ONEBOX else ''  # older partner orders: paid via 1Boxoffice
        )
        row['venue_label'] = ', '.join(str(snapshot[key]) for key in ('stadium_name', 'city_name') if snapshot.get(key))
        row['ticket_location'] = ' / '.join(str(ticket[key]) for key in ('block', 'row') if ticket.get(key))
        row['delivery_type'] = ticket.get('ticket_type') or ''
        row['image'] = (
            (event.bg_image or event.stadium_image if event else '')
            or snapshot.get('stadium_image') or snapshot.get('team_image_a')
            or (event.team_image_a if event else '')
        )
        try:
            amount = Decimal(str(row['amount']))
            row['formatted_amount'] = f'{amount:,.2f}' if amount.is_finite() else '—'
        except (InvalidOperation, ValueError, TypeError):
            row['formatted_amount'] = '—'
        row['currency'] = str(row['currency'] or '').upper()
        details[str(booking.pk)] = {
            'Order': booking.booking_no, 'SeatsBrokers ref': booking.supplier_booking_no or '—',
            'Customer': row['customer'] or 'Guest', 'Email': booking.email or '—',
            'Event': row['event'], 'Tickets': f"{booking.quantity} × {row['ticket']}",
            'Status': row['status_label'], 'Payment': row['payment_status'] or '—',
            'Total': f"{row['currency']} {row['formatted_amount']}".strip(),
            'Created': _local(booking.created_at), 'Paid': _local(booking.paid_at),
            'Confirmed': _local(booking.confirmed_at),
            **({'Partner': row['partner']} if row['partner'] else {}),
        }
    return details


def export_orders(queryset, selected, row_builder):
    if selected:
        ids = [int(value) for value in selected if str(value).isdigit()]
        queryset = queryset.filter(pk__in=ids)
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="orders.csv"'
    writer = csv.writer(response)
    writer.writerow(['Order', 'SeatsBrokers ref', 'Customer', 'Email', 'Event', 'Quantity', 'Ticket',
                     'Status', 'Payment', 'Currency', 'Total', 'Created'])
    for booking in queryset.iterator(chunk_size=500):
        row = row_builder([booking])[0]
        values = [booking.booking_no, booking.supplier_booking_no, row['customer'] or 'Guest', booking.email,
                  row['event'], booking.quantity, row['ticket'], row['status_label'], row['payment_status'],
                  row['currency'], row['amount'], booking.created_at.isoformat()]
        # Customer/snapshot text must stay text when opened in a spreadsheet.
        writer.writerow([
            "'" + str(value) if str(value).lstrip().startswith(('=', '+', '-', '@')) else value
            for value in values
        ])
    return response
