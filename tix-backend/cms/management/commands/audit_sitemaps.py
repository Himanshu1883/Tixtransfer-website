"""Explain missing public sitemap entries without publishing or inventing content."""
import json
from collections import Counter
from pathlib import Path
from django.core.management.base import BaseCommand
from rest_framework.test import APIRequestFactory
from rest_framework.request import Request
from cms.api.seo_views import CmsSeoSiteView
from cms.models import SitePage, PageLocaleRelease, SEORouteRule
from cms.seo import page_config
from cms.seo_routes import PUBLIC_TYPES, all_page_paths, normalize_path
from cms.sitemap_eligibility import sitemap_eligibility
from cms.public_cache import batch_public_cache_invalidation, bump_public_cache


class Command(BaseCommand):
    help = 'Report sitemap counts and exclusions; --refresh invalidates cached public output.'

    def add_arguments(self, parser):
        parser.add_argument('--report', required=True)
        parser.add_argument('--refresh', action='store_true')
        parser.add_argument('--compare-source', action='store_true', help='Compare with the bundled production sitemap inventory.')

    def handle(self, *args, **options):
        if options['refresh']:
            with batch_public_cache_invalidation():
                bump_public_cache()
        pages = list(SitePage.objects.filter(page_type__in=PUBLIC_TYPES))
        paths = all_page_paths(pages)
        redirects = {normalize_path(p) for p in SEORouteRule.objects.filter(enabled=True).values_list('source_path', flat=True)}
        approved = set(PageLocaleRelease.objects.filter(locale='ar', status__in=('published', 'stale')).values_list('page_id', flat=True))
        data = CmsSeoSiteView().get(Request(APIRequestFactory().get('/api/cms/seo/site/'))).data['data']
        by_url = {row['url']: row for row in data['pages']}
        rows = []
        for page in pages:
            reason, canonical = sitemap_eligibility(page, page_config(page), paths.get(page.pk, ''), redirects)
            entry = by_url.get(canonical)
            rows.append({'slug': page.slug, 'path': paths.get(page.pk, ''), 'status': reason,
                'english_listed': bool(entry), 'image_count': len(entry.get('images', [])) if entry else 0,
                'arabic_release': page.pk in approved,
                'arabic_listed': bool(entry and any(a['language'] == 'ar' for a in entry.get('alternates', [])))})
        counts = Counter()
        for entry in data['pages']:
            from urllib.parse import urlsplit
            locale = urlsplit(entry['url']).path.strip('/').split('/')[0]
            group = entry.get('sitemap_group', 'main')
            counts[f'{locale}/{group}'] += 1
            if entry.get('images'):
                counts[f'{locale}/{group}_images'] += 1
        report = {'counts': dict(sorted(counts.items())), 'pages': rows}
        if options['compare_source']:
            import gzip
            from urllib.parse import urlsplit
            source_path = Path(__file__).resolve().parents[2] / 'content/source_sitemap_inventory.json.gz'
            with gzip.open(source_path, 'rt', encoding='utf-8') as source_file:
                source = json.load(source_file)
            actual = {urlsplit(row['url']).path.rstrip('/'): row for row in data['pages']}
            source_urls = {}
            for sitemap in source['maps']:
                for entry in sitemap.get('entries', []):
                    path = urlsplit(entry['url']).path.rstrip('/')
                    source_urls.setdefault(path, set()).update(entry.get('images', []))
            missing = []
            image_gaps = []
            for path, images in sorted(source_urls.items()):
                if path not in actual:
                    missing.append(path)
                elif images and not actual[path].get('images'):
                    image_gaps.append(path)
            report['source_comparison'] = {'source': source['source'], 'captured_on': source['captured_on'],
                'source_urls': len(source_urls), 'matched_urls': len(source_urls) - len(missing),
                'missing_urls': missing, 'missing_image_pages': image_gaps}
            self.stdout.write(f"Source comparison: {len(source_urls) - len(missing)}/{len(source_urls)} URL paths matched; {len(missing)} missing; {len(image_gaps)} missing image pages.")
        Path(options['report']).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        self.stdout.write(json.dumps(report['counts'], ensure_ascii=False))
        self.stdout.write(f"Report: {options['report']}")
