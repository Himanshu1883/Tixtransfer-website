"""Prose sections on /countries (why-buy-by-country, international-fans)."""

from __future__ import annotations

from cms.models import SitePage
from cms.pages.kinds import DIRECTORY_COUNTRIES
from cms.preserve import is_cms_preserved
from cms.content.core import _section
from cms.content.force import seed_force_enabled

COUNTRY_CONTENT_SECTION_KEYS = (
    'why-buy-by-country',
    'international-fans',
)

WHY_BUY_BY_COUNTRY_BODY = (
    'Buying by destination changes how you plan. Instead of chasing a single fixture, you see '
    'everything on around your dates in one market, which helps when a trip is built around a city '
    'break or a business visit rather than one match. It also makes a resale marketplace the '
    'practical route in, since the biggest events in a country often sell through their own channels '
    'long before you arrive.\n\n'
    'For fans in the Middle East, the appeal runs both ways. You can plan a European football trip '
    'from home, or find the live sport, comedy and music staged across the UAE and Qatar without '
    'leaving the region. A single account covers both.'
)

INTERNATIONAL_FANS_BODY = (
    'Travelling in for an event abroad adds moving parts, and delivery is the one to plan around '
    'first. Mobile and e-ticket listings suit international buyers best because they do not rely on a '
    'postal address, while physical tickets need a dispatch window that lines up with your arrival. '
    'Each country page shows what is on around your dates, so a single event can anchor a full trip.\n\n'
    'To narrow the plan further, browsing event tickets by city or by venue shows exactly where an '
    'event sits within a country, which helps when you are choosing a base and building the travel '
    'around it.'
)

COUNTRIES_CONTENT_SECTIONS: list[dict] = [
    {
        'key': 'why-buy-by-country',
        'sort_order': 55,
        'heading': 'Why Buy Tickets by Country',
        'subheading': 'Buying by destination',
        'body': WHY_BUY_BY_COUNTRY_BODY,
        'extra': {'source': 'cms'},
    },
    {
        'key': 'international-fans',
        'sort_order': 56,
        'heading': 'Tickets by Country for International Fans',
        'subheading': 'International fans',
        'body': INTERNATIONAL_FANS_BODY,
        'extra': {
            'source': 'cms',
            'body_links': [
                {'label': 'event tickets by city', 'href': '/cities'},
                {'label': 'by venue', 'href': '/venues'},
            ],
        },
    },
]


def _upsert_content_section(page: SitePage, spec: dict) -> None:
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

    if section and not section.is_visible:
        section.is_visible = True
        section.save(update_fields=['is_visible', 'updated_at'])

    if preserved and not seed_force_enabled():
        return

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


def seed_countries_content_sections(page: SitePage | None = None) -> SitePage:
    """Upsert why-buy-by-country and international-fans on the countries directory page."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_COUNTRIES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_COUNTRIES!r}')

    for spec in COUNTRIES_CONTENT_SECTIONS:
        _upsert_content_section(page, spec)

    return page
