"""Measure real CMS responses without flushing the application's shared cache."""
import json
from time import perf_counter, sleep
from uuid import uuid4

from django.core.management.base import BaseCommand, CommandError
from django.test import Client, override_settings
from django.urls import resolve

from cms.api_key import get_effective_api_key


class Command(BaseCommand):
    help = 'Check public CMS response latency. --cold isolates each endpoint from live caches.'

    def add_arguments(self, parser):
        parser.add_argument('--path', action='append', required=True,
                            help='Full /api/cms/ GET path including filters; repeat for more endpoints.')
        parser.add_argument('--cold', action='store_true')
        parser.add_argument('--host', default='127.0.0.1:8000', help='Host used by storefront CMS requests.')
        parser.add_argument('--repeat', type=int, default=3)
        parser.add_argument('--budget-ms', type=float, default=500)
        parser.add_argument('--interval', type=float, default=1,
                            help='Seconds between samples, outside the measured time (default: 1).')

    def handle(self, *args, **options):
        if options['repeat'] < 1 or options['budget_ms'] <= 0 or options['interval'] < 0:
            raise CommandError('Repeat and budget must be positive; interval cannot be negative.')
        paths = options['path']
        for path in paths:
            if not path.startswith('/api/cms/'):
                raise CommandError('Only /api/cms/ paths are supported.')
            resolve(path.split('?', 1)[0])  # Exclude Python URL-module startup from API timing.
        host = options['host']
        client = Client(HTTP_HOST=host, HTTP_X_API_KEY=get_effective_api_key())
        failures = []
        for path in paths:
            overrides = {'ALLOWED_HOSTS': [host.split(':')[0]]}
            if options['cold']:
                overrides['CACHES'] = {'default': {
                    'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                    'LOCATION': f'cms-benchmark-{uuid4()}',
                }}
            with override_settings(**overrides):
                for index in range(options['repeat']):
                    start = perf_counter()
                    response = client.get(path)
                    elapsed = (perf_counter() - start) * 1000
                    row = {'path': path, 'sample': index + 1,
                           'state': ('cold' if options['cold'] else 'first') if index == 0 else 'repeat',
                           'status': response.status_code, 'ms': round(elapsed, 2),
                           'bytes': len(response.content), 'cache': response.get('X-CMS-Cache', '')}
                    self.stdout.write(json.dumps(row))
                    if response.status_code != 200 or elapsed >= options['budget_ms']:
                        failures.append(row)
                    sleep(options['interval'])
        if failures:
            raise CommandError(f'{len(failures)} response(s) failed the HTTP 200 / <{options["budget_ms"]:g} ms budget.')
        self.stdout.write(self.style.SUCCESS('All measured responses passed.'))
