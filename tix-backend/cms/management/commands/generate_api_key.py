from django.core.management.base import BaseCommand

from cms.models import SiteConfiguration


class Command(BaseCommand):
    help = 'Generate a new catalog API key in SiteConfiguration (prints once to stdout).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--rotate',
            action='store_true',
            help='Replace an existing database key.',
        )

    def handle(self, *args, **options):
        config = SiteConfiguration.load()
        if config.api_key and not options['rotate']:
            self.stderr.write(
                'An API key is already stored. Use --rotate to replace it, or use the admin UI.'
            )
            return
        key = SiteConfiguration.rotate_api_key()
        self.stdout.write(self.style.SUCCESS('New API key (store securely; shown once):'))
        self.stdout.write(key)
