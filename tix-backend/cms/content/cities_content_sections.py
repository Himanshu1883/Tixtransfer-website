"""Prose sections on /cities after the regional feature blocks (what-you-can-find, planning-a-trip)."""

from __future__ import annotations

from cms.models import PageSection, SitePage
from cms.pages.kinds import DIRECTORY_CITIES
from cms.preserve import is_cms_preserved
from cms.content.core import _section
from cms.content.force import seed_force_enabled

CITY_CONTENT_SECTION_KEYS = (
    'what-you-can-find',
    'planning-a-trip',
)

WHAT_YOU_CAN_FIND_BODY = (
    'Each city leans towards its own strengths. Football cities such as Manchester, Munich and Madrid '
    'fill their weekends with league matchdays, while London, Paris and Berlin double as arena capitals '
    'for touring artists. The football tickets calendar runs alongside the city pages for anyone '
    'chasing a specific league or club.\n\n'
    'The Gulf brings a different mix. Abu Dhabi anchors the region\'s motorsport and combat calendar '
    'and hosts major arena tours, while Dubai and Doha add concerts and headline sport. For music-led '
    'trips, the concert tickets catalogue pairs naturally with a city break built around a show.'
)

PLANNING_A_TRIP_BODY = (
    'Starting from the city works well when the destination matters as much as the event. Pick where '
    'you want to go, see what is on across your dates and match a fixture or a show to the trip '
    'rather than the other way round. It suits fans travelling in for a one-off as much as locals '
    'planning a night out.\n\n'
    'Venues shape the plan too. Once you have a city in mind, browsing by ground through venue tickets '
    'helps you line up the exact stadium or arena and the events it hosts, so travel and timing fall '
    'into place around a single destination.'
)

CITIES_CONTENT_SECTIONS: list[dict] = [
    {
        'key': 'what-you-can-find',
        'sort_order': 55,
        'heading': 'What You Can Find City by City',
        'subheading': 'City by city',
        'body': WHAT_YOU_CAN_FIND_BODY,
        'extra': {
            'source': 'cms',
            'body_links': [
                {'label': 'football tickets', 'href': '/football-tickets'},
                {'label': 'concert tickets', 'href': '/music-show-tickets'},
            ],
        },
    },
    {
        'key': 'planning-a-trip',
        'sort_order': 56,
        'heading': 'Planning a Trip Around a City',
        'subheading': 'Planning',
        'body': PLANNING_A_TRIP_BODY,
        'extra': {
            'source': 'cms',
            'body_links': [
                {'label': 'venue tickets', 'href': '/venues'},
            ],
        },
    },
]


def _hide_how_to_browse(page: SitePage) -> None:
    section = PageSection.objects.filter(page=page, key='how-to-browse').first()
    if section is None:
        return
    if section.is_visible:
        section.is_visible = False
        section.save(update_fields=['is_visible', 'updated_at'])


def _upsert_content_section(page: SitePage, spec: dict) -> PageSection:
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

    if section and not section.is_visible:
        section.is_visible = True
        section.save(update_fields=['is_visible', 'updated_at'])

    if preserved and not seed_force_enabled():
        return section

    section.heading = str(spec.get('heading') or '')
    section.subheading = str(spec.get('subheading') or '')
    section.body = str(spec.get('body') or '')
    if section.sort_order != int(spec['sort_order']):
        section.sort_order = int(spec['sort_order'])
    merged = dict(section.extra or {})
    merged.update(dict(spec.get('extra') or {}))
    merged['source'] = merged.get('source') or 'cms'
    section.extra = merged
    section.save(
        update_fields=['heading', 'subheading', 'body', 'sort_order', 'extra', 'updated_at'],
    )
    return section


def seed_cities_content_sections(page: SitePage | None = None) -> SitePage:
    """Upsert prose sections after europe-capitals and hide the legacy how-to-browse table."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_CITIES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_CITIES!r}')

    _hide_how_to_browse(page)

    for spec in CITIES_CONTENT_SECTIONS:
        _upsert_content_section(page, spec)

    return page
