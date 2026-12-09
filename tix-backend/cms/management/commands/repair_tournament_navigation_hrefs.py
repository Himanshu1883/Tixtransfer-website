from __future__ import annotations

from django.core.management.base import BaseCommand

from cms.catalog.tournament_nav_hrefs import sync_canonical_tournament_storefront_hrefs


class Command(BaseCommand):
    help = (
        'Remove legacy football-hub prefixes from tournament links and preserve admin paths: '
        'persist canonical storefront_href on catalog rows and bump CMS cache. '
        'Designed to finish within ~1 minute.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--max-seconds',
            type=float,
            default=55.0,
            help='Stop scanning after this many seconds (default: 55).',
        )

    def handle(self, *args, **options):
        max_seconds = float(options['max_seconds'] or 55.0)
        if max_seconds > 60:
            self.stdout.write(self.style.WARNING('Clamping --max-seconds to 60.'))
            max_seconds = 60.0

        stats = sync_canonical_tournament_storefront_hrefs(max_seconds=max_seconds)
        msg = (
            f"Scanned {stats['scanned']} tournament(s), updated {stats['updated']} "
            f"storefront_href in {stats['elapsed_seconds']}s."
        )
        if stats.get('hit_time_limit'):
            msg += ' (time limit reached — re-run to process remaining rows.)'
        self.stdout.write(self.style.SUCCESS(msg))
        self.stdout.write(
            'Public CMS cache bumped. Re-fetch GET /api/cms/navigation/ to verify mega menu hrefs.'
        )
