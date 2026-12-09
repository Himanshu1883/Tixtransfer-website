from django.core.management.base import BaseCommand

from checkout.booking import (
    book_paid_order,
    booking_enabled,
    check_supplier_status,
    due_bookings,
    late_ticket_alerts,
    release_stale,
    sync_attendees,
)
from checkout.models import Booking
from checkout.supplier_webhooks import retry_order_status_events, send_tickets_email, unsent_deliveries
from notifications.services import process_due


class Command(BaseCommand):
    help = (
        'Book paid orders with SeatsBrokers that are waiting (SeatsBrokers was down, the server '
        'restarted…), resend attendee details that failed, retry failed emails (email outbox). Runs '
        'every minute via the systemd timer. Booking does nothing while SEATSBROKERS_BOOKING_ENABLED is off.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--resync', action='store_true',
            help='Re-read the SeatsBrokers status of EVERY booked order (read-only at SeatsBrokers) and fix ours.',
        )

    def _webhook_backlog(self) -> None:
        # Webhooks are received whether or not booking is switched on (they don't book anything).
        retried = retry_order_status_events()
        if retried:
            self.stdout.write(f'retried {retried} order-status webhook(s)')
        # Deliveries never handed to the email outbox (e.g. received before it existed); the rest
        # are retried by the outbox below.
        for delivery_id in unsent_deliveries():
            if send_tickets_email(delivery_id):
                self.stdout.write(f'delivery {delivery_id}: tickets email sent')
        sent, failing = process_due()
        if sent or failing:
            self.stdout.write(f'email outbox: {sent} sent, {failing} still failing')
        # Customer listings: keep the hold on the seller's card alive until the tickets are delivered.
        from listings.seller_card import renew_expiring_holds
        for booking_no, hold_status in renew_expiring_holds():
            self.stdout.write(f'{booking_no}: seller card hold renewed ({hold_status})')
        # Customer listings published to SeatsBrokers: retries, stock drift, take-downs.
        from listings.sb_sync import reconcile
        for ref, state in reconcile():
            self.stdout.write(f'{ref}: SeatsBrokers copy {state}')
        # Reminders and alerts that depend on time passing (each sent once).
        from listings.emails import upload_reminders
        for listing_ref in upload_reminders():
            self.stdout.write(f'{listing_ref}: upload reminder sent to the seller')
        for booking_no in late_ticket_alerts():
            self.stdout.write(f'{booking_no}: team alerted — tickets not delivered yet')
        # Our own orders still awaiting payment: ask Stripe (buyer closed the tab / webhook missing).
        from checkout.payments import recheck_pending_payments
        for booking_no, status in recheck_pending_payments():
            self.stdout.write(f'{booking_no}: payment re-checked with Stripe → {status}')
        # Partner / affiliate orders placed on 1Boxoffice: refresh their read-only copies (admin).
        from checkout import onebox
        for booking_no, status in onebox.sync_open_orders():
            self.stdout.write(f'{booking_no}: 1Boxoffice order copy refreshed ({status})')
        # Refund protection policies whose report to InsuranceHub failed or was interrupted.
        from checkout import refund_protection
        for booking_no, status in refund_protection.retry_sales():
            self.stdout.write(f'{booking_no}: refund protection policy {status}')

    def handle(self, *args, **options):
        self._webhook_backlog()
        if options['resync']:
            # Read-only (order-history), so allowed even while booking is switched off.
            for booking in Booking.objects.exclude(supplier_booking_no=''):
                before = booking.get_status_display()
                status = check_supplier_status(booking)
                booking.refresh_from_db()
                self.stdout.write(f'{booking.booking_no} ({booking.supplier_booking_no}): SeatsBrokers '
                                  f'{status or "unreadable"} → {before} → {booking.get_status_display()}')
            return
        due = due_bookings()
        if not booking_enabled():
            self.stdout.write(
                f"Booking with SeatsBrokers is OFF (SEATSBROKERS_BOOKING_ENABLED) — {len(due['paid'])} paid "
                'order(s) waiting; nothing sent.'
            )
            return
        for booking_id in due['stale']:
            release_stale(booking_id)
            self.stdout.write(f'released interrupted booking {booking_id}')
        for booking_id in due_bookings()['paid']:
            booking = book_paid_order(booking_id)
            if booking:
                booking.refresh_from_db()
                self.stdout.write(f'{booking.booking_no}: {booking.status}')
        for booking in Booking.objects.filter(pk__in=due['awaiting']):
            self.stdout.write(f'{booking.booking_no}: SeatsBrokers {check_supplier_status(booking) or "unreadable"}')
        for booking in Booking.objects.filter(pk__in=due['attendees']):
            self.stdout.write(f"{booking.booking_no}: attendees {'sent' if sync_attendees(booking) else 'still failing'}")
