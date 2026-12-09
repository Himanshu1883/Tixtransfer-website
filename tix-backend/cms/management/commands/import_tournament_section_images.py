"""Import distinct tournament photos into the existing CMS S3 library."""
from __future__ import annotations

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from cms.tournament_web_images import run_import


class Command(BaseCommand):
    help = 'Find related web photos, upload to S3, and replace automatic tournament section images while preserving admin edits.'

    def add_arguments(self, parser):
        parser.add_argument('--slug', default='', help='Limit the import to one tournament.')
        parser.add_argument('--report', default='/tmp/tournament-image-report.json')
        parser.add_argument('--dry-run', action='store_true')
        # Compatibility with the initial rollout command; related photos are now the default.
        parser.add_argument('--related-web', action='store_true', help='Related web photos are always used.')

    def handle(self, *args, **options):
        if not settings.USE_S3_CMS_MEDIA:
            raise CommandError('S3 CMS media must be enabled.')
        reports = run_import(
            slug=options['slug'],
            report_path=options['report'],
            dry_run=options['dry_run'],
            stdout=self.stdout,
        )
        updated = sum(len(row['updated']) for row in reports)
        missing = sum(len(row['missing']) for row in reports)
        self.stdout.write(f'Updated {updated} section images; {missing} still need a suitable photo. Report: {options["report"]}')
