"""Production copy for /cities buying-tips section."""

from __future__ import annotations

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_CITIES
from cms.preserve import is_cms_preserved
from cms.content.core import _card, _section
from cms.content.force import seed_force_enabled

CITY_BUYING_TIPS_KEY = 'buying-tips'

CITY_BUYING_TIPS_BULLETS = [
    (
        'Start from the city when the destination matters, so you can match an event to a trip '
        'you already want to take.'
    ),
    (
        'Check several dates in one city, since a football weekend and an arena show can fall '
        'within days of each other.'
    ),
    (
        'Favour mobile and e-ticket listings for travel, because they do not depend on a postal '
        'address abroad.'
    ),
    (
        'Plan transport around the venue once your city is set, especially for grounds outside '
        'the centre.'
    ),
    (
        'Buy from listings with clear detail and delivery notes to avoid last-minute uncertainty '
        'on entry.'
    ),
]


def _replace_tip_items(section: PageSection, bullets: list[str]) -> None:
    SectionItem.objects.filter(section=section).delete()
    for index, body in enumerate(bullets, start=1):
        _card(section, '', index * 10, body=body)


def seed_cities_buying_tips(page: SitePage | None = None) -> SitePage:
    """Upsert buying-tips on the cities directory page."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_CITIES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_CITIES!r}')

    tips_key = CITY_BUYING_TIPS_KEY
    tips_existing = PageSection.objects.filter(page=page, key=tips_key).first()
    tips_preserved = is_cms_preserved((tips_existing.extra if tips_existing else None) or {})

    tips = _section(
        page,
        tips_key,
        90,
        heading='Tips for Buying Tickets by City',
        subheading='Smart buying',
        body='',
        extra={
            'source': 'cms',
            'heading_tag': 'h2',
            'bullets': list(CITY_BUYING_TIPS_BULLETS),
        },
    )

    if seed_force_enabled() or (not tips_preserved and not tips.items.exists()):
        _replace_tip_items(tips, CITY_BUYING_TIPS_BULLETS)

    return page
