from urllib.parse import urlsplit

from django.core.management.base import BaseCommand, CommandError
from django.conf import settings
from django.test import RequestFactory

from cms.locale import DEFAULT_LOCALE, SUPPORTED_LOCALES
from cms.models import SitePage
from cms.api.views import CmsLayoutView, CmsNavigationView, CmsPageDetailView

class Command(BaseCommand):
    help = 'Warm homepage, navigation and footer by default; use --all for every published page.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--locale',
            default=DEFAULT_LOCALE,
            help='Locale code to warm (default: en).',
        )
        selection = parser.add_mutually_exclusive_group()
        selection.add_argument('--layout-on-startup', action='store_true',
                               help='Prime the shared layout for all storefront locales at PUBLIC_API_BASE_URL.')
        selection.add_argument('--all', action='store_true', dest='all_pages',
                               help='Explicitly warm every published CMS page (can be slow).')
        selection.add_argument(
            '--slug',
            action='append',
            dest='slugs',
            help='Warm only this CMS page slug; repeat the option for more pages. Use "navigation" for the topbar.',
        )

    def handle(self, *args, **options):
        if options.get('layout_on_startup'):
            origin = urlsplit(settings.PUBLIC_API_BASE_URL)
            if not origin.hostname or settings.CACHES['default']['BACKEND'] != 'django.core.cache.backends.redis.RedisCache':
                self.stdout.write('Skipped shared layout warmup: configure Redis and PUBLIC_API_BASE_URL.')
                return
            for locale in sorted(SUPPORTED_LOCALES):
                request = RequestFactory().get('/api/cms/layout/', {'lang': locale},
                                               secure=origin.scheme == 'https', HTTP_HOST=origin.netloc,
                                               HTTP_ACCEPT='application/json')
                request.locale = locale
                response = CmsLayoutView.as_view()(request)
                if response.status_code != 200:
                    raise CommandError(f'Layout warmup failed for {locale}: HTTP {response.status_code}.')
                self.stdout.write(f'Warmed layout for {locale}.')
            return
        if settings.CACHES['default']['BACKEND'] == 'django.core.cache.backends.locmem.LocMemCache':
            raise CommandError('Configure REDIS_URL first: process-local cache cannot warm API workers.')
        locale = (options.get('locale') or DEFAULT_LOCALE).strip()
        selected = options.get('slugs')
        if selected:
            slugs = []
            for slug in selected:
                slug = slug.strip().strip('/')
                if slug in {'navigation', 'topbar'}:
                    slugs.append(('navigation', 'navigation'))
                    continue
                if not SitePage.objects.filter(slug=slug, is_published=True).exists():
                    raise CommandError(f'No published CMS page exists with slug "{slug}".')
                slugs.append((slug, slug))
        else:
            pages = SitePage.objects.filter(is_published=True).exclude(page_type=SitePage.TYPE_AUTH)
            if not options.get('all_pages'):
                pages = pages.filter(page_type__in=[
                    SitePage.TYPE_HOMEPAGE, SitePage.TYPE_TOPBAR, SitePage.TYPE_FOOTER,
                ])
            slugs = list(
                pages
                .order_by('slug')
                .values_list('slug', 'slug')
            )
        # Call the DRF views directly so the warm command works even when
        # localhost is intentionally absent from production ALLOWED_HOSTS.
        allowed_hosts = getattr(settings, 'ALLOWED_HOSTS', [])
        host = next((value for value in allowed_hosts if value != '*' and not value.startswith('.')), None)
        if host is None:
            host = next((value.lstrip('.') for value in allowed_hosts if value.startswith('.')), 'localhost')
        factory = RequestFactory()
        warmed = 0
        for slug, endpoint_slug in slugs:
            if endpoint_slug == 'navigation':
                path = '/api/cms/navigation/'
                request = factory.get(path, {'lang': locale}, HTTP_HOST=host)
                request.locale = locale
                response = CmsNavigationView.as_view()(request)
            else:
                path = f'/api/cms/pages/{endpoint_slug}/'
                request = factory.get(path, {'lang': locale}, HTTP_HOST=host)
                request.locale = locale
                response = CmsPageDetailView.as_view()(request, slug=endpoint_slug)
            if response.status_code != 200:
                raise CommandError(f'Could not warm {path}: HTTP {response.status_code}.')
            warmed += 1
            self.stdout.write(f'  warmed {slug}')
        self.stdout.write(self.style.SUCCESS(f'Warmed {warmed} published CMS page(s) for locale={locale}.'))
