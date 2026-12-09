"""Post a sample SeatsBrokers webhook for one of OUR orders to OUR endpoint — to test the receiver on
staging without SeatsBrokers (nothing is sent to SeatsBrokers, nothing is booked).

    python manage.py simulate_seatsbrokers_webhook 1BO-9BLE3H fulfilment
    python manage.py simulate_seatsbrokers_webhook 1BO-9BLE3H fulfilment --courier
    python manage.py simulate_seatsbrokers_webhook 1BO-9BLE3H status --status Confirmed
    python manage.py simulate_seatsbrokers_webhook 1BO-9BLE3H fulfilment --url https://sandbox-api.1boxoffice.com

A status webhook is always verified with SeatsBrokers' order-history, so the order ends up with
SeatsBrokers' real status whatever --status says (that's the point of the check).
"""

import base64
import json

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from checkout.models import Booking

_PDF = (
    b'%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n'
    b'3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 144]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n'
    b'4 0 obj<</Length 64>>stream\nBT /F1 14 Tf 20 70 Td (TEST TICKET - NOT VALID FOR ENTRY) Tj ET\nendstream endobj\n'
    b'5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n'
)


class Command(BaseCommand):
    help = 'Post a sample SeatsBrokers webhook (fulfilment / status) for one of our orders to our own endpoint.'

    def add_arguments(self, parser):
        parser.add_argument('booking_no', help='Our order reference, e.g. 1BO-9BLE3H')
        parser.add_argument('kind', choices=('fulfilment', 'status'))
        parser.add_argument('--status', default='Confirmed', help='booking_status_label for a status webhook')
        parser.add_argument('--courier', action='store_true', help='Fulfilment by courier (tracking, no PDFs)')
        parser.add_argument('--tickets', type=int, help='How many tickets to deliver (default: the order quantity)')
        parser.add_argument('--url', default='', help='API base URL (default PUBLIC_API_BASE_URL or http://127.0.0.1:8000)')

    def handle(self, *args, **options):
        if not settings.SEATSBROKERS_WEBHOOK_SECRET:
            raise CommandError('SEATSBROKERS_WEBHOOK_SECRET is not set — the webhook endpoint is disabled.')
        booking = Booking.objects.filter(booking_no=options['booking_no']).first()
        if booking is None:
            raise CommandError(f"No order {options['booking_no']}.")
        event = booking.event_snapshot or {}
        base = (options['url'] or getattr(settings, 'PUBLIC_API_BASE_URL', '') or 'http://127.0.0.1:8000').rstrip('/')

        if options['kind'] == 'status':
            path = 'order-status'
            payload = {
                'bg_id': 0, 'booking_no': booking.supplier_booking_no or 'SIMULATED',
                'external_order_id': booking.booking_no, 'booking_status': 1,
                'booking_status_label': options['status'], 'match_name': event.get('match_name', ''),
                'quantity': booking.quantity, 'simulated': True,
            }
        else:
            path = 'ticket-fullfillment'
            count = options['tickets'] or booking.quantity
            payload = {
                'event': 'ticketfullfillment.paper' if options['courier'] else 'ticketfullfillment.eticket',
                'booking_no': booking.supplier_booking_no or 'SIMULATED', 'externalOrderId': booking.booking_no,
                'bg_id': 0, 'partner_id': settings.SEATSBROKERS_PARTNER_ID or 0, 'simulated': True,
                'tickets': [] if options['courier'] else [
                    {'serial': n, 'qr_link_android': '', 'qr_link_ios': '',
                     'file_name': f'{booking.booking_no}-ticket-{n}.pdf',
                     'file_content': base64.b64encode(_PDF).decode(), 'mime_type': 'application/pdf'}
                    for n in range(1, count + 1)
                ],
                'triggered_at': timezone.now().strftime('%Y-%m-%d %H:%M:%S'),
                'delivery_information': {
                    'delivery_provider': 'DHL' if options['courier'] else '',
                    'tracking_number': 'SIM123456' if options['courier'] else '',
                    'tracking_link': 'https://www.dhl.com/' if options['courier'] else '',
                    'pod_file': {'file_name': '', 'file_content': '', 'mime_type': 'application/pdf'},
                },
                'instruction_files': {'file_name': f'{booking.booking_no}-instructions.pdf',
                                      'file_content': base64.b64encode(_PDF).decode(), 'mime_type': 'application/pdf'},
            }

        url = f'{base}/api/webhooks/seatsbrokers/{settings.SEATSBROKERS_WEBHOOK_SECRET}/{path}/'
        response = requests.post(url, data=json.dumps(payload), headers={'Content-Type': 'application/json'}, timeout=60)
        self.stdout.write(f'POST {base}/api/webhooks/seatsbrokers/<secret>/{path}/ -> {response.status_code} {response.text[:200]}')
        booking.refresh_from_db()
        self.stdout.write(f'{booking.booking_no}: {booking.get_status_display()} (status webhooks finish in the background)')
