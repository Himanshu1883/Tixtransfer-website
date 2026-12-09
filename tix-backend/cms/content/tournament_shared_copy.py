"""Shared tournament page blocks used when a JSON pack omits a section."""

from __future__ import annotations


def intro_marketplace_body(competition: str, *, hub_label: str = 'football tickets hub') -> str:
    return (
        f'1BoxOffice has operated as a verified resale marketplace since 2006, backed by a 150% money-back '
        f'guarantee on every order. This page covers everything a buyer needs before committing: typical resale '
        f'price ranges, how sales windows work, where to sit and how to complete a purchase in minutes. '
        f'If you want to compare {competition} against other competitions first, the full {hub_label} lists '
        f'every league and cup we stock.'
    )


def away_tickets_international_body(competition: str) -> str:
    return (
        f'Away supporters at {competition} fixtures are allocated a dedicated section by the host nation or '
        f'club, usually distributed through the visiting association’s supporter schemes. Those seats are often '
        f'named and tied to supporter records, so they rarely appear on the open resale market.\n\n'
        f'Fans travelling to support a specific nation should buy only in the away section when listings specify '
        f'it, since colours and chanting in home areas can breach ground regulations at international matches. '
        f'Neutrals are safest in central categories where mixed audiences are routine. When the away allocation '
        f'is unavailable, the practical alternative is often the reverse fixture in your nation’s home stadium.'
    )


UEFA_CLUB_RELATED_LINKS: list[dict[str, str]] = [
    {'label': 'UEFA Champions League Tickets', 'href': '/champions-league-tickets'},
    {'label': 'UEFA Europa League Tickets', 'href': '/europa-league-tickets'},
    {'label': 'UEFA Conference League Tickets', 'href': '/conference-league-tickets'},
    {'label': 'UEFA Super Cup Tickets', 'href': '/uefa-super-cup-tickets'},
]

DOMESTIC_LEAGUE_RELATED_LINKS: dict[str, list[dict[str, str]]] = {
    'serie-a-tickets': [
        {'label': 'UEFA Champions League Tickets', 'href': '/champions-league-tickets'},
        {'label': 'UEFA Europa League Tickets', 'href': '/europa-league-tickets'},
        {'label': 'Coppa Italia Tickets', 'href': '/coppa-italia-tickets'},
        {'label': 'Premier League Tickets', 'href': '/premier-league-tickets'},
        {'label': 'La Liga Tickets', 'href': '/la-liga-tickets'},
    ],
    'la-liga-tickets': [
        {'label': 'UEFA Champions League Tickets', 'href': '/champions-league-tickets'},
        {'label': 'UEFA Europa League Tickets', 'href': '/europa-league-tickets'},
        {'label': 'Copa del Rey Tickets', 'href': '/copa-del-rey-tickets'},
        {'label': 'Premier League Tickets', 'href': '/premier-league-tickets'},
        {'label': 'Serie A Tickets', 'href': '/serie-a-tickets'},
    ],
}

INTERNATIONAL_RELATED_LINKS: dict[str, list[dict[str, str]]] = {
    'uefa-euro-tickets': [
        {'label': 'UEFA Nations League Tickets', 'href': '/uefa-nations-league-tickets'},
        {'label': 'World Cup Tickets', 'href': '/world-cup-tickets'},
        {'label': 'International Friendly Tickets', 'href': '/international-friendly-tickets'},
    ],
    'uefa-nations-league-tickets': [
        {'label': 'UEFA Euro Tickets', 'href': '/uefa-euro-tickets'},
        {'label': 'World Cup Tickets', 'href': '/world-cup-tickets'},
        {'label': 'International Friendly Tickets', 'href': '/international-friendly-tickets'},
    ],
}


def related_links_for_slug(slug: str) -> list[dict[str, str]]:
    if slug in INTERNATIONAL_RELATED_LINKS:
        return list(INTERNATIONAL_RELATED_LINKS[slug])
    if slug in DOMESTIC_LEAGUE_RELATED_LINKS:
        return list(DOMESTIC_LEAGUE_RELATED_LINKS[slug])
    if slug in (
        'champions-league-tickets',
        'europa-league-tickets',
        'conference-league-tickets',
    ):
        return list(UEFA_CLUB_RELATED_LINKS)
    return []


def enrich_tournament_pack(pack: dict, *, short_label: str) -> dict:
    """Fill missing section copy and arrays so apply_tournament_copy_pack matches live site structure."""
    from cms.content.tournament_markdown_import import _parse_faqs, _parse_related_links

    out = dict(pack)
    sections: dict = dict(out.get('sections') or {})
    slug = str(out.get('slug') or '').strip()

    if 'intro-marketplace' not in sections:
        sections['intro-marketplace'] = {
            'heading': '',
            'body': intro_marketplace_body(short_label),
        }
    if 'away-tickets' not in sections:
        sections['away-tickets'] = {
            'heading': f'{short_label} Away Tickets and Allocations',
            'body': away_tickets_international_body(short_label),
        }

    faqs = list(out.get('faqs') or [])
    if not faqs:
        faq_body = (sections.get('faqs') or {}).get('body') or ''
        if faq_body:
            faqs = _parse_faqs(faq_body)
    out['faqs'] = faqs

    related = list(out.get('related_links') or [])
    if not related:
        rel_body = (sections.get('related-competitions') or {}).get('body') or ''
        related = _parse_related_links(rel_body) if rel_body else related_links_for_slug(slug)
    out['related_links'] = related

    if not (out.get('data_source') or '').strip():
        for key in ('faqs', 'season-overview', 'winners-table'):
            body = (sections.get(key) or {}).get('body') or ''
            if '1boxoffice is an independent' in body.lower():
                for line in body.splitlines():
                    if '1boxoffice is an independent' in line.lower() or line.strip().startswith('_'):
                        out['data_source'] = line.strip('_').strip()
                        break
            if out.get('data_source'):
                break

    out['sections'] = sections
    return out


def tournament_shared_items(key: str, extra: dict, *, page_slug: str = '') -> list[dict]:
    """Structured shared cards; source article blocks remain intact for rich-text clients."""
    from django.utils.text import slugify
    from cms.content.football_browse_copy import LIVE_WHY_US_CARDS
    from cms.content.reviews import FOOTBALL_TICKETS_REVIEWS, review_item_extra

    rows = []
    if key == 'reviews':
        rows = [{'title': title, 'body': body, 'extra': review_item_extra(author, country, date, stars)}
                for title, body, author, country, date, stars in FOOTBALL_TICKETS_REVIEWS]
    elif key == 'why-us':
        rows = [{'title': title, 'body': body, 'extra': {'icon': 'shield-check'}}
                for title, body in LIVE_WHY_US_CARDS]
    return [{'id': None, 'title': '', 'subtitle': '', 'body': '', 'href': '', 'image_url': '',
             'bg_image': '', 'badge': '', 'is_visible': True, 'sort_order': (index + 1) * 10,
             'slug': slugify(row['title'])[:80], **row}
            for index, row in enumerate(rows)]
