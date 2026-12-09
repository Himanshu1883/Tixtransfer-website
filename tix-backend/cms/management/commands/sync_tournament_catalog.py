from django.core.management.base import BaseCommand

from cms.public_cache import bump_public_cache
from cms.content.tournament_catalog_sync import sync_tournament_catalog_fast


class Command(BaseCommand):
    help = (
        'Fast sync: tournament storefront_href + CMS entity pages for '
        '/api/cms/tournaments/ and directory APIs (bulk, no --force copy rewrite).'
    )

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=10_000)
        parser.add_argument(
            '--full-sections',
            action='store_true',
            help='Also ensure all tournament section shells exist (slower).',
        )

    def handle(self, *args, **options):
        limit = int(options['limit'] or 10_000)
        full = bool(options.get('full_sections'))

        def log(msg: str) -> None:
            self.stdout.write(msg)
            self.stdout.flush()

        count = sync_tournament_catalog_fast(
            limit=limit,
            ensure_sections=full,
            apply_priority_packs=True,
            log=log,
        )
        bump_public_cache()
        self.stdout.write(self.style.SUCCESS(f'Synced {count} tournament(s); public CMS cache bumped.'))
