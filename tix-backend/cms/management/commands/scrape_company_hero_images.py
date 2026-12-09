from __future__ import annotations

import mimetypes
from pathlib import Path

import requests
from django.core.management.base import BaseCommand

from cms.company_hero_images import (
    PAGE_REMOTE_SOURCES,
    PAGE_SLUGS,
    default_scrape_source_root,
)


_SESSION = requests.Session()
_SESSION.headers.update(
    {
        'User-Agent': '1boxoffice-cms/1.0 (+https://1boxoffice.vercel.app/)',
        'Accept': 'image/*,*/*;q=0.8',
    }
)


class Command(BaseCommand):
    help = 'Download curated company-page hero photos into tmp-company-hero-scraped-images/.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dest',
            type=str,
            default='',
            help='Output folder (default: tmp-company-hero-scraped-images beside the frontend).',
        )
        parser.add_argument(
            '--pages',
            nargs='+',
            default=[],
            help=f'Page slugs to scrape (default: all). Choices: {", ".join(PAGE_SLUGS)}',
        )
        parser.add_argument('--force', action='store_true', help='Overwrite existing JPG files.')

    def handle(self, *args, **options):
        dest = Path(options['dest'] or default_scrape_source_root()).resolve()
        dest.mkdir(parents=True, exist_ok=True)
        force = bool(options['force'])
        page_filter = set(options['pages'] or PAGE_SLUGS)
        written = 0
        skipped = 0
        failed = 0

        for slug, url in PAGE_REMOTE_SOURCES.items():
            if slug not in page_filter:
                continue
            outfile = dest / f'{slug}.jpg'
            if outfile.is_file() and not force:
                self.stdout.write(f'  skip {outfile.name} (exists)')
                skipped += 1
                continue
            try:
                response = _SESSION.get(url, timeout=90, allow_redirects=True)
                response.raise_for_status()
            except requests.RequestException as exc:
                self.stdout.write(self.style.ERROR(f'  failed {slug}: {exc}'))
                failed += 1
                continue
            content = response.content
            if len(content) < 1024:
                self.stdout.write(self.style.ERROR(f'  failed {slug}: response too small'))
                failed += 1
                continue
            content_type = (response.headers.get('content-type') or '').split(';')[0].strip().lower()
            if not content_type.startswith('image/'):
                content_type = mimetypes.guess_type(url)[0] or 'image/jpeg'
            if content_type == 'image/png' and outfile.suffix == '.jpg':
                outfile = outfile.with_suffix('.png')
            outfile.write_bytes(content)
            written += 1
            self.stdout.write(self.style.SUCCESS(f'  {slug} -> {outfile.name}'))

        self.stdout.write(
            self.style.SUCCESS(f'Done. written={written} skipped={skipped} failed={failed} dest={dest}')
        )
