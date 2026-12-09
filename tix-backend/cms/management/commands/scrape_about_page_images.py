from __future__ import annotations

import mimetypes
from pathlib import Path

import requests
from django.core.management.base import BaseCommand

from cms.about_page_images import default_scrape_source_root, remote_sources_for_keys

_SESSION = requests.Session()
_SESSION.headers.update(
    {
        'User-Agent': '1boxoffice-cms/1.0 (+https://1boxoffice.vercel.app/)',
        'Accept': 'image/*,*/*;q=0.8',
    }
)


class Command(BaseCommand):
    help = 'Download curated About page section photos into tmp-about-scraped-images/.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dest',
            type=str,
            default='',
            help='Output folder (default: tmp-about-scraped-images beside the frontend).',
        )
        parser.add_argument('--force', action='store_true', help='Overwrite existing JPG files.')
        parser.add_argument(
            '--section',
            action='append',
            dest='sections',
            metavar='KEY',
            help='Only scrape this section (repeatable). Default: all about sections.',
        )

    def handle(self, *args, **options):
        dest = Path(options['dest'] or default_scrape_source_root()).resolve()
        dest.mkdir(parents=True, exist_ok=True)
        force = bool(options['force'])
        section_keys = options.get('sections') or None
        try:
            sources = remote_sources_for_keys(section_keys)
        except ValueError as exc:
            self.stderr.write(self.style.ERROR(str(exc)))
            return
        written = 0
        skipped = 0
        failed = 0

        for section_key, url in sources.items():
            outfile = dest / ('hero.jpg' if section_key == 'hero' else f'{section_key}.jpg')
            if outfile.is_file() and not force:
                self.stdout.write(f'  skip {outfile.name} (exists)')
                skipped += 1
                continue
            try:
                response = _SESSION.get(url, timeout=90, allow_redirects=True)
                response.raise_for_status()
            except requests.RequestException as exc:
                self.stdout.write(self.style.ERROR(f'  failed {section_key}: {exc}'))
                failed += 1
                continue
            content = response.content
            if len(content) < 1024:
                self.stdout.write(self.style.ERROR(f'  failed {section_key}: response too small'))
                failed += 1
                continue
            content_type = (response.headers.get('content-type') or '').split(';')[0].strip().lower()
            if not content_type.startswith('image/'):
                content_type = mimetypes.guess_type(url)[0] or 'image/jpeg'
            if content_type == 'image/png' and outfile.suffix == '.jpg':
                outfile = outfile.with_suffix('.png')
            outfile.write_bytes(content)
            written += 1
            self.stdout.write(self.style.SUCCESS(f'  {section_key} -> {outfile.name}'))

        self.stdout.write(
            self.style.SUCCESS(f'Done. written={written} skipped={skipped} failed={failed} dest={dest}')
        )
