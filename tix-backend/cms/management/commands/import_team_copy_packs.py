from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

from django.core.management.base import BaseCommand, CommandError
from django.utils.text import slugify

from cms.content.team_pack_registry import PACKS_DIR, _load
from cms.content.team_storefront_import import extract_team_storefront_pack


class Command(BaseCommand):
    help = 'Create team CMS copy packs from downloaded 1BoxOffice team storefront HTML.'

    def add_arguments(self, parser):
        parser.add_argument('--source-dir', default='', help='Directory of <team-slug>.html source pages.')
        parser.add_argument('--html', default='', help='One downloaded HTML source page.')
        parser.add_argument('--slug', default='', help='Catalog team slug, e.g. arsenal.')
        parser.add_argument('--source-url', default='', help='Canonical 1BoxOffice source URL.')
        parser.add_argument('--refresh', action='store_true', help='Download every English team sitemap URL sequentially and rebuild bundled packs; no database writes.')
        parser.add_argument('--snapshot-dir', default='', help='Directory for resumable downloaded HTML and coverage report (required with --refresh).')
        parser.add_argument('--catalog-json', default='', help='Optional exported team catalogue rows (slug/title) to check URLs absent from the source sitemap.')

    def handle(self, *args, **options):
        if options['refresh']:
            if not options['snapshot_dir'] or options['source_dir'] or options['html']:
                raise CommandError('--refresh requires --snapshot-dir and cannot be combined with HTML inputs.')
            from cms.content.team_source_snapshot import refresh_team_packs
            failures = refresh_team_packs(Path(options['snapshot_dir']), self.stdout,
                catalog_json=Path(options['catalog_json']) if options['catalog_json'] else None)
            _load.cache_clear()
            if failures:
                raise CommandError(f'{failures} source URLs failed; see coverage.json. Re-run to retry failures.')
            return
        jobs: list[tuple[str, Path, str]] = []
        source_dir = (options.get('source_dir') or '').strip()
        if source_dir:
            for path in sorted(Path(source_dir).glob('*.html')):
                slug = path.stem
                jobs.append((slug, path, f'https://www.1boxoffice.com/en/{slug}-tickets'))
        elif options.get('html'):
            slug = (options.get('slug') or '').strip()
            source_url = (options.get('source_url') or '').strip()
            parts = urlsplit(source_url)
            if not slug or slugify(slug) != slug or parts.scheme != 'https' or parts.hostname not in {'www.1boxoffice.com', '1boxoffice.com'}:
                raise CommandError('--html requires --slug and an HTTPS 1boxoffice.com --source-url.')
            jobs.append((slug, Path(options['html']), source_url))
        else:
            raise CommandError('Provide --source-dir or --html.')

        PACKS_DIR.mkdir(parents=True, exist_ok=True)
        written = 0
        for slug, path, source_url in jobs:
            try:
                pack = extract_team_storefront_pack(path.read_text(encoding='utf-8'), slug, source_url)
            except (OSError, ValueError) as exc:
                self.stderr.write(f'Skipped {slug}: {exc}')
                continue
            if pack['source'].get('editorial_status') != 'available':
                self.stderr.write(f'Skipped {slug}: page has no team-specific editorial sections.')
                continue
            target = PACKS_DIR / f'{slug}.json'
            target.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            written += 1
            self.stdout.write(f'{slug}: {len(pack["source_sections"])} sections → {target}')
        _load.cache_clear()
        self.stdout.write(self.style.SUCCESS(f'Imported {written} team storefront pack(s).'))
