from django.core.management.base import BaseCommand

from cms.pages.factory import (
    sync_all_artist_entity_pages,
    sync_all_event_entity_pages,
    sync_all_team_entity_pages,
    sync_all_tournament_entity_pages,
)


class Command(BaseCommand):
    help = 'Create or update CMS entity detail pages for artists, teams, and tournaments.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=5000)
        parser.add_argument(
            '--kind',
            choices=('all', 'artist', 'team', 'tournament', 'event'),
            default='all',
        )

    def handle(self, *args, **options):
        limit = options['limit']
        kind = options['kind']
        counts: list[str] = []
        if kind in ('all', 'artist'):
            counts.append(f'artists={sync_all_artist_entity_pages(limit=limit)}')
        if kind in ('all', 'team'):
            counts.append(f'teams={sync_all_team_entity_pages(limit=limit)}')
        if kind in ('all', 'tournament'):
            counts.append(f'tournaments={sync_all_tournament_entity_pages(limit=limit)}')
        if kind in ('all', 'event'):
            counts.append(f'events={sync_all_event_entity_pages(limit=limit)}')
        self.stdout.write(self.style.SUCCESS('Synced ' + ', '.join(counts)))
