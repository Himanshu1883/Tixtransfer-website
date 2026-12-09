"""Warm exact CMS URLs, then require measured cache hits on a second pass."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import re
from urllib.parse import urlsplit, parse_qsl, urlencode, urlunsplit
from django.conf import settings
from django.core.cache import caches
from django.core.cache.backends.redis import RedisCache
from django.core.management.base import BaseCommand, CommandError
import requests

# Only public read endpoints. Never warm account, payment or inventory mutation paths.
PUBLIC = re.compile(r'^/api/cms/(homepage|events|teams|football-teams|tournaments|football-tournaments|sports-categories|pages|venues|artists|performers|cities|countries)(/|$)')
LOG_REQUEST = re.compile(r'"GET ([^ ]+) HTTP/[^"]+"\s+(\d{3})')


def access_paths(filename, limit=500):
    counts = Counter()
    with open(filename, encoding='utf-8', errors='replace') as source:
        for line in source:
            match = LOG_REQUEST.search(line)
            if match and match[2] == '200' and PUBLIC.match(match[1]):
                counts[match[1]] += 1
    return [path for path, _ in counts.most_common(limit)]


def localized(path, locale):
    parts = urlsplit(path)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k not in ('lang', 'locale')]
    return urlunsplit(('', '', parts.path, urlencode(query + [('lang', locale)]), ''))


class Command(BaseCommand):
    help = 'Warm CMS home/entity/category reads in active locales; verify >=90% second-pass hits.'

    def add_arguments(self, parser):
        parser.add_argument('--path', action='append', default=[])
        parser.add_argument('--from-access-log')
        parser.add_argument('--concurrency', type=int, choices=(2, 3, 4), default=2)
        parser.add_argument('--limit', type=int, default=500)

    def handle(self, *args, **options):
        from cms.models import SitePage
        from cms.locale import active_locale_codes
        origin = settings.PUBLIC_API_BASE_URL.rstrip('/')
        parsed = urlsplit(origin)
        if parsed.scheme not in ('https', 'http') or not parsed.netloc:
            raise CommandError('Configure PUBLIC_API_BASE_URL.')
        if not isinstance(caches['default'], RedisCache):
            raise CommandError('Shared Redis is required.')
        limit = min(500, max(1, options['limit']))
        paths = options['path'][:]
        if options['from_access_log']:
            logged = access_paths(options['from_access_log'], limit)
            if not logged:
                raise CommandError('No public CMS API GETs found. Supply the API Apache log, not frontend-only paths.')
            paths.extend(logged)
        if not paths:
            # Without traffic evidence these are curated candidates, not claimed popular URLs.
            paths = ['/api/cms/homepage/']
            routes = {'event': 'events', 'team': 'teams', 'tournament': 'tournaments',
                      'venue': 'venues', 'artist': 'artists', 'performer': 'performers',
                      'category': 'sports-categories'}
            for page in SitePage.objects.filter(is_published=True,
                    page_type__in=['entity_detail', 'category_hub']).only('slug', 'extra').order_by('pk')[:limit]:
                route = routes.get((page.extra or {}).get('entity_kind') or (page.extra or {}).get('entity_type'), 'pages')
                paths.append(f'/api/cms/{route}/{page.slug}/')
        for path in paths:
            if not PUBLIC.match(path) or urlsplit(path).netloc or urlsplit(path).fragment:
                raise CommandError('Only public CMS read paths are allowed.')
        paths = list(dict.fromkeys(localized(path, locale) for path in paths[:limit]
                                  for locale in active_locale_codes()))
        if not paths:
            raise CommandError('No active locales / URLs to warm.')
        def fetch(path):
            try:
                response = requests.get(origin + path, headers={'x-api-key': settings.API_KEY},
                                        timeout=(5, 60), allow_redirects=False)
                return path, response.status_code, response.headers.get('X-CMS-Cache', '').upper()
            except requests.RequestException as exc:
                return path, type(exc).__name__, 'ERROR'
        for number in (1, 2):
            hits = failures = 0
            with ThreadPoolExecutor(options['concurrency']) as pool:
                for done, (path, status, state) in enumerate(pool.map(fetch, paths), 1):
                    hits += status == 200 and state == 'HIT'
                    failures += status != 200
                    self.stdout.write(f'pass={number} progress={done}/{len(paths)} status={status} cache={state} path={path}')
            rate = hits / len(paths)
            self.stdout.write(f'pass={number} hit_rate={rate:.3f} failures={failures}')
            if number == 2 and (failures or rate < .90):
                raise CommandError('Warm verification failed: require >=90% HIT and zero failed URLs.')
