from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from cms.content.tournament_markdown_import import generate_all_packs, import_markdown_file


class Command(BaseCommand):
    help = 'Import tournament CMS copy packs from downloaded HTML or markdown exports (writes cms/content/tournament_packs/*.json).'

    def add_arguments(self, parser):
        parser.add_argument('--html', help='Downloaded tournament HTML to import.')
        parser.add_argument('--source-url', help='Original 1BoxOffice source URL for the HTML.')
        parser.add_argument('--apply', action='store_true', help='Apply the imported HTML pack to its existing CMS page.')
        parser.add_argument(
            '--uploads-dir',
            default='',
            help='Directory containing *-tickets-*.md exports (default: Cursor uploads folder).',
        )
        parser.add_argument('--markdown', default='', help='Single markdown file path.')
        parser.add_argument('--slug', default='', help='Slug for --markdown (e.g. champions-league-tickets).')

    def handle(self, *args, **options):
        if options.get('html'):
            import json
            from urllib.parse import urlsplit
            from cms.content.tournament_storefront_import import extract_storefront_pack
            from cms.content.tournament_pack_registry import PACKS_DIR, _load_json_pack
            slug = options.get('slug') or ''
            url = options.get('source_url') or ''
            if not slug or urlsplit(url).scheme != 'https' or urlsplit(url).hostname not in ('www.1boxoffice.com', '1boxoffice.com'):
                raise CommandError('--html requires --slug and a 1BoxOffice --source-url.')
            from django.utils.text import slugify
            if slugify(slug) != slug:
                raise CommandError('Invalid tournament slug.')
            pack = extract_storefront_pack(Path(options['html']).read_text(encoding='utf-8'), slug, url)
            target = PACKS_DIR / f'{slug}.json'
            target.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            _load_json_pack.cache_clear()
            if options.get('apply'):
                from cms.models import SitePage
                from cms.content.tournament_pack_apply import apply_storefront_sections
                from cms.public_cache import bump_public_cache
                page = SitePage.objects.filter(slug=slug, page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind='tournament').first()
                if page is None:
                    raise CommandError(f'No existing tournament CMS page for {slug}; pack saved only.')
                apply_storefront_sections(page, pack)
                bump_public_cache()
            self.stdout.write(self.style.SUCCESS(f'Imported {len(pack["source_sections"])} sections: {target}'))
            return
        if options.get('apply'):
            raise CommandError('--apply requires --html.')
        uploads = (options.get('uploads_dir') or '').strip()
        single = (options.get('markdown') or '').strip()
        slug = (options.get('slug') or '').strip()
        if single:
            if not slug:
                self.stderr.write('Provide --slug with --markdown')
                return
            path = import_markdown_file(Path(single), slug)
            self.stdout.write(self.style.SUCCESS(f'Wrote {path}'))
            return
        written = generate_all_packs(Path(uploads) if uploads else None)
        for path in written:
            self.stdout.write(f'Wrote {path}')
        self.stdout.write(self.style.SUCCESS(f'Imported {len(written)} pack(s).'))
