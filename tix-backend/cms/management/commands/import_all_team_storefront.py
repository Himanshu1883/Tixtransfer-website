"""Seed team editorial sections from bundled packs or their English storefront pages."""
import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

import requests
from django.core.management.base import BaseCommand, CommandError

from cms.models import SitePage
from cms.pages.entity_catalog import build_teams_index
from cms.pages.factory import ensure_team_entity_page
from cms.public_cache import batch_public_cache_invalidation, bump_public_cache
from cms.content.team_pack_apply import apply_team_storefront_pack
from cms.content.team_pack_registry import find_team_source_record
from cms.content.team_storefront_import import extract_team_storefront_pack, combine_team_sources
from cms.content.tournament_storefront_import import MissingEditorialContent


SOURCE_SLUGS = {
    'lillestrm': 'lillestrom',
    'brentford': 'brentford-fc',
    'fulham': 'fulham-fc',
    'elche-cf': 'elche',
    'bournemouth': 'afc-bournemouth',
    'monaco': 'as-monaco',
    'brighton-hove-albion': 'brighton-hove-albion-fc',
    'lorient': 'fc-lorient',
    'lille': 'lille-osc',
    'lens': 'rc-lens',
}


class SourceUnavailable(ValueError):
    """The source site has no matching team editorial page."""


def placeholder(slug):
    return re.fullmatch(
        r'(?:[wl]-?[0-9]+|[a-l][1-4]|[1-4]-?(?:[a-l]-?){1,5}|'
        r'3rd-place-(?:[a-l]-?){1,6}|team-[0-9]+|tbc|tbd|'
        r'play-off-winner-[0-9]+|(?:winner|loser)-of-[a-z0-9-]+)'
        r'(?:-teams?)?', slug.removesuffix('-tickets'))


def fetch_pack(slug):
    team = slug.removesuffix('-tickets')
    source_slug = SOURCE_SLUGS.get(team, team) + '-tickets'
    url = f'https://www.1boxoffice.com/en/{quote(source_slug, safe="")}'
    return fetch_source_page(slug, url)


def fetch_source_page(slug, url):
    html, url = fetch_source_html(slug, url)
    try:
        pack = extract_team_storefront_pack(html, slug, url)
    except MissingEditorialContent as exc:
        raise SourceUnavailable(str(exc)) from exc
    if pack['source']['editorial_status'] != 'available':
        raise SourceUnavailable('No team editorial sections found')
    return pack


def fetch_source_html(slug, url):
    parts = urlsplit(url)
    if (parts.scheme != 'https' or parts.netloc != 'www.1boxoffice.com'
            or not parts.path.startswith('/en/') or parts.query or parts.fragment):
        raise ValueError('Invalid team source URL')
    source_slug = parts.path.rstrip('/').rsplit('/', 1)[-1]
    team = source_slug.removesuffix('-tickets')
    response = requests.get(url, timeout=(4, 15), allow_redirects=False)
    allowed_paths = {f'/en/{source_slug}', f'/en/fifa-world-cup-tickets/{team}', f'/en/football-world-cup/{source_slug}'}
    for _ in range(2):
        if not response.is_redirect:
            break
        target = urlsplit(urljoin(url, response.headers['Location']))
        if target.scheme != 'https' or target.netloc != 'www.1boxoffice.com' or target.path.rstrip('/') not in allowed_paths:
            raise SourceUnavailable(f'Source redirects away from the team page: {target.path}')
        url = target.geturl()
        response = requests.get(url, timeout=(4, 15), allow_redirects=False)
    if response.status_code in (404, 410):
        raise SourceUnavailable(f'HTTP {response.status_code}')
    if response.status_code != 200:
        raise ValueError(f'HTTP {response.status_code}')
    return response.content.decode('utf-8'), url


def refresh_bundled_sources(slug, record):
    urls = record['source'].get('urls') or [record['source']['url']]
    return combine_team_sources([fetch_source_page(slug, url) for url in urls])


class Command(BaseCommand):
    help = 'Seed every catalogue team using bundled editorial packs and fetch missing source pages.'

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument('--bundled-only', action='store_true', help='Use verified local packs without contacting the source site.')
        mode.add_argument('--refresh', action='store_true', help='Fetch current source for every team.')
        parser.add_argument('--slug', help='Process a single team CMS slug.')
        parser.add_argument('--catalog-json', type=Path, help='Additional verified catalogue id/title/slug rows, including teams without upcoming fixtures.')
        parser.add_argument('--include-source-only', action='store_true', help='Create missing team CMS pages from verified bundled articles without inventing supplier IDs.')
        parser.add_argument('--workers', type=int, default=1)
        parser.add_argument('--overwrite-editorial', action='store_true', help='Restore source-owned hero/editorial fields even when CMS-preserved. Fixtures and unrelated sections are unchanged.')

    def handle(self, *args, **options):
        workers = options['workers']
        if not 1 <= workers <= 8:
            raise CommandError('--workers must be between 1 and 8.')
        additional_rows = []
        if options['catalog_json']:
            try:
                additional_rows = json.loads(Path(options['catalog_json']).read_text())
                if not isinstance(additional_rows, list) or any(
                    not isinstance(row, dict) or any(not isinstance(row.get(key), str) or not row[key].strip()
                                                   for key in ('id', 'title', 'slug'))
                    or not re.fullmatch(r'[a-z0-9-]+', row['slug']) for row in additional_rows
                ):
                    raise ValueError('Expected a list of nonempty id/title/slug string records.')
            except (OSError, ValueError) as exc:
                raise CommandError(f'Invalid catalogue JSON: {exc}') from exc
        teams = SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind='team')
        slug = options['slug']
        if slug:
            teams = teams.filter(slug__in=[slug.removesuffix('-tickets'), slug.removesuffix('-tickets') + '-tickets'])
        pages = {p.slug: p for p in teams}
        known_ids = {str(p.extra.get('catalog_id') or p.extra.get('entity_id')) for p in pages.values()}
        failures = 0
        unavailable = 0
        with batch_public_cache_invalidation() as publication, ThreadPoolExecutor(max_workers=workers) as pool:
            for row in [*build_teams_index(limit=None), *additional_rows]:
                if placeholder(row['slug']):
                    continue
                if slug and row['slug'].removesuffix('-tickets') != slug.removesuffix('-tickets'):
                    continue
                if row['slug'] in pages or str(row['id']) in known_ids:
                    continue
                page = ensure_team_entity_page(row['id'], row['title'], slug=row['slug'],
                                               image_url=row.get('image_url') or '')
                pages[page.slug] = page
                known_ids.add(str(row['id']))
            if options['include_source_only']:
                from cms.content.team_pack_registry import PACKS_DIR
                for path in sorted(PACKS_DIR.glob('*.json')):
                    source_slug = path.stem
                    if slug and slug.removesuffix('-tickets') != source_slug:
                        continue
                    if placeholder(source_slug):
                        continue
                    pack = json.loads(path.read_text())
                    if (pack.get('source', {}).get('editorial_status') != 'available'
                            and not pack.get('source', {}).get('verified_empty_team_page')):
                        continue
                    source_path = urlsplit(pack.get('source', {}).get('url', '')).path
                    if source_path.startswith('/en/uefa-nations-league/'):
                        scoped_slug = 'uefa-nations-league-' + source_path.rsplit('/', 1)[-1]
                        scoped, _ = SitePage.objects.get_or_create(slug=scoped_slug, defaults={
                            'title': pack.get('hero_heading') or source_slug,
                            'page_type': SitePage.TYPE_ENTITY_DETAIL,
                            'extra': {'entity_kind': 'team'}})
                        if (scoped.extra or {}).get('entity_kind') != 'team':
                            continue
                        scoped.extra = {**scoped.extra, 'competition_scope': 'uefa-nations-league',
                            'storefront_href': source_path.removeprefix('/en'),
                            'title': source_slug.replace('-', ' ').title()}
                        scoped.save(update_fields=['extra', 'updated_at'])
                        from cms.content.team_entity_page import add_missing_team_entity_sections
                        add_missing_team_entity_sections(scoped)
                        pages[scoped.slug] = scoped
                    variants = [source_slug, source_slug + '-tickets']
                    if any(key in pages for key in variants):
                        continue
                    existing = SitePage.objects.filter(slug__in=variants).first()
                    if existing:
                        if (existing.extra or {}).get('entity_kind') == 'team':
                            pages[existing.slug] = existing
                        continue
                    title = (pack.get('hero_heading') or source_slug).removesuffix(' Tickets')
                    page = SitePage.objects.create(slug=source_slug + '-tickets', title=title,
                        page_type=SitePage.TYPE_ENTITY_DETAIL, is_published=True,
                        extra={'entity_kind': 'team', 'title': title, 'source_only': True,
                               'storefront_href': '/' + source_slug + '-tickets'})
                    from cms.content.team_entity_page import add_missing_team_entity_sections
                    add_missing_team_entity_sections(page)
                    pages[page.slug] = page
            if slug and not pages:
                raise CommandError(f'Unknown catalogue team: {slug}')
            sources = defaultdict(list)
            skipped = 0
            bundled = []
            for page in pages.values():
                if placeholder(page.slug):
                    skipped += 1
                    continue
                pack = find_team_source_record(page.slug, page.title)
                # Even when the source has no article, a known team needs its
                # ordinary hero/fixtures template to remain a routable page.
                if (not pack or pack['source']['editorial_status'] != 'available') and not page.sections.exists():
                    from cms.content.team_entity_page import add_missing_team_entity_sections
                    add_missing_team_entity_sections(page)
                if options['bundled_only'] and not pack:
                    unavailable += 1
                    self.stderr.write(f'{page.slug}: no bundled source copy available')
                    continue
                if options['refresh'] or not pack:
                    sources[page.slug.removesuffix('-tickets')].append(page)
                elif pack['source']['editorial_status'] != 'available':
                    unavailable += 1
                    self.stderr.write(f"{page.slug}: {pack['source'].get('reason', 'No source copy')}")
                else:
                    bundled.append((page, pack))
            pending = {}
            for key, group in sources.items():
                record = find_team_source_record(group[0].slug, group[0].title)
                if record and record['source'].get('editorial_status') == 'available':
                    future = pool.submit(refresh_bundled_sources, key, record)
                else:
                    future = pool.submit(fetch_pack, key)
                pending[future] = group
            for page, pack in bundled:
                apply_team_storefront_pack(page, pack, overwrite_editorial=options['overwrite_editorial'])
            for future in as_completed(pending):
                group = pending[future]
                labels = ', '.join(page.slug for page in group)
                try:
                    pack = future.result()
                except SourceUnavailable as exc:
                    unavailable += len(group)
                    self.stdout.write(f'{labels}: unavailable ({exc})')
                    continue
                except (ValueError, requests.RequestException) as exc:
                    failures += len(group)
                    self.stderr.write(f'{labels}: {exc}')
                    continue
                for page in group:
                    apply_team_storefront_pack(page, pack, overwrite_editorial=options['overwrite_editorial'])
            # A successful rerun must also repair stale API/Next responses when
            # the database already contains the exact same source content.
            if pages:
                bump_public_cache()
        self.stdout.write(f'Teams: {len(pages)}, seeded or current: {len(pages) - failures - unavailable - skipped}, unavailable: {unavailable}, placeholders: {skipped}, failed: {failures}')
        if failures:
            raise CommandError('Some source pages were unavailable. See team slugs above.')
        if publication.get('publication_failed'):
            raise CommandError('Team content was saved, but public cache invalidation failed. Restore the cache connection and rerun this command.')
