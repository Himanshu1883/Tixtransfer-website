"""Repeatable bilingual blog catch-up using validated production source snapshots."""
import gzip
import json
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from cms.public_cache import batch_public_cache_invalidation


class Command(BaseCommand):
    help = 'Import the complete bilingual blog seed; --refresh captures fresh production sitemaps before launch.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--refresh', action='store_true')
        parser.add_argument('--actor-email', required=True)
        parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[2] / 'seed_data/blog_launch_source.json.gz')
        parser.add_argument('--report', type=Path, default=Path('/tmp/uat-blog-sync.json'))

    def handle(self, *args, **options):
        source = options['source']
        if options['refresh']:
            source = options['report'].with_name(options['report'].stem + '-source.json.gz')
            call_command('export_blog_launch_source', output=str(source),
                report=str(options['report'].with_name(options['report'].stem + '-source.json')),
                workers=3, stdout=self.stdout)
        with gzip.open(source, 'rt', encoding='utf-8') as stream:
            bundle = json.load(stream)
        if bundle.get('gaps') or not bundle.get('posts'):
            raise CommandError('Incomplete blog source; no changes saved.')
        for row in bundle['posts']:
            if not all(row.get(locale, {}).get('content_html') for locale in ('en', 'ar')):
                raise CommandError(f"Missing bilingual article: {row.get('slug')}; no changes saved.")
        # Keep established editorial edits and draft/index decisions. Newly
        # published production articles are added at their original slugs.
        with batch_public_cache_invalidation(), transaction.atomic():
            call_command('import_blog_launch_source', source=str(source), apply=options['apply'],
                repair_incomplete_arabic=True, actor_email=options['actor_email'],
                report=str(options['report']), stdout=self.stdout)
