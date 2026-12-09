"""Capture all current production match articles from a freshly fetched sitemap."""
import gzip
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

from django.core.management.base import BaseCommand, CommandError
from cms.management.commands.export_blog_launch_source import read_source, ORIGIN
from cms.content.tournament_storefront_import import extract_storefront_pack


class Command(BaseCommand):
    help = 'Capture live match editorial content without database writes; fail if any source cannot be read.'

    def add_arguments(self, parser):
        parser.add_argument('--output', type=Path, default=Path('/tmp/live-match-content.json.gz'))
        parser.add_argument('--report', type=Path, default=Path('/tmp/live-match-export.json'))
        parser.add_argument('--workers', type=int, default=3)
        parser.add_argument('--snapshot-dir', type=Path)
        parser.add_argument('--exclude-url', action='append', default=[], help='Explicitly exclude an unavailable production URL; recorded in report.')

    def handle(self, *args, **options):
        sitemap = read_source(ORIGIN + '/sitemap/en/matches.xml')
        urls = sorted({node.text.strip() for node in ElementTree.fromstring(sitemap.content).iter()
            if node.tag.rsplit('}', 1)[-1] == 'loc' and node.text
            and urlsplit(node.text.strip()).netloc == 'www.1boxoffice.com'
            and urlsplit(node.text.strip()).path.startswith('/en/')})
        if not urls:
            raise CommandError('The live match sitemap is empty.')
        excluded = sorted(set(options['exclude_url']))
        if set(excluded) - set(urls):
            raise CommandError('Excluded URL is not in the current live sitemap.')
        discovered = len(urls)
        urls = [url for url in urls if url not in excluded]
        directory = options['snapshot_dir']
        if directory:
            directory.mkdir(parents=True, exist_ok=True)
        def capture(url):
            path = urlsplit(url).path.removeprefix('/en')
            cached = directory / (path.strip('/').replace('/', '--') + '.json') if directory else None
            if cached and cached.exists():
                return json.loads(cached.read_text())
            response = read_source(url)
            pack = extract_storefront_pack(response.text, path.strip('/'), url)
            row = {'url': url, 'path': path, 'kind': 'event', 'pack': pack}
            if cached:
                cached.write_text(json.dumps(row, ensure_ascii=False))
            return row
        rows, errors = [], []
        with ThreadPoolExecutor(max_workers=max(1, min(4, options['workers']))) as pool:
            futures = {pool.submit(capture, url): url for url in urls}
            for index, future in enumerate(as_completed(futures), 1):
                try:
                    rows.append(future.result())
                except Exception as exc:
                    errors.append({'url': futures[future], 'error': str(exc)})
                if index % 20 == 0 or index == len(urls):
                    self.stdout.write(f'Captured {index}/{len(urls)}; errors={len(errors)}')
                    self.stdout.flush()
        options['report'].write_text(json.dumps({'discovered': discovered, 'excluded': excluded, 'captured': len(rows),
            'errors': errors}, ensure_ascii=False, indent=2))
        if errors:
            raise CommandError('Incomplete source capture; output unchanged. See report.')
        # Do not replace a rich CMS article with a live page containing only a
        # hero and the shared reviews widget. Such routes have no article to sync.
        without_articles = [row['path'] for row in rows if not any(
            section.get('key') not in {'hero', 'reviews', 'source-reviews', 'source-related-competitions'}
            and not section.get('key', '').startswith('source-other-')
            for section in row['pack']['source_sections'])]
        rows = [row for row in rows if row['path'] not in without_articles]
        options['report'].write_text(json.dumps({'discovered': discovered, 'excluded': excluded,
            'captured': discovered - len(excluded), 'articles': len(rows),
            'without_articles': without_articles, 'errors': []}, ensure_ascii=False, indent=2))
        if not rows:
            raise CommandError('No editorial articles found; output unchanged. See report.')
        output = options['output']
        temporary = output.with_suffix(output.suffix + '.tmp')
        temporary.write_bytes(gzip.compress(json.dumps({'version': 1,
            'pages': sorted(rows, key=lambda row: row['path'])}, ensure_ascii=False).encode(), mtime=0))
        temporary.replace(output)
        self.stdout.write(f'Prepared {len(rows)} match pages: {output}')
