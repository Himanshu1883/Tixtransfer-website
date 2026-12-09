from django.core.management.base import BaseCommand, CommandError
from cms.extra_standings import refresh_laliga

class Command(BaseCommand):
    help = 'Refresh the official La Liga standings snapshot.'

    def handle(self, *args, **options):
        try:
            result = refresh_laliga()
        except Exception as exc:
            raise CommandError(f'La Liga standings refresh failed: {exc}') from exc
        self.stdout.write(self.style.SUCCESS(f"La Liga standings refreshed: {result['season']} ({len(result['rows'])} teams)."))
