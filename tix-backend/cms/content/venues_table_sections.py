"""Production copy and tables for /venues seating guide and venue checklist sections."""

from __future__ import annotations

from cms.models import PageSection, SitePage
from cms.pages.kinds import DIRECTORY_VENUES
from cms.preserve import is_cms_preserved
from cms.content.core import _section
from cms.content.force import seed_force_enabled

VENUE_TABLE_SECTION_KEYS = (
    'seating-guide',
    'venue-checklist',
)

SEATING_GUIDE_BODY = (
    'Seating language changes from ground to ground, but the logic is consistent. Most venues price '
    'by proximity and sightline, with central seats at the top and the ends or upper tiers at the '
    'entry level. The table below maps the common tiers so you can read any venue\'s plan at a glance.'
)

SEATING_GUIDE_FOOTER = (
    'Positions and labels vary by venue, so always check the seating map on the listing before you commit.'
)

SEATING_GUIDE_ROWS = [
    (
        'Central lower / Category 1',
        'Along the halfway line, closest to the action',
        'Highest general seat',
        'The clearest view of the full pitch',
    ),
    (
        'Side seats / Category 2',
        'Off-centre along the sides',
        'Upper mid',
        'A strong view for a lower outlay',
    ),
    (
        'Corners / Category 3',
        'Between the sides and the ends',
        'Mid',
        'Value seats with a fair angle',
    ),
    (
        'Behind the goals / Category 4',
        'At the ends, often with home support',
        'Lower entry point',
        'Atmosphere at the lowest price',
    ),
    (
        'Hospitality',
        'Premium central areas with catering',
        'Highest overall',
        'A hosted day out',
    ),
]

SEATING_GUIDE_TABLE = {
    'columns': ['Seating Tier', 'Where It Sits', 'Relative Price', 'Best For'],
    'rows': [list(row) for row in SEATING_GUIDE_ROWS],
}

VENUE_CHECKLIST_BODY = (
    'Each ground runs its own entry rules, transport links and away allocation, and a few minutes '
    'of checking saves trouble on the day. The points below matter most when you are buying by venue:'
)

VENUE_CHECKLIST_ROWS = [
    (
        'Home or away section',
        'Many grounds separate supporters, so the section decides who you sit among',
    ),
    (
        'Delivery method',
        'Mobile transfer, physical post or box office collection each need different preparation',
    ),
    (
        'Transport and parking',
        'City-centre grounds often favour public transport over driving on matchday',
    ),
    (
        'Bag and entry policy',
        'Bag limits and turnstile checks differ, and tight security slows entry at big fixtures',
    ),
    (
        'Kick-off time',
        'Broadcast selections move start times, so confirm before you finalise travel',
    ),
]

VENUE_CHECKLIST_TABLE = {
    'columns': ['What to Check', 'Why It Matters'],
    'rows': [[title, body] for title, body in VENUE_CHECKLIST_ROWS],
}

VENUES_TABLE_SECTIONS: list[dict] = [
    {
        'key': 'seating-guide',
        'sort_order': 70,
        'heading': 'How Seating Works Across Venues',
        'subheading': 'Seating guide',
        'body': SEATING_GUIDE_BODY,
        'extra': {
            'source': 'cms',
            'layout': 'venue_table',
            'table': SEATING_GUIDE_TABLE,
            'footer': SEATING_GUIDE_FOOTER,
        },
    },
    {
        'key': 'venue-checklist',
        'sort_order': 80,
        'heading': 'What to Check for Your Chosen Venue',
        'subheading': 'Before you buy',
        'body': VENUE_CHECKLIST_BODY,
        'extra': {
            'source': 'cms',
            'layout': 'two_column_table',
            'table': VENUE_CHECKLIST_TABLE,
        },
    },
]


def _apply_table_section(page: SitePage, spec: dict) -> PageSection:
    key = spec['key']
    existing = PageSection.objects.filter(page=page, key=key).first()
    preserved = is_cms_preserved((existing.extra if existing else None) or {})

    section = _section(
        page,
        key,
        int(spec['sort_order']),
        heading=str(spec.get('heading') or ''),
        subheading=str(spec.get('subheading') or ''),
        body=str(spec.get('body') or ''),
        extra=dict(spec.get('extra') or {'source': 'cms'}),
    )

    if preserved and not seed_force_enabled():
        return section

    merged = dict(section.extra or {})
    merged.update(spec.get('extra') or {})
    merged['source'] = 'cms'
    section.extra = merged
    section.heading = str(spec.get('heading') or '')
    section.subheading = str(spec.get('subheading') or '')
    section.body = str(spec.get('body') or '')
    section.sort_order = int(spec['sort_order'])
    section.save(
        update_fields=['heading', 'subheading', 'body', 'extra', 'sort_order', 'updated_at']
    )
    return section


def seed_venues_table_sections(page: SitePage | None = None) -> SitePage:
    """Upsert seating-guide and venue-checklist table sections on the /venues CMS page."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_VENUES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_VENUES!r}')

    for spec in VENUES_TABLE_SECTIONS:
        _apply_table_section(page, spec)

    return page
