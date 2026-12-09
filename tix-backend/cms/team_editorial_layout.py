"""Shared team presentation, derived from saved content without changing CMS records."""
from __future__ import annotations

import re


THEME = 'arsenal-v1'
CATALOG_SECTIONS = {
    'hero', 'upcoming-events', 'upcoming-fixtures', 'featured-fixtures',
    'popular-fixtures', 'live-team-prices', 'browse-other-teams', 'reviews',
    'source-reviews', 'newsletter', 'trust-banner',
}
ROLE_ORDER = [
    'overview', 'prices', 'season-tickets', 'fastest', 'seats', 'priorities',
    'hospitality', 'away', 'how-to-buy', 'delivery', 'entry', 'why-1box',
    'reviews', 'why-us', 'faq', 'routes', 'demand', 'membership', 'stadium',
    'glance', 'history', 'legends', 'honours', 'rivals', 'form', 'squad',
    'prose', 'competitions', 'home-fixtures', 'away-fixtures', 'browse-other-teams',
]
ROLE_PATTERNS = (
    ('home-fixtures', r'(?:^|-)home-fixtures(?:-\d+)?$'),
    ('away-fixtures', r'(?:^|-)away-fixtures(?:-\d+)?$'),
    ('competitions', r'where-.*compete'),
    ('why-us', r'(?:^|-)why-us$'),
    ('why-1box', r'why-(?:fans-buy|book|buy).*1box'),
    ('faq', r'faq|questions-answered|quick-answers'),
    ('season-tickets', r'season-ticket'),
    ('prices', r'what-youll-pay|ticket-prices|ticket-pricing'),
    ('priorities', r'matching-the-seat|seat-by-priority'),
    ('seats', r'where-to-sit|seating-guide'),
    ('hospitality', r'hospitality|matchday-with-the-extras'),
    ('how-to-buy', r'how-to-buy|from-search-to-seat'),
    ('delivery', r'tickets-arrive|order-reaches|ticket-delivery'),
    ('entry', r'getting-through-the-gates|delivery-entry'),
    ('fastest', r'fixtures-that-(?:disappear|sell)|derby-tickets-and-the-fixtures'),
    ('away', r'following-.*-on-the-road|^away-tickets$'),
    ('routes', r'more-routes-in'),
    ('demand', r'what-keeps-.*full|ticket-demand'),
    ('membership', r'no-membership|without-membership'),
    ('stadium', r'(?:stadium|park|nou|trafford|anfield|bernabeu)-experience'),
    ('glance', r'at-a-glance|^club-info$'),
    ('legends', r'the-names-(?:on|in|above)|legends'),
    ('honours', r'cabinet|honours|trophies'),
    ('rivals', r'matches-that-matter|rivalries'),
    ('form', r'last-five-campaigns|recent-seasons'),
    ('squad', r'squad'),
    ('history', r'history|^club-story$'),
    ('overview', r'intro-marketplace|^overview$'),
)
REPLACEMENTS = {
    'hospitality': ['hospitality'], 'how-to-buy': ['how-to-buy'],
    'glance': ['club-info'], 'history': ['club-story'], 'membership': ['no-membership'],
    'faq': ['faqs'], 'why-us': ['why-us'], 'delivery': ['delivery-entry'],
    'home-fixtures': ['home-tickets'], 'away-fixtures': ['away-tickets'],
}


def team_editorial_role(section: dict) -> str:
    extra = section.get('extra') or {}
    design = extra.get('reference_design') or {}
    if isinstance(design, dict) and design.get('id') in ROLE_ORDER:
        return design['id']
    key = str(extra.get('template_key') or section.get('key') or '').lower()
    for role, pattern in ROLE_PATTERNS:
        if re.search(pattern, key):
            return role
    # Club histories have different titles, but share dated era headings and timelines.
    blocks = extra.get('blocks') or []
    dated_headings = [b for b in blocks if isinstance(b, dict) and b.get('type') == 'heading'
                      and re.search(r'\b(?:18|19|20)\d{2}\b', str(b.get('text') or ''))]
    if len(dated_headings) >= 2 and any(isinstance(b, dict) and b.get('type') == 'list' for b in blocks):
        return 'history'
    return 'prose'


def attach_team_editorial_layout(payload: dict) -> dict:
    """Annotate every team's own sections; keep text, visibility and explicit order intact."""
    extra = payload.get('extra') or {}
    if extra.get('entity_kind') != 'team':
        return payload
    sections = []
    for original in payload.get('sections', []):
        section_extra = original.get('extra') or {}
        key = section_extra.get('template_key') or original.get('key')
        if key in CATALOG_SECTIONS or not original.get('is_visible', True):
            sections.append(original)
            continue
        role = team_editorial_role(original)
        saved_layout = section_extra.get('team_layout')
        layout = {'theme': THEME, 'role': role}
        if str(key).startswith('source-'):
            layout['replaces'] = REPLACEMENTS.get(role, [])
        if isinstance(saved_layout, dict):
            layout.update(saved_layout)
        sections.append({**original, 'extra': {**section_extra, 'team_layout': layout}})

    page_extra = {**extra, 'team_layout': THEME}
    # CMS-authored ordering wins. Otherwise all teams follow the Arsenal reading order.
    if extra.get('layout_order_mode') != 'cms' and not extra.get('section_order'):
        def rank(section):
            section_extra = section.get('extra') or {}
            key = section_extra.get('template_key') or section.get('key')
            if key in ('hero', 'popular-fixtures', 'featured-fixtures', 'upcoming-events', 'upcoming-fixtures', 'live-team-prices'):
                return -10 + ['hero', 'popular-fixtures', 'featured-fixtures', 'upcoming-events', 'upcoming-fixtures', 'live-team-prices'].index(key)
            role = (section_extra.get('team_layout') or {}).get('role', key)
            return ROLE_ORDER.index(role) if role in ROLE_ORDER else ROLE_ORDER.index('prose')
        page_extra['section_order'] = [str((s.get('extra') or {}).get('template_key') or s['key'])
                                       for s in sorted(sections, key=rank)]
    return {**payload, 'extra': page_extra, 'sections': sections}
