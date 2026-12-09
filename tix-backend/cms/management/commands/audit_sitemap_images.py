"""Check actual image files referenced by the current database sitemap."""
import gzip
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic
from django.core.management.base import BaseCommand, CommandError
from django.test import RequestFactory
from rest_framework.request import Request
from cms.api.seo_views import CmsSeoSiteView
from cms.image_health import check_image


class Command(BaseCommand):
    help = 'Download and verify sitemap images; never replaces media or changes content.'

    def add_arguments(self, parser):
        parser.add_argument('--report', required=True)
        parser.add_argument('--include-source', action='store_true')
        parser.add_argument('--workers', type=int, default=4)

    def handle(self, *args, **options):
        if not 1 <= options['workers'] <= 8:
            raise CommandError('--workers must be between 1 and 8.')
        data = CmsSeoSiteView().get(Request(RequestFactory().get('/api/cms/seo/site/'))).data['data']
        urls = {image for row in data['pages'] for image in row.get('images', [])}
        if options['include_source']:
            path = Path(__file__).resolve().parents[2] / 'content/source_sitemap_inventory.json.gz'
            with gzip.open(path, 'rt', encoding='utf-8') as source:
                manifest = json.load(source)
            urls.update(image for sitemap in manifest['maps'] for row in sitemap['entries'] for image in row['images'])
        started, rows = monotonic(), []
        self.stdout.write(f'Checking {len(urls)} unique image files...')
        self.stdout.flush()
        def report():
            summary = {'checked': len(rows), 'passed': sum(row['ok'] for row in rows),
                'failed': sum(not row['ok'] for row in rows), 'seconds': round(monotonic() - started, 1)}
            Path(options['report']).write_text(json.dumps({'summary': summary, 'images': rows}, indent=2), encoding='utf-8')
            return summary
        with ThreadPoolExecutor(max_workers=options['workers']) as pool:
            for row in pool.map(check_image, sorted(urls)):
                rows.append(row)
                if len(rows) % 50 == 0:
                    self.stdout.write(json.dumps(report()))
                    self.stdout.flush()
        summary = report()
        self.stdout.write(json.dumps(summary))
        if summary['failed']:
            raise CommandError(f"{summary['failed']} image checks failed. Details: {options['report']}")
