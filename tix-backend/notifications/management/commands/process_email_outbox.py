from django.core.management.base import BaseCommand

from notifications.services import process_due


class Command(BaseCommand):
    help = ('Retry emails whose delivery failed (backoff 2, 4, 8, 16, 32 min; then failed, shown in '
            '/admin → Emails). Safe to run every minute; process_bookings runs it too.')

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=100)

    def handle(self, *args, **options):
        sent, failing = process_due(limit=max(1, min(options['limit'], 1000)))
        self.stdout.write(f'Email outbox: {sent} sent, {failing} still failing.')
