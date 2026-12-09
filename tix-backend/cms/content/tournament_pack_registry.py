"""Load tournament CMS copy packs (JSON) and Premier League Python pack."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

PACKS_DIR = Path(__file__).resolve().parent / 'tournament_packs'

PRIORITY_TOURNAMENT_SLUGS: tuple[str, ...] = (
    'premier-league-tickets',
    'champions-league-tickets',
    'uefa-euro-tickets',
    'serie-a-tickets',
    'la-liga-tickets',
    'europa-league-tickets',
    'uefa-nations-league-tickets',
    'conference-league-tickets',
)

# Marketing slugs -> tournament_name substrings (case-insensitive match).
TOURNAMENT_SLUG_NAME_HINTS: dict[str, tuple[str, ...]] = {
    'premier-league-tickets': ('premier league',),
    'champions-league-tickets': ('champions league', 'uefa champions league'),
    'uefa-euro-tickets': ('uefa euro', 'european championship', 'euro 202'),
    'serie-a-tickets': ('serie a',),
    'la-liga-tickets': ('la liga', 'laliga'),
    'europa-league-tickets': ('europa league', 'uefa europa league'),
    'uefa-nations-league-tickets': ('nations league', 'uefa nations league'),
    'conference-league-tickets': ('conference league', 'uefa conference league'),
}

BREADCRUMB_LABELS: dict[str, str] = {
    'premier-league-tickets': 'Premier League',
    'champions-league-tickets': 'Champions League',
    'uefa-euro-tickets': 'UEFA Euro',
    'serie-a-tickets': 'Serie A',
    'la-liga-tickets': 'La Liga',
    'europa-league-tickets': 'Europa League',
    'uefa-nations-league-tickets': 'UEFA Nations League',
    'conference-league-tickets': 'Conference League',
}


def canonical_tournament_slug_for_name(name: str) -> str | None:
    lowered = (name or '').strip().lower()
    if not lowered:
        return None
    for slug, hints in TOURNAMENT_SLUG_NAME_HINTS.items():
        if any(hint in lowered for hint in hints):
            return slug
    return None


def resolve_tournament_page_slug(page_slug: str, title: str) -> str:
    slug = (page_slug or '').strip().lower()
    if slug in PRIORITY_TOURNAMENT_SLUGS or slug.endswith('-tickets'):
        return slug
    canonical = canonical_tournament_slug_for_name(title)
    return canonical or slug


@lru_cache(maxsize=32)
def _load_json_pack(slug: str) -> dict[str, Any] | None:
    path = PACKS_DIR / f'{slug}.json'
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding='utf-8'))


def _premier_league_pack() -> dict[str, Any]:
    from cms.content.premier_league_tournament_copy import (
        PREMIER_LEAGUE_DATA_SOURCE,
        PREMIER_LEAGUE_FAQS,
        PREMIER_LEAGUE_HERO_BODY,
        PREMIER_LEAGUE_HOW_TO_BUY_STEPS,
        PREMIER_LEAGUE_RELATED_LINKS,
        PREMIER_LEAGUE_SECTIONS,
        PREMIER_LEAGUE_SEO_TITLE,
        PREMIER_LEAGUE_VALUE_BULLETS,
        PREMIER_LEAGUE_CLUB_PRICING_TABLE,
    )

    link_map = {
        'FA Cup Tickets': '/fa-cup-tickets',
        'Carabao Cup Tickets': '/efl-cup-tickets',
        'FA Community Shield Tickets': '/fa-community-shield-tickets',
        'UEFA Champions League Tickets': '/champions-league-tickets',
        'UEFA Europa League Tickets': '/europa-league-tickets',
        'UEFA Conference League Tickets': '/conference-league-tickets',
        'EFL Championship Tickets': '/efl-championship-tickets',
    }
    return {
        'slug': 'premier-league-tickets',
        'seo_title': PREMIER_LEAGUE_SEO_TITLE,
        'seo_description': (
            'Buy Premier League tickets for the 2026/27 season — verified resale listings for all 20 clubs '
            'with a 150% money-back guarantee.'
        ),
        'hero_heading': 'Premier League Tickets',
        'hero_body': PREMIER_LEAGUE_HERO_BODY,
        'sections': PREMIER_LEAGUE_SECTIONS,
        'faqs': PREMIER_LEAGUE_FAQS,
        'how_to_buy_steps': PREMIER_LEAGUE_HOW_TO_BUY_STEPS,
        'value_bullets': PREMIER_LEAGUE_VALUE_BULLETS,
        'related_links': [
            {'label': label, 'href': link_map.get(label, f'/{label.lower().replace(" ", "-")}')}
            for label in PREMIER_LEAGUE_RELATED_LINKS
        ],
        'pricing_table': PREMIER_LEAGUE_CLUB_PRICING_TABLE,
        'data_source': PREMIER_LEAGUE_DATA_SOURCE,
        'browse_teams_body': 'Browse tickets by your favourite Premier League team below.',
        'featured_subheading': "Don't Miss These",
        'upcoming_heading_suffix': 'Premier League',
    }


def get_tournament_copy_pack(slug: str, title: str = '') -> dict[str, Any] | None:
    resolved = resolve_tournament_page_slug(slug, title)
    pack = _load_json_pack(slug) or _load_json_pack(resolved)
    if pack is None and resolved == 'premier-league-tickets':
        return _premier_league_pack()
    if pack is not None:
        return pack
    if resolved != slug:
        return _load_json_pack(slug)
    return None
