"""Sequential, resumable performer snapshots; never writes to the database."""
import json
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import requests

from cms.content.team_source_snapshot import write_json
from cms.content.team_storefront_import import include_missing_faqs
from cms.content.tournament_storefront_import import extract_storefront_pack, MissingEditorialContent
from cms.content.sports_category_import import storefront_href

ROOT = Path(__file__).resolve().parent
PACK_FILE = ROOT / 'performer_pages.json'


def reviewed_performer_types():
    """Exact source identities reviewed against public artist pages, not name guesses."""
    rows = json.loads((ROOT / 'performer_schema_types.json').read_text())
    return {row['source_url']: row['schema_type'] for row in rows}


SITEMAP_URL = 'https://www.1boxoffice.com/sitemap/en/artists.xml'
# These entries are misclassified in the upstream artists sitemap.
NON_PERFORMERS = {'football-tickets', 'handball-tickets', 'basketball-team-tickets',
                  'sports-tickets', "rugby---men's-tickets", "rugby---men's-t20-world-cup-tickets",
                  'rugby-team-tickets'}


def performer_targets(xml, existing):
    targets = set(existing)
    for node in ET.fromstring(xml).iter():
        if node.tag.rsplit('}', 1)[-1] != 'loc':
            continue
        url = urlsplit(node.text or '')
        if url.scheme != 'https' or url.netloc != 'www.1boxoffice.com' or not url.path.startswith('/en/'):
            raise ValueError('Unexpected artist sitemap URL')
        slug = url.path.removeprefix('/en/').rstrip('/')
        if '/' in slug or not slug.endswith('-tickets') or url.query or url.fragment:
            raise ValueError('Unexpected artist sitemap path')
        targets.add(slug)
    return sorted(targets)


def extract_performer_pack(html, slug, url):
    pack = extract_storefront_pack(html, slug, url,
        editorial_selector='.container > .rich-content, .accordion-wrapper', include_team_intro=True)
    include_missing_faqs(pack)
    for section in pack['source_sections']:
        for block in section['blocks']:
            for link in block.get('links', []):
                link['href'] = storefront_href(link['href'])
        if section.get('cta_href'):
            section['cta_href'] = storefront_href(section['cta_href'])
    return pack


def refresh_performer_packs(directory, output, selected=None):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    packs = json.loads(PACK_FILE.read_text())
    sitemap = directory / 'artists.xml'
    if not sitemap.exists():
        response = requests.get(SITEMAP_URL, timeout=(10, 45))
        response.raise_for_status()
        performer_targets(response.text, packs)  # Validate before caching.
        sitemap.write_text(response.text)
    targets = performer_targets(sitemap.read_text(), packs)
    if selected:
        unknown = set(selected) - set(targets)
        if unknown:
            raise ValueError('Unknown performer source: ' + ', '.join(sorted(unknown)))
        targets = [slug for slug in targets if slug in selected]
    report = []
    failures = 0
    for slug in targets:
        url = f'https://www.1boxoffice.com/en/{slug}'
        row = {'slug': slug, 'url': url}
        try:
            if slug in NON_PERFORMERS:
                row.update(status='excluded', reason='Sports entry in upstream artists sitemap')
            else:
                cache = directory / (slug + '.html')
                if not cache.exists():
                    response = requests.get(url, timeout=(10, 45), allow_redirects=False)
                    if response.status_code in (301, 302, 303, 307, 308, 404, 410):
                        raise MissingEditorialContent(f'HTTP {response.status_code}; no matching performer article')
                    response.raise_for_status()
                    if response.status_code != 200:
                        raise ValueError(f'Unexpected HTTP {response.status_code}')
                    cache.write_text(response.content.decode('utf-8'))
                pack = extract_performer_pack(cache.read_text(), slug, url)
                pack['source']['fetched_at'] = datetime.fromtimestamp(cache.stat().st_mtime, timezone.utc).isoformat()
                packs[slug] = pack
                row.update(status=pack['source']['editorial_status'], sections=len(pack['source_sections']),
                           tables=pack['source'].get('table_count', 0), sha256=pack['source']['sha256'])
        except MissingEditorialContent as exc:
            row.update(status='unavailable', reason=str(exc))
        except (requests.RequestException, ValueError) as exc:
            failures += 1
            row.update(status='failed', reason=str(exc))
        report.append(row)
        write_json(directory / 'coverage.json', report)
        output.write(f'{slug}: {row["status"]}')
        output.flush()
    # Do not publish a partially failed refresh over the deployable snapshot.
    if not failures:
        write_json(PACK_FILE, packs)
        write_json(ROOT / 'performer_source_coverage.json', report)
    return failures
