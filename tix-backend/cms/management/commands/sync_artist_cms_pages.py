from django.core.management.base import BaseCommand

from cms.pages.factory import sync_all_artist_entity_pages


class Command(BaseCommand):
    help = 'Create or update CMS entity detail pages for every artist in the catalog.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--limit',
            type=int,
            default=5000,
            help='Maximum number of artists to sync (default 5000).',
        )

    def handle(self, *args, **options):
        count = sync_all_artist_entity_pages(limit=options['limit'])
        self.stdout.write(self.style.SUCCESS(f'Synced {count} artist CMS page(s).'))
