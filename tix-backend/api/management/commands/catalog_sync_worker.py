import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from api.services.catalog_jobs import worker_once


class Command(BaseCommand):
    help = 'Process manual and due scheduled catalog syncs. Use --once for cron, or run continuously under Supervisor/systemd.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true')

    def handle(self, *args, **options):
        idle_seconds = 5
        while True:
            close_old_connections()
            worked = worker_once()
            if options['once']:
                return
            idle_seconds = 5 if worked else min(30, idle_seconds + 5)
            time.sleep(idle_seconds)
