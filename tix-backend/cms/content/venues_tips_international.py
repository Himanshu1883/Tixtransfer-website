"""Production copy for /venues buying-tips and international-fans sections."""

from __future__ import annotations

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_VENUES
from cms.preserve import is_cms_preserved
from cms.content.core import _card, _section
from cms.content.force import seed_force_enabled
from cms.venues_directory_images import venues_directory_public_url as _venues_img

INTERNATIONAL_FANS_IMAGE = _venues_img('sections/international-fans.jpg')

VENUE_TIPS_INTERNATIONAL_KEYS = ('buying-tips', 'international-fans')

VENUE_BUYING_TIPS_BULLETS = [
    (
        "Learn the ground's layout first, since knowing which stand holds the home end "
        'helps you pick the atmosphere you want.'
    ),
    (
        'Weigh the ends against the sides, as seats behind the goals often carry the noise '
        'at a lower price than the halfway line.'
    ),
    (
        'Check transport before you buy, because a well-connected ground makes a late kick-off '
        'far easier to get home from.'
    ),
    (
        'Watch the listings across the cycle, as prices for a venue can move sharply once a '
        'marquee visitor is confirmed.'
    ),
    (
        'Read the delivery note in full, since some grounds rely on mobile transfer that only '
        'lands close to the event.'
    ),
]

INTERNATIONAL_FANS_BODY = (
    'Planning a trip around a stadium adds moving parts, and delivery is the one to sort first. '
    'Mobile and e-ticket listings suit international buyers best because they do not depend on a '
    'postal address, while physical tickets need a dispatch window that lines up with your arrival. '
    'If a specific ground is drawing you in, its venue page shows the events it stages so you can '
    'build the trip around the right date.'
)

INTERNATIONAL_FANS_BODY_SECONDARY = (
    'Country makes a useful starting point too. To plan a longer visit, browsing tickets by country '
    'shows what is on around a chosen venue, so a single fixture can anchor a full trip.'
)

INTERNATIONAL_FANS_BODY_LINKS = [
    {'label': 'browsing tickets by country', 'href': '/countries'},
]


def _replace_tip_items(section: PageSection, bullets: list[str]) -> None:
    SectionItem.objects.filter(section=section).delete()
    for index, body in enumerate(bullets, start=1):
        _card(section, '', index * 10, body=body)


def seed_venues_tips_international(page: SitePage | None = None) -> SitePage:
    """Upsert buying-tips and international-fans on the venues directory page."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_VENUES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_VENUES!r}')

    tips_key = 'buying-tips'
    tips_existing = PageSection.objects.filter(page=page, key=tips_key).first()
    tips_preserved = is_cms_preserved((tips_existing.extra if tips_existing else None) or {})

    tips = _section(
        page,
        tips_key,
        100,
        heading='Tips for Buying by Venue',
        subheading='Smart buying',
        body='',
        extra={
            'source': 'cms',
            'heading_tag': 'h2',
            'heading_highlight': 'Venue',
            'bullets': list(VENUE_BUYING_TIPS_BULLETS),
        },
    )

    if seed_force_enabled() or (not tips_preserved and not tips.items.exists()):
        _replace_tip_items(tips, VENUE_BUYING_TIPS_BULLETS)

    intl_key = 'international-fans'
    intl_existing = PageSection.objects.filter(page=page, key=intl_key).first()
    intl_preserved = is_cms_preserved((intl_existing.extra if intl_existing else None) or {})

    intl = _section(
        page,
        intl_key,
        105,
        heading='Venue Tickets for International Fans',
        subheading='Travel',
        body=INTERNATIONAL_FANS_BODY,
        cta_label='',
        cta_href='',
        background_image_url=INTERNATIONAL_FANS_IMAGE,
        extra={
            'source': 'cms',
            'heading_tag': 'h2',
            'layout': 'sticky_sidebar',
            'body_secondary': INTERNATIONAL_FANS_BODY_SECONDARY,
            'body_links': INTERNATIONAL_FANS_BODY_LINKS,
            'image_badge': 'Plan your trip',
            'image_alt': 'International fans planning a trip to a stadium',
            'background_image': INTERNATIONAL_FANS_IMAGE,
            'bg_image': INTERNATIONAL_FANS_IMAGE,
        },
    )

    if seed_force_enabled() or not intl_preserved:
        intl.body = INTERNATIONAL_FANS_BODY
        intl.cta_label = ''
        intl.cta_href = ''
        intl.background_image_url = INTERNATIONAL_FANS_IMAGE
        merged = dict(intl.extra or {})
        merged['body_secondary'] = INTERNATIONAL_FANS_BODY_SECONDARY
        merged['body_links'] = INTERNATIONAL_FANS_BODY_LINKS
        merged['background_image'] = INTERNATIONAL_FANS_IMAGE
        merged['bg_image'] = INTERNATIONAL_FANS_IMAGE
        intl.extra = merged
        intl.save(
            update_fields=['body', 'cta_label', 'cta_href', 'background_image_url', 'extra', 'updated_at']
        )

    return page
