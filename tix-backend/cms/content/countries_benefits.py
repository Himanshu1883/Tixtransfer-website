"""Production copy for /countries why-us (Our Benefits) section."""

from __future__ import annotations

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_COUNTRIES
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
from cms.countries_directory_images import countries_directory_public_url as _countries_img

COUNTRY_WHY_US_SECTION_KEY = 'why-us'
COUNTRY_WHY_US_SORT_ORDER = 120

COUNTRY_WHY_US_BACKGROUND_IMAGE = _countries_img('sections/why-us.jpg')

COUNTRY_WHY_US_CTA_HREF = '/register'


def _replace_benefit_items(section: PageSection, rows: list[tuple[str, str]]) -> None:
    SectionItem.objects.filter(section=section).delete()
    for index, (title, body) in enumerate(rows, start=1):
        _card(section, title, index * 10, body=body)


def seed_countries_benefits(page: SitePage | None = None) -> SitePage:
    """Upsert the why-us benefits section on the countries directory page."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_COUNTRIES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_COUNTRIES!r}')

    existing = PageSection.objects.filter(page=page, key=COUNTRY_WHY_US_SECTION_KEY).first()
    preserved = is_cms_preserved((existing.extra if existing else None) or {})

    why = _section(
        page,
        COUNTRY_WHY_US_SECTION_KEY,
        COUNTRY_WHY_US_SORT_ORDER,
        heading=LIVE_WHY_US_HEADING,
        subheading=LIVE_WHY_US_SUBHEADING,
        body=LIVE_WHY_US_INTRO,
        background_image_url=COUNTRY_WHY_US_BACKGROUND_IMAGE,
        cta_label=LIVE_WHY_US_CTA,
        cta_href=COUNTRY_WHY_US_CTA_HREF,
        extra={
            'layout': 'benefits_grid',
            'source': 'cms',
            'bg_image': COUNTRY_WHY_US_BACKGROUND_IMAGE,
        },
    )

    if seed_force_enabled() or not preserved:
        why.background_image_url = COUNTRY_WHY_US_BACKGROUND_IMAGE
        why.heading = LIVE_WHY_US_HEADING
        why.subheading = LIVE_WHY_US_SUBHEADING
        why.body = LIVE_WHY_US_INTRO
        why.cta_label = LIVE_WHY_US_CTA
        why.cta_href = COUNTRY_WHY_US_CTA_HREF
        merged = dict(why.extra or {})
        merged['layout'] = 'benefits_grid'
        merged['source'] = 'cms'
        merged['bg_image'] = COUNTRY_WHY_US_BACKGROUND_IMAGE
        why.extra = merged
        why.save()

    should_replace_items = seed_force_enabled() or (
        not preserved
        and (not why.items.exists() or why.items.count() != len(LIVE_WHY_US_CARDS))
    )
    if should_replace_items:
        _replace_benefit_items(why, LIVE_WHY_US_CARDS)

    return page
