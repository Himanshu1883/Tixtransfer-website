"""Warm the storefront's page caches by requesting public pages the way a visitor does.

Crawlers (and the first visitor after a cache expires) otherwise pay for a full page build: a
storefront render plus several CMS API calls that assemble the page from scratch, ~1 CPU-second.
This walks the storefront's own sitemap and requests each page through the storefront, so exactly
the cache entries real requests use get filled (the Next.js data cache and the API's page,
SEO, media and route caches), most important pages first.

It is deliberately gentle: one request at a time by default, a rest after each request as long
as the request took (so it uses at most about half of one CPU, and pages that are already cached
go by quickly), a longer pause whenever pages get slow (the server is busy with real traffic), a
time budget, and a lock so runs never overlap. Each run starts again from the most important
pages, so with a time budget it keeps the most visited pages warm rather than the whole site.
Only GET requests to public pages: no checkout, no forms, no emails.

    python manage.py warm_storefront_pages                        # CACHE_WARM_BASE_URL or FRONTEND_URL
    python manage.py warm_storefront_pages --base http://127.0.0.1:3000 --host uat.1boxoffice.com
    python manage.py warm_storefront_pages --limit 200 --max-minutes 10
"""
from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError

LOCK_KEY = 'cms:warm-storefront:lock'
USER_AGENT = '1box-cache-warmer'
# Sub-sitemaps by importance (name without locale and .xml). Unknown ones go last but one;
# blogs last: they are many and rarely the first page anyone lands on.
PRIORITY = ('main', 'tournaments', 'teams', 'matches', 'other_events', 'group_events', 'artists',
            'stadiums', 'stadium_seatingplans', 'country', 'city')
LAST = ('blogs',)


def _rank(sitemap_path: str) -> int:
    name = sitemap_path.rstrip('/').rsplit('/', 1)[-1].removesuffix('.xml')
    if name in PRIORITY:
        return PRIORITY.index(name)
    return len(PRIORITY) + (1 if name in LAST else 0)


def _locale_rank(path: str) -> int:
    return 1 if path.startswith('/ar') else 0


def _path(url: str) -> str:
    parts = urlsplit(url.strip())
    path = parts.path or '/'
    return path + (f'?{parts.query}' if parts.query else '')


class Command(BaseCommand):
    help = 'Request public storefront pages from the sitemap to fill page caches (gently).'

    def add_arguments(self, parser):
        parser.add_argument('--base', default='', help='Storefront origin (default CACHE_WARM_BASE_URL or FRONTEND_URL).')
        parser.add_argument('--host', default='', help='Host header to send, when --base is an internal address.')
        parser.add_argument('--sitemap', default='/sitemap.xml', help='Sitemap index path on the storefront.')
        parser.add_argument('--concurrency', type=int, default=1, help='Parallel requests (1-4, default 1).')
        parser.add_argument('--limit', type=int, default=0, help='Warm at most this many pages (0 = all).')
        parser.add_argument('--max-minutes', type=float, default=25.0, help='Stop after this long.')
        parser.add_argument('--slow-seconds', type=float, default=8.0,
                            help='A response slower than this means the server is busy: pause before going on.')
        parser.add_argument('--pause-seconds', type=float, default=15.0, help='How long to pause when busy.')
        parser.add_argument('--rest-ratio', type=float, default=1.0,
                            help='After each request, rest this many times as long as it took (0 = no rest).')
        parser.add_argument('--timeout', type=float, default=60.0, help='Per-request timeout in seconds.')

    def handle(self, *args, **options):
        base = (options['base'] or getattr(settings, 'CACHE_WARM_BASE_URL', '') or settings.FRONTEND_URL).rstrip('/')
        if not base.startswith(('http://', 'https://')):
            raise CommandError(f'Invalid storefront origin: {base!r}')
        host = options['host'] or getattr(settings, 'CACHE_WARM_HOST', '')
        concurrency = min(4, max(1, options['concurrency']))
        budget = max(1.0, options['max_minutes']) * 60
        if not cache.add(LOCK_KEY, time.time(), int(budget) + 120):
            self.stdout.write('Another warm-up is still running; skipped.')
            return
        try:
            self._run(base, host, options, concurrency, budget)
        finally:
            cache.delete(LOCK_KEY)

    # --- sitemap ---------------------------------------------------------------------------------

    def _session(self, host):
        session = requests.Session()
        session.headers.update({'User-Agent': USER_AGENT, 'X-Cache-Warm': '1', 'Accept': 'text/html,*/*',
                                'Accept-Encoding': 'gzip, deflate'})
        if host:
            session.headers['Host'] = host
        return session

    def _fetch_xml(self, session, base, path, timeout):
        response = session.get(base + path, timeout=timeout, allow_redirects=False)
        if response.status_code != 200:
            raise CommandError(f'Sitemap {path}: HTTP {response.status_code}')
        return ET.fromstring(response.content)

    def page_paths(self, session, base, sitemap, timeout):
        """All page paths from the sitemap index, most important sub-sitemaps first."""
        from cms.seo_routes import is_private_path
        found = []  # (rank, locale rank, order, path)
        seen_maps, seen_pages = set(), set()

        def walk(path, rank):
            if path in seen_maps or 'image' in path.rsplit('/', 1)[-1]:
                return
            seen_maps.add(path)
            root = self._fetch_xml(session, base, path, timeout)
            locs = [node.text or '' for node in root.iter() if node.tag.endswith('loc')]
            if root.tag.endswith('sitemapindex'):
                for loc in locs:
                    child = _path(loc)
                    walk(child, _rank(child))
                return
            for loc in locs:
                page = _path(loc)
                if page in seen_pages or is_private_path(page):
                    continue
                seen_pages.add(page)
                found.append((rank, _locale_rank(page), len(found), page))

        walk(sitemap, 0)
        return [page for *_, page in sorted(found)]

    # --- warming ---------------------------------------------------------------------------------

    def _run(self, base, host, options, concurrency, budget):
        session = self._session(host)
        timeout = options['timeout']
        pages = self.page_paths(session, base, options['sitemap'], timeout)
        if options['limit'] > 0:
            pages = pages[:options['limit']]
        self.stdout.write(f'Warming {len(pages)} page(s) from {base} (concurrency {concurrency}).')
        started = time.monotonic()
        done = ok = failed = paused = 0
        consecutive_errors = 0
        slowest = 0.0

        def fetch(path):
            began = time.monotonic()
            try:
                response = session.get(base + path, timeout=timeout, allow_redirects=False)
                # Read the body: the storefront streams pages, and the API calls behind it finish
                # with the stream.
                _ = response.content
                return path, response.status_code, time.monotonic() - began
            except requests.RequestException as exc:
                return path, f'error: {type(exc).__name__}', time.monotonic() - began

        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            for index in range(0, len(pages), concurrency):
                if time.monotonic() - started > budget:
                    self.stdout.write('Time budget reached; stopping.')
                    break
                longest = 0.0
                busy = False
                for path, status, seconds in pool.map(fetch, pages[index:index + concurrency]):
                    done += 1
                    longest = max(longest, seconds)
                    slowest = max(slowest, seconds)
                    if isinstance(status, int) and status < 400:
                        ok += 1
                        consecutive_errors = 0
                    else:
                        failed += 1
                        consecutive_errors += 1
                        self.stdout.write(f'  {status} {path} ({seconds:.1f}s)')
                    busy = busy or seconds > options['slow_seconds']
                if busy:
                    paused += 1
                    time.sleep(options['pause_seconds'])
                elif options['rest_ratio'] > 0 and longest > 0:
                    time.sleep(longest * options['rest_ratio'])
                if consecutive_errors >= 20:
                    raise CommandError(f'Stopped after {consecutive_errors} failures in a row ({done} requested).')
        minutes = (time.monotonic() - started) / 60
        self.stdout.write(self.style.SUCCESS(
            f'Warmed {ok}/{done} page(s) in {minutes:.1f} min; {failed} failed; '
            f'paused {paused} time(s) for a busy server; slowest {slowest:.1f}s.'))
