"""Production copy for /countries buying-tips section."""

from __future__ import annotations

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_COUNTRIES
from cms.preserve import is_cms_preserved
from cms.content.core import _card, _section
from cms.content.force import seed_force_enabled

COUNTRY_BUYING_TIPS_KEY = 'buying-tips'

COUNTRY_BUYING_TIPS_BULLETS = [
    (
        'Favour mobile and e-ticket listings when travelling, since they do not depend on a postal '
        'address that lines up with your trip.'
    ),
    (
        'Check the local kick-off or start time against your flights, because broadcast selections '
        'can move an event by hours.'
    ),
    (
        'Plan the surrounding days, as browsing by city helps you build the visit around the '
        'fixture rather than the other way round.'
    ),
    (
        'Watch listings across the cycle, since prices in a market can climb once a marquee '
        'fixture or a title decider is confirmed.'
    ),
    (
        'Read the entry and bag policy for the venue, because rules differ by country and tight '
        'security slows entry at big events.'
    ),
]


def _replace_tip_items(section: PageSection, bullets: list[str]) -> None:
    SectionItem.objects.filter(section=section).delete()
    for index, body in enumerate(bullets, start=1):
        _card(section, '', index * 10, body=body)


def seed_countries_buying_tips(page: SitePage | None = None) -> SitePage:
    """Upsert buying-tips on the countries directory page."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_COUNTRIES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_COUNTRIES!r}')

    tips_existing = PageSection.objects.filter(page=page, key=COUNTRY_BUYING_TIPS_KEY).first()
    tips_preserved = is_cms_preserved((tips_existing.extra if tips_existing else None) or {})

    tips = _section(
        page,
        COUNTRY_BUYING_TIPS_KEY,
        90,
        heading='Tips for Buying Tickets Abroad',
        subheading='Smart buying',
        body='',
        extra={
            'source': 'cms',
            'heading_tag': 'h2',
            'bullets': list(COUNTRY_BUYING_TIPS_BULLETS),
        },
    )

    if seed_force_enabled() or (not tips_preserved and not tips.items.exists()):
        _replace_tip_items(tips, COUNTRY_BUYING_TIPS_BULLETS)

    return page
