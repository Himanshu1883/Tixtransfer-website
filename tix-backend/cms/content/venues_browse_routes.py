"""Production copy for /venues browse-routes (Related Pages) section."""

from __future__ import annotations

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_VENUES
from cms.preserve import is_cms_preserved
from cms.content.core import _card, _section
from cms.content.force import seed_force_enabled

VENUE_BROWSE_ROUTES_SECTION_KEY = 'browse-routes'
VENUE_BROWSE_ROUTES_SORT_ORDER = 130
VENUE_BROWSE_ROUTES_SUBHEADING = 'Explore more'
VENUE_BROWSE_ROUTES_HEADING = 'Related Pages'

VENUE_BROWSE_ROUTES_ITEMS: list[tuple[str, str, str]] = [
    ('Sports tickets', 'Browse the full sporting calendar.', '/sports-tickets'),
    ('Event tickets by city', 'Plan a trip around a destination.', '/cities'),
]


def _replace_browse_route_items(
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
            extra={'cta_label': 'Explore'},
        )


def seed_venues_browse_routes(page: SitePage | None = None) -> SitePage:
    """Upsert browse-routes (Related Pages) on the venues directory page."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_VENUES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_VENUES!r}')

    existing = PageSection.objects.filter(page=page, key=VENUE_BROWSE_ROUTES_SECTION_KEY).first()
    preserved = is_cms_preserved((existing.extra if existing else None) or {})

    related = _section(
        page,
        VENUE_BROWSE_ROUTES_SECTION_KEY,
        VENUE_BROWSE_ROUTES_SORT_ORDER,
        heading=VENUE_BROWSE_ROUTES_HEADING,
        subheading=VENUE_BROWSE_ROUTES_SUBHEADING,
        body='',
        extra={'source': 'cms'},
    )

    if seed_force_enabled() or not preserved:
        related.heading = VENUE_BROWSE_ROUTES_HEADING
        related.subheading = VENUE_BROWSE_ROUTES_SUBHEADING
        related.save(update_fields=['heading', 'subheading', 'updated_at'])

    should_replace_items = seed_force_enabled() or (
        not preserved
        and (
            not related.items.exists()
            or related.items.count() != len(VENUE_BROWSE_ROUTES_ITEMS)
        )
    )
    if should_replace_items:
        _replace_browse_route_items(related, VENUE_BROWSE_ROUTES_ITEMS)

    return page
