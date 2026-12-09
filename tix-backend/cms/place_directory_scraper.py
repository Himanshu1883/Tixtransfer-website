"""Fetch place-directory SEO copy from the public storefront (with JSON pack fallback)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests
from django.conf import settings

from cms.pages.kinds import DIRECTORY_CITIES, DIRECTORY_COUNTRIES, DIRECTORY_VENUES

PACKS_DIR = Path(__file__).resolve().parent / 'content' / 'place_directory_packs'

STOREFRONT_PATHS = {
    DIRECTORY_VENUES: '/en/venues',
    DIRECTORY_CITIES: '/en/cities',
    DIRECTORY_COUNTRIES: '/en/countries',
}

_SESSION = requests.Session()
_SESSION.headers.update(
    {
        'User-Agent': 'Mozilla/5.0 (compatible; 1boxoffice-cms/1.0; +https://www.1boxoffice.com/)',
        'Accept': 'text/html,application/xhtml+xml',
        'Accept-Language': 'en-GB,en;q=0.9',
    }
)


def _frontend_base() -> str:
    base = (getattr(settings, 'FRONTEND_URL', '') or 'https://www.1boxoffice.com').rstrip('/')
    return base


def fetch_storefront_html(slug: str) -> str:
    path = STOREFRONT_PATHS.get(slug, f'/en/{slug}')
    url = urljoin(_frontend_base() + '/', path.lstrip('/'))
    response = _SESSION.get(url, timeout=30, allow_redirects=True)
    response.raise_for_status()
    return response.text


def _decode_next_f_chunks(html: str) -> str:
    blob_parts: list[str] = []
    for match in re.finditer(r'self\.__next_f\.push\((\[.*?\])\)', html):
        try:
            payload = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        if len(payload) >= 2 and isinstance(payload[1], str):
            blob_parts.append(payload[1])
    return ''.join(blob_parts)


def _meta_content(html: str, *, prop: str | None = None, name: str | None = None) -> str:
    if prop:
        pattern = rf'<meta[^>]+property=["\']{re.escape(prop)}["\'][^>]+content=["\']([^"\']+)["\']'
    else:
        pattern = rf'<meta[^>]+name=["\']{re.escape(name or "")}["\'][^>]+content=["\']([^"\']+)["\']'
    match = re.search(pattern, html, re.I)
    return (match.group(1).strip() if match else '')


def _title_tag(html: str) -> str:
    match = re.search(r'<title>([^<]+)</title>', html, re.I)
    return re.sub(r'\s+', ' ', (match.group(1) if match else '').replace('&amp;', '&')).strip()


def _extract_markers(blob: str, markers: tuple[str, ...]) -> bool:
    return any(marker in blob for marker in markers)


def scrape_place_directory_seo(slug: str) -> dict[str, Any]:
    """
    Try to read SEO fields from the live storefront HTML.
    Returns partial pack (seo_title, seo_description, hero_heading, hero_body) — may be empty.
    """
    slug = (slug or '').strip()
    markers = {
        DIRECTORY_VENUES: ('Browse Stadium', 'Stadium directory', 'Venue Tickets'),
        DIRECTORY_CITIES: ('Browse by City', 'City tickets', 'Popular Destinations'),
        DIRECTORY_COUNTRIES: ('Browse by Country', 'Country directory', 'Search by country'),
    }.get(slug, ())
    try:
        html = fetch_storefront_html(slug)
    except requests.RequestException:
        return {}
    blob = html + _decode_next_f_chunks(html)
    if markers and not _extract_markers(blob, markers):
        return {
            'scrape_note': 'Storefront HTML did not contain expected directory copy (client-rendered or redirect).',
        }
    seo_title = _meta_content(html, prop='og:title') or _title_tag(html)
    seo_description = _meta_content(html, prop='og:description') or _meta_content(html, name='description')
    hero_heading = ''
    for pattern in (
        r'"heading"\s*:\s*"([^"]{3,120})"',
        r'<h1[^>]*>([^<]{3,120})</h1>',
    ):
        match = re.search(pattern, blob, re.I)
        if match:
            hero_heading = match.group(1).strip()
            break
    return {
        'seo_title': seo_title,
        'seo_description': seo_description,
        'hero_heading': hero_heading,
    }


def load_place_directory_pack(slug: str) -> dict[str, Any] | None:
    path = PACKS_DIR / f'{slug}.json'
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding='utf-8'))


def merged_place_directory_pack(slug: str, *, try_scrape: bool = True) -> dict[str, Any] | None:
    pack = load_place_directory_pack(slug)
    if pack is None:
        return None
    if not try_scrape:
        return pack
    scraped = scrape_place_directory_seo(slug)
    merged = dict(pack)
    title = (scraped.get('seo_title') or '').lower()
    looks_like_directory = any(token in title for token in ('venue', 'stadium', 'city', 'cities', 'country', 'countries'))
    for key in ('seo_title', 'seo_description'):
        value = (scraped.get(key) or '').strip()
        if value and (looks_like_directory or key == 'seo_description'):
            merged[key] = value
    for key in ('hero_heading', 'hero_body'):
        value = (scraped.get(key) or '').strip()
        if value and len(value) > 12:
            merged[key] = value
    if scraped.get('scrape_note'):
        merged.setdefault('meta', {})['scrape_note'] = scraped['scrape_note']
    return merged
