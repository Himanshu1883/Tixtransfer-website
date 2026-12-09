import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from storefront.jobs import request_rebuild, rebuild_pending
from storefront.invalidation import deliver_pending


class Command(BaseCommand):
    help = 'Build bounded storefront snapshots; run continuously under a process supervisor.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true')
        parser.add_argument('--rebuild', action='store_true')

    def handle(self, *args, **options):
        if options['rebuild']:
            request_rebuild()
        last_refresh = time.monotonic()
        while True:
            close_old_connections()
            # Refresh time-dependent upcoming-event eligibility even without writes.
            if time.monotonic() - last_refresh >= 60:
                request_rebuild()
                last_refresh = time.monotonic()
            deliver_pending()
            count = rebuild_pending()
            deliver_pending()
            if options['once']:
                self.stdout.write(f'Built {count} storefront snapshots.')
                return
            time.sleep(2)
