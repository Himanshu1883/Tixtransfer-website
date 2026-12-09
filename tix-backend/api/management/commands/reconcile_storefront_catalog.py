import json
from contextlib import nullcontext
from pathlib import Path
from django.db import connection
from django.core.management.base import BaseCommand, CommandError
from api.services.catalog_reconciliation import reconcile
from cms.public_cache import batch_public_cache_invalidation, bump_public_cache, clear_stable_catalog_blobs


class Command(BaseCommand):
    help = 'Reconcile categories and performers against bundled verified public sources. Preview by default.'

    def add_arguments(self, parser):
        parser.add_argument('--categories-only', action='store_true')
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--report', required=True, help='JSON audit destination.')

    def handle(self, *args, **options):
        from api.services.catalog_jobs import catalog_lock
        lock = catalog_lock() if options['apply'] and connection.vendor == 'mysql' else nullcontext(True)
        with lock as acquired, batch_public_cache_invalidation() as publication:
            if not acquired:
                raise CommandError('Catalogue sync is running; retry after it finishes.')
            if options['categories_only']:
                from api.services.category_taxonomy import repair_categories
                report = repair_categories(apply=options['apply'])
            else:
                report = reconcile(apply=options['apply'])
            if options['apply']:
                clear_stable_catalog_blobs()
                bump_public_cache()
        Path(options['report']).write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
        self.stdout.write(json.dumps(report['summary'], indent=2))
        if publication.get('publication_failed'):
            raise CommandError('Saved, but cache invalidation failed. Restore connectivity and rerun.')
        if report.get('conflicts'):
            raise CommandError('Ambiguous records were preserved; inspect the report before sandbox deployment.')
        if report.get('issues'):
            self.stdout.write(self.style.WARNING('Safe changes processed; unresolved records are listed in report.'))
