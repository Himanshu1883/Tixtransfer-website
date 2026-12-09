"""Production copy and step items for /cities how-to-buy section."""

from __future__ import annotations

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_CITIES
from cms.preserve import is_cms_preserved
from cms.content.core import _card, _section
from cms.content.force import seed_force_enabled

CITY_STEPS_SECTION_KEYS = ('how-to-buy',)

HOW_TO_BUY_FOOTER = (
    '1BoxOffice is a verified resale marketplace established in 2006, backed by a 150% '
    'money-back guarantee and vetted sellers, so every city purchase is protected from '
    'search to entry.'
)

HOW_TO_BUY_STEPS: list[dict] = [
    {
        'title': 'Pick your city',
        'body': (
            'Open the city page for your destination on 1BoxOffice to see the events listed '
            'there. Each event shows the venue, date and available listings before you commit.'
        ),
        'sort_order': 10,
    },
    {
        'title': 'Create or log in to your account',
        'body': (
            'Register at 1BoxOffice register if you are buying for the first time. Existing '
            'customers log in directly. An account is required to complete checkout and receive '
            'your tickets.'
        ),
        'sort_order': 20,
        'href': '/register',
        'extra': {'link_label': 'register'},
    },
    {
        'title': 'Choose your event',
        'body': (
            'Select the fixture or show you want and open it to compare listings. Filter by '
            'category, area and price to match what you need.'
        ),
        'sort_order': 30,
    },
    {
        'title': 'Review before checkout',
        'body': (
            'Confirm the event, venue and date, check the delivery method and verify the start '
            'time against your travel plans. Cross-city trips need extra time to plan.'
        ),
        'sort_order': 40,
    },
    {
        'title': 'Compare before you settle',
        'body': (
            'Weigh a few listings against one another rather than taking the first result. A '
            'small step between areas can buy a much better view.'
        ),
        'sort_order': 50,
    },
    {
        'title': 'Add to your basket',
        'body': (
            'Confirm the ticket type and quantity, then add your choice to the basket ready for '
            'checkout.'
        ),
        'sort_order': 60,
    },
    {
        'title': 'Complete payment',
        'body': (
            'All major credit and debit cards are accepted. The 150% money-back guarantee applies '
            'automatically to every order if the ticket fails to grant entry.'
        ),
        'sort_order': 70,
    },
    {
        'title': 'Track your order',
        'body': (
            'Follow delivery status and manage your booking through track order. Digital tickets '
            'arrive ahead of the event.'
        ),
        'sort_order': 80,
        'href': '/track-order',
        'extra': {'link_label': 'track order'},
    },
]

HOW_TO_BUY_SPEC = {
    'key': 'how-to-buy',
    'sort_order': 80,
    'heading': 'How to Buy City Event Tickets on 1BoxOffice',
    'subheading': 'How to buy',
    'body': '',
    'extra': {
        'source': 'cms',
        'layout': 'steps',
        'footer': HOW_TO_BUY_FOOTER,
    },
    'items': HOW_TO_BUY_STEPS,
}


def _replace_step_items(section: PageSection, items: list[dict]) -> None:
    SectionItem.objects.filter(section=section).delete()
    for row in items:
        sort_order = int(row.get('sort_order') or 0) or 10
        extra = dict(row.get('extra') or {})
        extra.setdefault('step', sort_order // 10)
        _card(
            section,
            str(row.get('title') or ''),
            sort_order,
            body=str(row.get('body') or ''),
            href=str(row.get('href') or ''),
            extra=extra,
        )


def seed_cities_steps_section(page: SitePage | None = None) -> SitePage:
    """Upsert how-to-buy steps on the /cities CMS page."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_CITIES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_CITIES!r}')

    spec = HOW_TO_BUY_SPEC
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
        extra=dict(spec.get('extra') or {'source': 'cms', 'layout': 'steps'}),
    )

    if preserved and not seed_force_enabled():
        return page

    merged = dict(section.extra or {})
    merged.update(spec.get('extra') or {})
    merged['source'] = 'cms'
    merged['layout'] = 'steps'
    section.extra = merged
    section.heading = str(spec.get('heading') or '')
    section.subheading = str(spec.get('subheading') or '')
    section.body = str(spec.get('body') or '')
    section.sort_order = int(spec['sort_order'])
    section.save(
        update_fields=['heading', 'subheading', 'body', 'extra', 'sort_order', 'updated_at']
    )

    items: list[dict] = list(spec.get('items') or [])
    if items and (seed_force_enabled() or not preserved):
        _replace_step_items(section, items)

    return page
