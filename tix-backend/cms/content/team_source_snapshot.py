"""Resumable, sequential source snapshots for the existing team copy-pack importer."""
from __future__ import annotations

import hashlib
import json
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree

import requests

from cms.content.team_pack_registry import PACKS_DIR, _aliases
from cms.content.team_storefront_import import combine_team_sources, extract_team_storefront_pack
from cms.content.tournament_storefront_import import MissingEditorialContent

SITEMAP = 'https://www.1boxoffice.com/sitemap/en/teams.xml'


def write_json(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def refresh_team_packs(directory: Path, output, *, catalog_json: Path | None = None) -> int:
    from cms.management.commands.import_all_team_storefront import fetch_source_html, SourceUnavailable, placeholder
    from cms.content.team_pack_registry import find_team_source_record

    directory.mkdir(parents=True, exist_ok=True)
    sitemap_path = directory / 'teams.xml'
    if not sitemap_path.exists():
        response = requests.get(SITEMAP, timeout=(10, 60))
        response.raise_for_status()
        ElementTree.fromstring(response.content)
        sitemap_path.write_bytes(response.content)
    urls = [node.text.strip() for node in ElementTree.fromstring(sitemap_path.read_bytes()).iter()
            if node.tag == '{http://www.sitemaps.org/schemas/sitemap/0.9}loc' and node.text]
    targets = {}
    for path in sorted(PACKS_DIR.glob('*.json')):
        pack = json.loads(path.read_text())
        for url in pack['source'].get('urls') or [pack['source']['url']]:
            targets[url] = path.stem
    aliases = _aliases()
    for url in urls:
        slug = url.rstrip('/').rsplit('/', 1)[-1].removesuffix('-tickets')
        targets.setdefault(url, aliases.get(slug, slug))
    if catalog_json:
        for row in json.loads(catalog_json.read_text()):
            slug = row['slug'].removesuffix('-tickets')
            if placeholder(slug) or find_team_source_record(slug, row.get('title', '')):
                continue
            source_slug = aliases.get(slug, slug)
            targets.setdefault(f'https://www.1boxoffice.com/en/{source_slug}-tickets', source_slug)
    report_path = directory / 'coverage.json'
    previous = json.loads(report_path.read_text())['pages'] if report_path.exists() else []
    records = {row['url']: row for row in previous}
    groups = defaultdict(list)
    failed_groups = set()
    for index, (url, slug) in enumerate(targets.items(), 1):
        cache = directory / (hashlib.sha256(url.encode()).hexdigest() + '.html')
        row = {'url': url, 'slug': slug}
        try:
            if placeholder(slug):
                raise SourceUnavailable('Tournament bracket placeholder, not a named team')
            if cache.exists() and records.get(url, {}).get('status') in ('available', 'unavailable'):
                html = cache.read_text(encoding='utf-8')
                final_url = records[url].get('final_url', url)
            else:
                for attempt in range(3):
                    try:
                        html, final_url = fetch_source_html(slug, url)
                        break
                    except requests.RequestException:
                        if attempt == 2:
                            raise
                        time.sleep(attempt + 1)
                cache.write_text(html, encoding='utf-8')
            row['final_url'] = final_url
            pack = extract_team_storefront_pack(html, slug, final_url)
            pack['source']['fetched_at'] = datetime.fromtimestamp(cache.stat().st_mtime, timezone.utc).isoformat()
            if pack['source']['editorial_status'] != 'available':
                raise SourceUnavailable('Source has no team editorial copy')
            groups[slug].append(pack)
            row.update(status='available', sections=pack['source']['section_count'],
                       tables=pack['source']['table_count'], sha256=pack['source']['sha256'],
                       fetched_at=pack['source']['fetched_at'])
        except (SourceUnavailable, MissingEditorialContent) as exc:
            row.update(status='unavailable', reason=str(exc))
        except (ValueError, requests.RequestException) as exc:
            row.update(status='failed', reason=str(exc))
            failed_groups.add(slug)
        records[url] = row
        write_json(report_path, {'sitemap': SITEMAP, 'counts': dict(Counter(r['status'] for r in records.values())),
                                 'pages': list(records.values())})
        output.write(f'[{index}/{len(targets)}] {slug}: {row["status"]}')
        output.flush()
    written = 0
    for slug, packs in groups.items():
        if slug in failed_groups:
            continue  # Never replace a complete pack with a partially fetched article.
        pack = combine_team_sources(packs)
        write_json(PACKS_DIR / f'{slug}.json', pack)
        written += 1
    output.write(f'Wrote {written} packs. Coverage: {report_path}')
    return sum(row['status'] == 'failed' for row in records.values())
