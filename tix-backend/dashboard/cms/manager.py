from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from cms.models import PageSection

# Display metadata for homepage section keys (seed + custom sections).
SECTION_META: dict[str, dict[str, str]] = {
    'hero': {
        'title': 'Hero Section',
        'description': 'Main headline, search bar, and trust line',
        'group': 'above-fold',
    },
    'trust-strip': {
        'title': 'Trust strip', 'description': 'Compact editable trust messages', 'group': 'above-fold',
    },
    'big-events': {
        'title': 'Big Events Coming Up',
        'description': 'Catalogue highlights, selected events and card layout',
        'group': 'discovery',
    },
    'featured-events': {
        'title': 'Featured Events',
        'description': 'Trending events carousel',
        'group': 'above-fold',
    },
    'popular-competitions': {
        'title': 'Popular Competitions',
        'description': 'Top leagues and tournaments',
        'group': 'discovery',
    },
    'teams': {
        'title': 'Browse by Football Team',
        'description': 'Club grid with logos',
        'group': 'discovery',
    },
    'marketplace': {
        'title': 'Marketplace',
        'description': 'Buy and sell tickets CTA',
        'group': 'discovery',
    },
    'guides': {
        'title': 'Guides & News',
        'description': 'Blog and buying guides',
        'group': 'discovery',
    },
    'reviews': {
        'title': 'Reviews',
        'description': 'Trustpilot-style testimonials',
        'group': 'trust',
    },
    'brand-story': {
        'title': 'Brand Story',
        'description': 'Mosaic imagery and story copy',
        'group': 'trust',
    },
    'why-us': {
        'title': 'Why Us',
        'description': 'Value proposition cards',
        'group': 'trust',
    },
    'stats': {
        'title': 'Stats',
        'description': 'Marketplace scale metrics',
        'group': 'trust',
    },
    'popular-events': {
        'title': 'Popular Events',
        'description': 'Cross-category event highlights',
        'group': 'discovery',
    },
    'browse-routes': {
        'title': 'Browse routes',
        'description': 'Venues, cities, countries and help links',
        'group': 'discovery',
    },
    'featured-artists': {
        'title': 'Featured artists',
        'description': 'Performer spotlight cards',
        'group': 'discovery',
    },
    'venues-spotlight': {
        'title': 'Venues spotlight',
        'description': 'Featured stadiums and arenas',
        'group': 'discovery',
    },
    'popular-cities': {
        'title': 'Popular cities',
        'description': 'City browsing cards',
        'group': 'discovery',
    },
    'popular-countries': {
        'title': 'Popular countries',
        'description': 'Country browsing cards',
        'group': 'discovery',
    },
    'content-intro': {
        'title': 'Content intro',
        'description': 'SEO intro block with bullets',
        'group': 'seo',
    },
    'venue-browse': {
        'title': 'Browse by venue',
        'description': 'Venue directory promo with image',
        'group': 'seo',
    },
    'city-browse': {
        'title': 'Browse by city',
        'description': 'City browsing promo with image',
        'group': 'seo',
    },
    'buying-tips': {
        'title': 'Buying tips',
        'description': 'Bullet-style shopping advice',
        'group': 'seo',
    },
    'delivery-entry': {
        'title': 'Delivery & entry',
        'description': 'Delivery method guidance',
        'group': 'seo',
    },
    'ticket-types': {
        'title': 'Ticket types explained',
        'description': 'Ticket option comparison table',
        'group': 'seo',
    },
    'ticket-prices': {
        'title': 'Ticket pricing factors',
        'description': 'Pricing drivers and comparison table',
        'group': 'seo',
    },
    'trust-banner': {
        'title': 'Trust banner',
        'description': 'Guarantee highlights',
        'group': 'trust',
    },
    'closing-cta': {
        'title': 'Closing CTA',
        'description': 'Final browse call-to-action',
        'group': 'trust',
    },
    'newsletter': {
        'title': 'Newsletter',
        'description': 'Email subscribe CTA',
        'group': 'trust',
    },
    'seo-content': {
        'title': 'SEO Content',
        'description': 'Long-form copy and trust pills',
        'group': 'seo',
    },
    'upcoming-events': {
        'title': 'Upcoming fixtures',
        'description': 'Catalog event list for this team or hub',
        'group': 'discovery',
    },
    'browse-other-teams': {
        'title': 'Browse other teams',
        'description': 'Catalog team grid (excludes current team)',
        'group': 'discovery',
    },
    'no-membership': {
        'title': 'Confidence block',
        'description': 'Value props and venue sidecard',
        'group': 'trust',
    },
    'ticket-demand': {
        'title': 'Ticket demand',
        'description': 'Availability stats from catalog',
        'group': 'seo',
    },
    'home-tickets': {
        'title': 'Home tickets',
        'description': 'Home fixtures from catalog',
        'group': 'discovery',
    },
    'away-tickets': {
        'title': 'Away tickets',
        'description': 'Away fixtures from catalog',
        'group': 'discovery',
    },
    'ticket-guide': {
        'title': 'Fixture guide',
        'description': 'Suggested upcoming matches',
        'group': 'discovery',
    },
    'hospitality': {
        'title': 'Hospitality',
        'description': 'Premium packages and pricing',
        'group': 'seo',
    },
    'club-story': {
        'title': 'Club story',
        'description': 'Intro copy from catalog context',
        'group': 'seo',
    },
    'club-info': {
        'title': 'Club info',
        'description': 'Stadium, league, city from catalog',
        'group': 'seo',
    },
    'premier-league-grounds': {
        'title': 'Premier League grounds',
        'description': 'English stadium guide',
        'group': 'seo',
    },
    'european-grounds': {
        'title': 'European grounds',
        'description': 'Top European stadiums',
        'group': 'seo',
    },
    'world-cup-stadiums': {
        'title': 'World Cup stadiums',
        'description': '2026 host venues',
        'group': 'seo',
    },
    'arenas': {
        'title': 'Arenas',
        'description': 'Multi-purpose venues',
        'group': 'seo',
    },
    'seating-guide': {
        'title': 'Seating guide',
        'description': 'How seating works across venues',
        'group': 'seo',
    },
    'venue-checklist': {
        'title': 'Venue checklist',
        'description': 'What to check before you travel',
        'group': 'seo',
    },
    'international-fans': {
        'title': 'International fans',
        'description': 'Buying venue tickets from abroad',
        'group': 'seo',
    },
    'middle-east-gulf': {
        'title': 'Middle East & Gulf cities',
        'description': 'Abu Dhabi, Dubai, Doha',
        'group': 'seo',
    },
    'united-kingdom-cities': {
        'title': 'United Kingdom cities',
        'description': 'London, Manchester, Liverpool',
        'group': 'seo',
    },
    'germany-cities': {
        'title': 'Germany cities',
        'description': 'Bundesliga and tour destinations',
        'group': 'seo',
    },
    'france-spain-italy-cities': {
        'title': 'France, Spain & Italy cities',
        'description': 'Paris, Barcelona, Milan and more',
        'group': 'seo',
    },
    'europe-capitals': {
        'title': 'European capitals',
        'description': 'Dublin, Istanbul, Warsaw',
        'group': 'seo',
    },
    'what-you-can-find': {
        'title': 'What you can find',
        'description': 'City-by-city strengths and calendars',
        'group': 'seo',
    },
    'planning-a-trip': {
        'title': 'Planning a trip',
        'description': 'Build a city break around an event',
        'group': 'seo',
    },
    'how-to-browse': {
        'title': 'How to browse (legacy)',
        'description': 'Deprecated cities table — hidden after content refresh',
        'group': 'seo',
    },
    'european-football': {
        'title': 'European football & sport',
        'description': 'Country groups for European leagues',
        'group': 'seo',
    },
    'world-cup-beyond': {
        'title': 'World Cup 2026 & beyond',
        'description': 'United States and host destinations',
        'group': 'seo',
    },
    'entity-grid': {
        'title': 'Directory grid',
        'description': 'Catalog entities for this directory',
        'group': 'discovery',
    },
    'featured-fixtures': {
        'title': 'Featured fixtures',
        'description': 'Highlighted upcoming events',
        'group': 'discovery',
    },
    'upcoming-fixtures': {
        'title': 'Upcoming fixtures',
        'description': 'Upcoming events from catalog',
        'group': 'discovery',
    },
    'major-leagues': {
        'title': 'Categories / leagues',
        'description': 'Category cards or catalog competitions',
        'group': 'discovery',
    },
    'tournaments': {
        'title': 'Tournaments',
        'description': 'Competition accordion from catalog',
        'group': 'discovery',
    },
    'faqs-highlight': {
        'title': 'FAQ highlights',
        'description': 'Short FAQ cards',
        'group': 'trust',
    },
    'how-to-buy': {
        'title': 'How to buy',
        'description': 'Checkout steps',
        'group': 'trust',
    },
    'international-fans': {
        'title': 'International fans',
        'description': 'Travel and booking tips',
        'group': 'seo',
    },
    'related-pages': {
        'title': 'Related pages',
        'description': 'Cross-links to other hubs',
        'group': 'discovery',
    },
    'browse-teams': {
        'title': 'Browse by club',
        'description': 'Team grid for this competition (catalog)',
        'group': 'discovery',
    },
    'intro-marketplace': {
        'title': 'Marketplace intro',
        'description': 'How resale listings work for this league',
        'group': 'seo',
    },
    'ticket-prices-by-club': {
        'title': 'Prices by club',
        'description': 'Club-by-club pricing table',
        'group': 'seo',
    },
    'average-prices': {
        'title': 'Average ticket prices',
        'description': 'Typical price bands and factors',
        'group': 'seo',
    },
    'when-on-sale': {
        'title': 'When tickets go on sale',
        'description': 'Sale windows and release timing',
        'group': 'seo',
    },
    'sold-out-guide': {
        'title': 'Sold out guide',
        'description': 'What to do when primary sales end',
        'group': 'seo',
    },
    'standout-matches': {
        'title': 'Standout matches',
        'description': 'Derbies and marquee fixtures',
        'group': 'discovery',
    },
    'seat-guide': {
        'title': 'Seat guide',
        'description': 'Stands, views, and category tips',
        'group': 'seo',
    },
    'value-tips': {
        'title': 'Value tips',
        'description': 'How to get the best deal',
        'group': 'trust',
    },
    'international-buyers': {
        'title': 'International buyers',
        'description': 'Buying from abroad',
        'group': 'seo',
    },
    'season-overview': {
        'title': 'Season overview',
        'description': 'Format, fixtures, and context',
        'group': 'seo',
    },
    'previous-season': {
        'title': 'Previous season',
        'description': 'Last season recap',
        'group': 'seo',
    },
    'winners-table': {
        'title': 'Winners table',
        'description': 'Historical champions',
        'group': 'seo',
    },
    'faqs': {
        'title': 'FAQs',
        'description': 'Common buyer questions',
        'group': 'trust',
    },
    'data-source': {
        'title': 'Data source',
        'description': 'Pricing and stats attribution',
        'group': 'seo',
    },
    'related-competitions': {
        'title': 'Related competitions',
        'description': 'Links to other leagues and cups',
        'group': 'discovery',
    },
}

GROUP_LABELS: dict[str, str] = {
    'above-fold': 'Above the Fold',
    'discovery': 'Discovery',
    'trust': 'Trust & Conversion',
    'seo': 'SEO & Content',
    'other': 'Other sections',
}


@dataclass
class HomepageSectionRow:
    section: PageSection
    title: str
    description: str
    group: str
    item_count: int
    is_catalog: bool

    @property
    def label(self) -> str:
        extra = self.section.extra or {}
        key = extra.get('template_key') or self.section.key
        return SECTION_META.get(key, {}).get('title') or self.title


def _section_heading(section: PageSection) -> str:
    heading = (section.heading or '').strip()
    if heading:
        return heading
    extra = section.extra or {}
    return str(extra.get('heading') or extra.get('title') or '').strip()


def _meta_for(section: PageSection) -> dict[str, str]:
    extra = section.extra or {}
    lookup_key = str(extra.get('template_key') or section.key or '').strip()
    base = SECTION_META.get(lookup_key) or SECTION_META.get(section.key, {})
    heading = _section_heading(section)
    title = heading or base.get('title') or section.key.replace('-', ' ').title()
    subheading = (section.subheading or '').strip()
    body_preview = (section.body or '').strip()[:120]
    description = subheading or body_preview or base.get('description') or ''
    group = base.get('group') or 'other'
    return {'title': title, 'description': description, 'group': group}


def attach_homepage_section_rows(
    sections: Iterable[PageSection],
    catalog_section_ids: set[int],
) -> list[HomepageSectionRow]:
    rows: list[HomepageSectionRow] = []
    for section in sections:
        meta = _meta_for(section)
        rows.append(
            HomepageSectionRow(
                section=section,
                title=meta['title'],
                description=meta['description'],
                group=meta['group'],
                item_count=len(section.items.all()) if hasattr(section, 'items') else 0,
                is_catalog=section.pk in catalog_section_ids,
            )
        )
    return rows


def grouped_homepage_sections(rows: list[HomepageSectionRow]) -> list[dict[str, Any]]:
    """Sections sorted by sort_order, with group headers when the group changes."""
    ordered = sorted(rows, key=lambda row: (row.section.sort_order, row.section.pk))
    groups: list[dict[str, Any]] = []
    current_id: str | None = None
    bucket: list[HomepageSectionRow] = []

    def flush() -> None:
        nonlocal bucket, current_id
        if not bucket:
            return
        groups.append(
            {
                'id': current_id or 'other',
                'label': GROUP_LABELS.get(current_id or 'other', 'Sections'),
                'rows': bucket,
            }
        )
        bucket = []

    for row in ordered:
        if row.group != current_id:
            flush()
            current_id = row.group
        bucket.append(row)
    flush()
    return groups


def section_display_title(section: PageSection) -> str:
    return _meta_for(section)['title']
