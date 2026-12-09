"""Made-up data for previews and test sends in the template editor: the same names the real
senders pass, so a template that previews well also sends well. Never real customer data."""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.utils import timezone


def _origin() -> str:
    return getattr(settings, 'PUBLIC_API_BASE_URL', '').rstrip('/') or 'https://api.example.com'


def _event() -> dict:
    return {
        'event_name': 'Arsenal vs Chelsea', 'tournament': 'Premier League',
        'event_date': 'Saturday, 14 March 2027 · 17:30', 'venue': 'Emirates Stadium, London, United Kingdom',
        'seat': 'Longside Lower · Block 12 · Row 8', 'ticket_type': 'E-ticket', 'site_url': settings.FRONTEND_URL,
        'first_name': 'Sam', 'customer_name': 'Sam Fan',
    }


def _order() -> dict:
    booking = {'pk': 1, 'booking_no': '1BO-SAMPLE1', 'quantity': 2, 'currency': 'GBP', 'total': '240.00',
               'email': 'fan@example.com', 'dialing_code': '+44', 'mobile': '7700900123',
               'supplier_booking_no': 'SB-100200', 'get_status_display': 'Confirmed'}
    card = {'event_month': 'Mar', 'event_day': '14', 'event_year': '2027', 'event_time': '17:30',
            'stadium': 'Emirates Stadium', 'ticket_category': 'Longside Lower', 'section': 'Home', 'block': '12',
            'row': '8', 'listing_notes': 'Tickets Seated In Pairs, Away fans not allowed', 'phone': '+44 7700900123',
            'purchase_date': '13 March 2027 - 10:57', 'purchase_datetime': '2027-03-13 10:57:27',
            'payment_status': 'Paid', 'payment_method': 'Online', 'ticket_total': '200.00', 'service_fee': '40.00',
            'seller': 'SeatsBrokers', 'cost_per_ticket': '100.00', 'courier': '', 'tracking_number': '',
            'partner': 'Sample Partner', 'partner_fee': '12.00'}
    return {**_event(), **card, 'booking': booking, 'admin_url': f'{_origin()}/admin/orders/1/',
            'attendees': [{'first_name': 'Sam', 'last_name': 'Fan'}, {'first_name': 'Alex', 'last_name': 'Fan'}]}


def _cart() -> dict:
    return {**_event(), 'quantity': 2, 'total': '240.00', 'currency': 'GBP', 'phone': '+44 7700900123',
            'cart': {'pk': '6f1c2a90-sample', 'email': 'fan@example.com', 'partner_token': '', 'click_ref': ''},
            'created_at': '14 Mar 2027 10:00 GMT', 'stage_label': 'Tickets were reserved, payment not completed',
            'admin_url': f'{_origin()}/admin/orders/?q=6f1c2a90-sample',
            'resume_url': f'{settings.FRONTEND_URL}/en/go-to-cart?token=sample&source_id=abandoned_cart'}


def _application(is_admin: bool) -> dict:
    application = {'pk': 1, 'first_name': 'Jane', 'last_name': 'Seller', 'email': 'jane@example.com',
                   'phone': '+44 7700900456', 'city': 'London', 'country': 'GB', 'created_at': timezone.now(),
                   'get_seller_type_display': 'Individual'}
    return {'application': application, 'is_admin': is_admin, 'arabic': False,
            'admin_url': f'{_origin()}/admin/seller-applications/1/'}


def _listing() -> dict:
    listing = {'public_ref': 'L-SAMPLE', 'card_last4': '4242', 'quantity': 2, 'currency': 'GBP', 'price': '100.00',
               'rejection_reason': 'The seat section doesn’t match the venue map.',
               'user': {'name': 'Jane Seller', 'email': 'jane@example.com'}}
    return {'listing': listing, 'event': 'Arsenal vs Chelsea', 'seat': 'Longside Lower · Block 12 · Row 8',
            'site_url': settings.FRONTEND_URL, 'admin_url': f'{_origin()}/admin/listings/sample/'}


def _sale() -> dict:
    return {'quantity': 2, 'currency': 'GBP', 'amount': '200.00'}


def _ticket_request() -> dict:
    return {'ticket_request': {
        'pk': 1, 'full_name': 'Sam Fan', 'email': 'fan@example.com', 'phone': '+44 7700900123',
        'event_name': 'Coldplay — Wembley Stadium', 'event_date': '20 August 2027', 'venue': 'Wembley Stadium, London',
        'quantity': 4, 'seating_notes': 'Together, lower tier', 'budget': 'GBP 150 per ticket',
        'message': 'Birthday surprise — seats together please.'}}


def sample_context(key: str, requested_by: str = '') -> dict:
    code = {'display_name': 'Sam', 'code': '482913', 'expires_minutes': settings.OTP_EXPIRE_MINUTES}
    samples = {
        'auth.signup_code': code, 'auth.password_reset_code': code, 'auth.verify_email_code': code,
        'auth.welcome': {'display_name': 'Sam'}, 'auth.password_changed': {'display_name': 'Sam'},
        'seller_application.receipt': _application(False),
        'seller_application.admin_alert': _application(True),
        'cart.abandoned_alert': _cart(), 'cart.abandoned_reminder': _cart(),
        'order.team_alert': _order(), 'order.confirmed': _order(),
        'order.failed': {**_order(), 'reason': 'The seller could not confirm these seats.', 'refunded': True},
        'order.failed_team': {**_order(), 'reason': 'The seller could not confirm these seats.', 'refunded': True},
        'order.tickets': {
            **_order(), 'updated': False, 'partial': False,
            'delivery': {'kind_label': 'E-ticket', 'delivery_provider': '', 'tracking_number': '', 'tracking_link': ''},
            'tickets': [{'file': {'serial': n, 'qr_link_android': '', 'qr_link_ios': ''},
                         'url': f'{settings.FRONTEND_URL}/tickets/sample-{n}'} for n in (1, 2)],
            'instructions': [],
        },
        'listing.sold': {**_listing(), 'sale': {'quantity': 2, 'currency': 'GBP', 'amount': '200.00'},
                         'upload_by': timezone.localdate() + timedelta(days=10)},
        'listing.seller_charged': {**_listing(), 'currency': 'GBP', 'amount': '150.00',
                                   'reason': 'Tickets never arrived'},
        'order.received': {**_order(), 'from_listing': False},
        'order.refunded': _order(),
        'order.refund_failed_team': {**_order(), 'error': 'Stripe refund failed: The charge was already disputed.',
                                     'requested_by': 'admin@example.com'},
        'order.late_tickets_team': {**_order(), 'hours_left': 46},
        'seller_application.approved': _application(False),
        'seller_application.rejected': _application(False),
        'listing.submitted': _listing(), 'listing.review_team': _listing(),
        'listing.approved': _listing(), 'listing.rejected': _listing(),
        'listing.upload_reminder': {**_listing(), 'sale': _sale(), 'upload_by': timezone.localdate() + timedelta(days=2)},
        'listing.delivered': {**_listing(), 'sale': _sale(), 'hold_released': True},
        'listing.hold_failed': {**_listing(), 'sale': _sale(), 'reason': 'Your card was declined.',
                                'booking': {'booking_no': '1BO-SAMPLE1'}},
        'listing.hold_failed_team': {**_listing(), 'sale': _sale(), 'reason': 'Your card was declined.',
                                     'booking': {'booking_no': '1BO-SAMPLE1'}},
        'ticket_request.received': _ticket_request(), 'ticket_request.team_alert': _ticket_request(),
        'system.test': {'requested_by': requested_by},
    }
    return samples.get(key, {})


def variables(key: str) -> list[str]:
    """The names a template can use, for the editor's side panel."""
    names = []

    def walk(prefix: str, value) -> None:
        if isinstance(value, dict):
            for name, child in value.items():
                walk(f'{prefix}.{name}' if prefix else name, child)
        elif isinstance(value, list):
            names.append(f'{prefix} (list)')
        else:
            names.append(prefix)

    base = {'site_url': ''}
    walk('', {**base, **sample_context(key)})
    return names
