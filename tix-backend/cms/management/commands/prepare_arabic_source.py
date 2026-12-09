"""Prepare reproducible source evidence without changing the database."""
import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from datetime import datetime, timezone
from pathlib import Path

import requests
from django.core.management.base import BaseCommand, CommandError
from cms.arabic_source import ORIGIN, extract_page, sitemap_entries, source_url
from cms.content.team_source_snapshot import write_json


class Command(BaseCommand):
    help = 'Crawl public Arabic pages into resumable source evidence. No database writes.'

    def add_arguments(self, parser):
        parser.add_argument('--output', type=Path, required=True)
        parser.add_argument('--url-file', type=Path, help='JSON list of additional public Arabic source URLs, such as known English counterparts.')
        parser.add_argument('--limit', type=int, default=0)
        parser.add_argument('--delay', type=float, default=0.3)
        parser.add_argument('--html-dir', type=Path, help='Keep reproducible raw HTML snapshots.')
        parser.add_argument('--with-english', action='store_true', help='Also snapshot each English counterpart for exact translation mapping.')
        parser.add_argument('--retry-transient', action='store_true', help='On resume, skip recorded 4xx responses and redirects; retry timeouts/5xx and missing snapshots.')
        parser.add_argument('--workers', type=int, default=1, help='Concurrent public source downloads, 1–16; default sequential.')

    def handle(self, *args, **options):
        output = options['output']
        if options['delay'] < 0 or options['limit'] < 0 or not 1 <= options['workers'] <= 16:
            raise CommandError('Delay/limit must be non-negative and workers between 1 and 16.')
        if options['with_english'] and not options['html_dir']:
            raise CommandError('--with-english requires --html-dir.')
        data = json.loads(output.read_text()) if output.exists() else {
            'version': 2, 'locale': 'ar', 'origin': ORIGIN, 'pages': {}, 'errors': {}, 'sitemaps': {},
        }
        if options['html_dir']:
            options['html_dir'].mkdir(parents=True, exist_ok=True)
        local = threading.local()

        def fetch(url):
            if not hasattr(local, 'session'):
                local.session = requests.Session()
                local.session.headers['User-Agent'] = '1BoxOffice-Arabic-Editorial-Audit/1.0'
            time.sleep(options['delay'])
            response = local.session.get(url, timeout=(10, 30), allow_redirects=False)
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError(f'Unexpected HTTP {response.status_code}; redirect requires review')
            return response

        def snapshot(url):
            filename = hashlib.sha256(url.encode()).hexdigest() + '.html'
            path = options['html_dir'] / filename if options['html_dir'] else None
            html = path.read_bytes().decode('utf-8') if path and path.exists() else fetch(url).content.decode('utf-8')
            if path and not path.exists():
                temporary = path.with_suffix('.tmp')
                temporary.write_text(html)
                temporary.replace(path)
            return html, filename

        def save():
            data['updated_at'] = datetime.now(timezone.utc).isoformat()
            write_json(output, data)

        queue, seen, urls = [ORIGIN + '/sitemap/ar.xml'], set(), {ORIGIN + '/ar'}
        if options['url_file']:
            try:
                supplied_urls = json.loads(options['url_file'].read_text())
            except (OSError, ValueError) as exc:
                raise CommandError(f'Cannot read additional source URLs: {exc}') from exc
            if not isinstance(supplied_urls, list) or any(not isinstance(url, str) or not source_url(url)
                    or not source_url(url).startswith(ORIGIN + '/ar') for url in supplied_urls):
                raise CommandError('Additional URLs must be public Arabic pages on www.1boxoffice.com without query parameters.')
            urls.update(source_url(url) for url in supplied_urls)
        while queue:
            url = queue.pop(0)
            if url in seen:
                continue
            seen.add(url)
            try:
                cached = data['sitemaps'].get(url, {})
                if 'entries' in cached:
                    kind, entries = cached['kind'], cached['entries']
                else:
                    kind, entries = sitemap_entries(fetch(url).content)
                data['sitemaps'][url] = {'kind': kind, 'count': len(entries), 'entries': entries}
                data['errors'].pop(url, None)
                queue.extend(entries) if kind == 'sitemapindex' else urls.update(entries)
            except (requests.RequestException, ValueError) as exc:
                data['errors'][url] = str(exc)
            save()
        urls.update(data.get('discovered_urls', []))
        for page in data['pages'].values():
            urls.update(page.get('links', []))

        def complete(url):
            page = data['pages'].get(url)
            return bool(page and (not options['html_dir'] or page.get('html_file')) and
                        (not options['with_english'] or page.get('english')))

        def download(url):
            try:
                html, filename = snapshot(url)
                page = extract_page(html, url)
                if options['html_dir']:
                    page.update(html_file=filename, sha256=hashlib.sha256(html.encode()).hexdigest())
                if options['with_english']:
                    en_url = url.replace(ORIGIN + '/ar', ORIGIN + '/en', 1)
                    try:
                        en_html, en_file = snapshot(en_url)
                        page['english'] = {**extract_page(en_html, en_url), 'html_file': en_file,
                                           'sha256': hashlib.sha256(en_html.encode()).hexdigest()}
                    except (requests.RequestException, ValueError) as exc:
                        page['english_error'] = str(exc)
                return url, page, None
            except (requests.RequestException, ValueError) as exc:
                return url, None, str(exc)

        def retryable(url):
            error = data['errors'].get(url) or data['pages'].get(url, {}).get('english_error', '')
            return not options['retry_transient'] or not (error.startswith('4') or 'redirect requires review' in error)

        queue = sorted(url for url in urls if source_url(url) and '/sitemap/' not in url and not complete(url) and retryable(url))
        attempted = 0
        with ThreadPoolExecutor(max_workers=options['workers']) as pool:
            pending = set()
            submitted = 0
            while queue or pending:
                while queue and len(pending) < options['workers'] and (not options['limit'] or submitted < options['limit']):
                    pending.add(pool.submit(download, queue.pop(0)))
                    submitted += 1
                if not pending:
                    break
                done, pending = wait(pending, return_when=FIRST_COMPLETED)
                for future in done:
                    url, page, error = future.result()
                    attempted += 1
                    if error:
                        data['errors'][url] = error
                    else:
                        data['pages'][url] = page
                        data['errors'].pop(url, None)
                        for link in page['links']:
                            if link not in urls:
                                urls.add(link)
                                queue.append(link)
                    if attempted % max(25, options['workers']) == 0:
                        data['discovered_urls'] = sorted(urls)
                        save()
                        self.stdout.write(f"{attempted}: {len(data['pages'])} saved; {len(urls)} discovered; {len(data['errors'])} errors")
                        self.stdout.flush()
        data['discovered_urls'] = sorted(urls)
        data['pending_urls'] = sorted(urls - data['pages'].keys() - data['errors'].keys())
        data['unpaired_urls'] = sorted(url for url, page in data['pages'].items() if options['with_english'] and not page.get('english'))
        save()
        self.stdout.write(f"Source saved to {output}; {len(data['pending_urls'])} pages still need fetching/review.")
