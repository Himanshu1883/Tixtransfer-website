"""Production copy and table for /countries destination-offers section."""

from __future__ import annotations

from cms.models import SitePage
from cms.pages.kinds import DIRECTORY_COUNTRIES
from cms.preserve import is_cms_preserved
from cms.content.core import _section
from cms.content.force import seed_force_enabled

COUNTRY_TABLE_SECTION_KEYS = ('destination-offers',)

DESTINATION_OFFERS_BODY = (
    'Every market has its headline draw, and the calendar peaks at different points across the year. '
    'The table below is a quick reference for what pulls fans to each country, so you can match a '
    'trip to the event that matters to you.'
)

DESTINATION_OFFERS_FOOTER = (
    'Calendars and fixtures shift by season, so always check the event date on the listing before '
    'you plan travel.'
)

DESTINATION_OFFERS_ROWS = [
    (
        'United Kingdom',
        'Premier League, live music, major finals',
        'London, Liverpool, Manchester',
    ),
    (
        'Spain',
        'La Liga and the biggest domestic fixtures',
        'Madrid, Barcelona, Seville',
    ),
    (
        'Germany',
        "Bundesliga in front of some of Europe's largest crowds",
        'Munich, Dortmund, Frankfurt',
    ),
    (
        'Italy',
        'Serie A at historic grounds',
        'Milan, Turin, Naples',
    ),
    (
        'France',
        'Ligue 1, rugby and grand-slam tennis',
        'Paris, Marseille, Nice',
    ),
    (
        'United Arab Emirates',
        'Abu Dhabi Grand Prix, cricket, comedy and concerts',
        'Dubai, Abu Dhabi',
    ),
    (
        'Qatar',
        'Football and motorsport at 2022 World Cup venues',
        'Doha, Lusail',
    ),
]

DESTINATION_OFFERS_TABLE = {
    'columns': ['Country', 'Headline Draws', 'Notable Grounds and Cities'],
    'rows': [list(row) for row in DESTINATION_OFFERS_ROWS],
}

DESTINATION_OFFERS_SPEC = {
    'key': 'destination-offers',
    'sort_order': 52,
    'heading': 'What Each Destination Offers',
    'subheading': 'Destinations',
    'body': DESTINATION_OFFERS_BODY,
    'extra': {
        'source': 'cms',
        'layout': 'two_column_table',
        'table': DESTINATION_OFFERS_TABLE,
        'footer': DESTINATION_OFFERS_FOOTER,
    },
}


def _apply_table_section(page: SitePage, spec: dict) -> None:
    key = spec['key']
    existing = page.sections.filter(key=key).first()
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
        return

    merged = dict(section.extra or {})
    merged.update(spec.get('extra') or {})
    merged['source'] = 'cms'
    section.extra = merged
    section.heading = str(spec.get('heading') or '')
    section.subheading = str(spec.get('subheading') or '')
    section.body = str(spec.get('body') or '')
    section.sort_order = int(spec['sort_order'])
    if not section.is_visible:
        section.is_visible = True
    section.save(
        update_fields=[
            'heading',
            'subheading',
            'body',
            'extra',
            'sort_order',
            'is_visible',
            'updated_at',
        ]
    )


def seed_countries_table_section(page: SitePage | None = None) -> SitePage:
    """Upsert destination-offers table on the /countries CMS page."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_COUNTRIES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_COUNTRIES!r}')

    _apply_table_section(page, DESTINATION_OFFERS_SPEC)
    return page
