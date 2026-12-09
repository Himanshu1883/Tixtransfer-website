from django.core.management.base import BaseCommand

from cms.core_pages import dedupe_singleton_pages


class Command(BaseCommand):
    help = 'Remove duplicate topbar/homepage/footer/auth SitePage rows (keeps oldest per type).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Print what would be merged/deleted without writing.',
        )

    def handle(self, *args, **options):
        lines = dedupe_singleton_pages(dry_run=bool(options['dry_run']))
        if not lines:
            self.stdout.write(self.style.SUCCESS('No duplicate singleton pages found.'))
            return
        for line in lines:
            prefix = 'Would: ' if options['dry_run'] else 'Done: '
            self.stdout.write(prefix + line)
        if not options['dry_run']:
            self.stdout.write(self.style.SUCCESS('Singleton page repair finished.'))
