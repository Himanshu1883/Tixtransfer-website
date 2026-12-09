from django.core.management.base import BaseCommand
from cms.event_lifecycle import refresh_ended_events

class Command(BaseCommand):
    help = 'Mark elapsed occurrences ended and queue editorial ending reviews.'
    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=200)
        parser.add_argument('--after', default='')
    def handle(self, *args, **options):
        self.stdout.write(str(refresh_ended_events(options['limit'], options['after'])))
