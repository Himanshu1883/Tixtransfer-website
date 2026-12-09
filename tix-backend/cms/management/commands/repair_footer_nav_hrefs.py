from __future__ import annotations

from django.core.management.base import BaseCommand

from cms.catalog.navigation import sync_footer_nav_hrefs
from cms.public_cache import bump_public_cache


class Command(BaseCommand):
    help = 'Align footer column NavItem.href values with topbar navigation / catalog paths.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Count rows that would change without saving.',
        )

    def handle(self, *args, **options):
        dry_run = bool(options['dry_run'])
        count = sync_footer_nav_hrefs(dry_run=dry_run)
        if not dry_run and count:
            bump_public_cache()
        self.stdout.write(
            self.style.SUCCESS(
                f'Footer nav hrefs {"would update" if dry_run else "updated"}: {count}'
            )
        )
