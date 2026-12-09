"""Production copy for /cities related-pages section."""

from __future__ import annotations

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_CITIES
from cms.preserve import is_cms_preserved
from cms.content.core import _card, _section
from cms.content.force import seed_force_enabled

CITY_RELATED_PAGES_SECTION_KEY = 'related-pages'
CITY_RELATED_PAGES_SORT_ORDER = 130
CITY_RELATED_PAGES_SUBHEADING = 'Explore more'
CITY_RELATED_PAGES_HEADING = 'Related Pages'

CITY_RELATED_PAGES_ITEMS: list[tuple[str, str, str]] = [
    (
        'Sports tickets',
        'Browse by sport rather than by city.',
        '/sports-tickets',
    ),
    (
        'Music and show tickets',
        'Concerts and live shows across the calendar.',
        '/music-show-tickets',
    ),
]


def _replace_related_items(
    section: PageSection,
    rows: list[tuple[str, str, str]],
) -> None:
    SectionItem.objects.filter(section=section).delete()
    for index, (title, body, href) in enumerate(rows, start=1):
        _card(
            section,
            title,
            index * 10,
            body=body,
            href=href,
            extra={'cta_label': 'Explore', 'cta_href': href},
        )


def seed_cities_related_pages(page: SitePage | None = None) -> SitePage:
    """Upsert related-pages on the cities directory page."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_CITIES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_CITIES!r}')

    existing = PageSection.objects.filter(page=page, key=CITY_RELATED_PAGES_SECTION_KEY).first()
    preserved = is_cms_preserved((existing.extra if existing else None) or {})

    related = _section(
        page,
        CITY_RELATED_PAGES_SECTION_KEY,
        CITY_RELATED_PAGES_SORT_ORDER,
        heading=CITY_RELATED_PAGES_HEADING,
        subheading=CITY_RELATED_PAGES_SUBHEADING,
        body='',
        extra={'source': 'cms', 'layout': 'related_pages'},
    )

    if seed_force_enabled() or not preserved:
        related.heading = CITY_RELATED_PAGES_HEADING
        related.subheading = CITY_RELATED_PAGES_SUBHEADING
        merged = dict(related.extra or {})
        merged['source'] = 'cms'
        merged['layout'] = 'related_pages'
        related.extra = merged
        related.save()

    should_replace_items = seed_force_enabled() or (
        not preserved
        and (
            not related.items.exists()
            or related.items.count() != len(CITY_RELATED_PAGES_ITEMS)
        )
    )
    if should_replace_items:
        _replace_related_items(related, CITY_RELATED_PAGES_ITEMS)

    return page
