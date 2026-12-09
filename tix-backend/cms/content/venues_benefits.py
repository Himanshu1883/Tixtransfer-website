"""Production copy for /venues why-us (Our Benefits) section."""

from __future__ import annotations

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_VENUES
from cms.preserve import is_cms_preserved
from cms.content.core import _card, _section
from cms.content.force import seed_force_enabled
from cms.content.place_directories import WHY_US_ROWS
from cms.venues_directory_images import venues_directory_public_url as _venues_img

VENUE_WHY_US_SECTION_KEY = 'why-us'
VENUE_WHY_US_SORT_ORDER = 120

VENUE_WHY_US_BACKGROUND_IMAGE = _venues_img('sections/why-us.jpg')

VENUE_WHY_US_HEADING = 'Why Fans Choose 1BoxOffice for Football Tickets'
VENUE_WHY_US_SUBHEADING = 'Our Benefits'
VENUE_WHY_US_CTA_LABEL = 'Join Now'
VENUE_WHY_US_CTA_HREF = '/register'


def _replace_benefit_items(section: PageSection, rows: list[tuple[str, str]]) -> None:
    SectionItem.objects.filter(section=section).delete()
    for index, (title, body) in enumerate(rows, start=1):
        _card(section, title, index * 10, body=body)


def seed_venues_benefits(page: SitePage | None = None) -> SitePage:
    """Upsert the why-us benefits section on the venues directory page."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_VENUES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_VENUES!r}')

    existing = PageSection.objects.filter(page=page, key=VENUE_WHY_US_SECTION_KEY).first()
    preserved = is_cms_preserved((existing.extra if existing else None) or {})

    why = _section(
        page,
        VENUE_WHY_US_SECTION_KEY,
        VENUE_WHY_US_SORT_ORDER,
        heading=VENUE_WHY_US_HEADING,
        subheading=VENUE_WHY_US_SUBHEADING,
        background_image_url=VENUE_WHY_US_BACKGROUND_IMAGE,
        cta_label=VENUE_WHY_US_CTA_LABEL,
        cta_href=VENUE_WHY_US_CTA_HREF,
        extra={
            'layout': 'benefits_grid',
            'source': 'cms',
            'bg_image': VENUE_WHY_US_BACKGROUND_IMAGE,
        },
    )

    if seed_force_enabled() or not preserved:
        why.background_image_url = VENUE_WHY_US_BACKGROUND_IMAGE
        why.heading = VENUE_WHY_US_HEADING
        why.subheading = VENUE_WHY_US_SUBHEADING
        why.cta_label = VENUE_WHY_US_CTA_LABEL
        why.cta_href = VENUE_WHY_US_CTA_HREF
        merged = dict(why.extra or {})
        merged['layout'] = 'benefits_grid'
        merged['source'] = 'cms'
        merged['bg_image'] = VENUE_WHY_US_BACKGROUND_IMAGE
        why.extra = merged
        why.save()

    should_replace_items = seed_force_enabled() or (
        not preserved
        and (not why.items.exists() or why.items.count() != len(WHY_US_ROWS))
    )
    if should_replace_items:
        _replace_benefit_items(why, WHY_US_ROWS)

    return page
