"""Production copy for /cities why-us (Our Benefits) section."""

from __future__ import annotations

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_CITIES
from cms.preserve import is_cms_preserved
from cms.content.core import _card, _section
from cms.content.football_browse_copy import (
    LIVE_WHY_US_CARDS,
    LIVE_WHY_US_CTA,
    LIVE_WHY_US_HEADING,
    LIVE_WHY_US_INTRO,
    LIVE_WHY_US_SUBHEADING,
)
from cms.content.force import seed_force_enabled
from cms.cities_directory_images import cities_directory_public_url as _cities_img

CITY_WHY_US_SECTION_KEY = 'why-us'
CITY_WHY_US_SORT_ORDER = 120

CITY_WHY_US_BACKGROUND_IMAGE = _cities_img('sections/why-us.jpg')

CITY_WHY_US_CTA_HREF = '/register'


def _replace_benefit_items(section: PageSection, rows: list[tuple[str, str]]) -> None:
    SectionItem.objects.filter(section=section).delete()
    for index, (title, body) in enumerate(rows, start=1):
        _card(section, title, index * 10, body=body)


def seed_cities_benefits(page: SitePage | None = None) -> SitePage:
    """Upsert the why-us benefits section on the cities directory page."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_CITIES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_CITIES!r}')

    existing = PageSection.objects.filter(page=page, key=CITY_WHY_US_SECTION_KEY).first()
    preserved = is_cms_preserved((existing.extra if existing else None) or {})

    why = _section(
        page,
        CITY_WHY_US_SECTION_KEY,
        CITY_WHY_US_SORT_ORDER,
        heading=LIVE_WHY_US_HEADING,
        subheading=LIVE_WHY_US_SUBHEADING,
        body=LIVE_WHY_US_INTRO,
        background_image_url=CITY_WHY_US_BACKGROUND_IMAGE,
        cta_label=LIVE_WHY_US_CTA,
        cta_href=CITY_WHY_US_CTA_HREF,
        extra={
            'layout': 'benefits_grid',
            'source': 'cms',
            'bg_image': CITY_WHY_US_BACKGROUND_IMAGE,
        },
    )

    if seed_force_enabled() or not preserved:
        why.background_image_url = CITY_WHY_US_BACKGROUND_IMAGE
        why.heading = LIVE_WHY_US_HEADING
        why.subheading = LIVE_WHY_US_SUBHEADING
        why.body = LIVE_WHY_US_INTRO
        why.cta_label = LIVE_WHY_US_CTA
        why.cta_href = CITY_WHY_US_CTA_HREF
        merged = dict(why.extra or {})
        merged['layout'] = 'benefits_grid'
        merged['source'] = 'cms'
        merged['bg_image'] = CITY_WHY_US_BACKGROUND_IMAGE
        why.extra = merged
        why.save()

    should_replace_items = seed_force_enabled() or (
        not preserved
        and (not why.items.exists() or why.items.count() != len(LIVE_WHY_US_CARDS))
    )
    if should_replace_items:
        _replace_benefit_items(why, LIVE_WHY_US_CARDS)

    return page
