"""Production copy for /venues FAQs section (key: faqs)."""

from __future__ import annotations

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_VENUES
from cms.preserve import is_cms_preserved
from cms.content.core import _card, _section
from cms.content.force import seed_force_enabled

VENUE_FAQS_SECTION_KEY = 'faqs'

VENUE_FAQS_FOOTER = (
    'Data sourced from venue and competition event information and 1BoxOffice marketplace listings.'
)

VENUE_FAQ_ROWS: list[tuple[str, str]] = [
    (
        'Are venue tickets on 1BoxOffice guaranteed?',
        'Yes. Every order is covered by a 150% money-back guarantee, and sellers are verified before their listings go live.',
    ),
    (
        'Can I browse tickets by stadium or arena?',
        'Yes. Each venue has its own page listing the events it stages, so you can start from the ground you want and find a match or show there.',
    ),
    (
        'Which venues host the World Cup 2026?',
        'The tournament is staged across the United States, Mexico and Canada, at grounds including Estadio Azteca, AT&T Stadium, Arrowhead Stadium and BC Place. Each host venue has its own page.',
    ),
    (
        'How do I know which section to choose?',
        "Check the venue's seating map on the listing. Central seats give the clearest view, while the ends carry more atmosphere, and segregated grounds separate home and away support.",
    ),
    (
        'Are home and away fans separated at every venue?',
        'It depends on the sport and the ground. Most football stadiums segregate support, while many other venues run unsegregated crowds. Check the section note on the listing.',
    ),
    (
        'How are venue tickets delivered?',
        'Delivery methods include mobile transfer, physical tickets, print-at-home barcodes and box office collection. The method is stated on each listing.',
    ),
    (
        'Can I buy tickets for a sold-out venue?',
        'Yes. The resale marketplace lists tickets held by other buyers, so you can find seats for an event that has sold out through its own channels.',
    ),
    (
        'Do venue tickets include hospitality?',
        'Only hospitality listings include catering and hosted areas. A standard category ticket admits you to the venue, so check the listing if a hosted package is what you are after.',
    ),
    (
        'Can international fans buy venue tickets?',
        'Yes. Mobile and e-ticket listings suit international buyers best because delivery does not rely on a postal address, which matters when travelling to a ground abroad.',
    ),
    (
        'What should I check before travelling to a venue?',
        'Confirm the kick-off time, delivery method, bag policy and transport links. Carry a valid photo ID and arrive early, since major fixtures draw big crowds and tight security.',
    ),
    (
        'Do arenas host more than football?',
        'Yes. Indoor arenas stage concerts, comedy, combat sport and family shows, often in the same week. The venue page lists whatever is scheduled there.',
    ),
    (
        'When is the best time to buy venue tickets?',
        "Prices can climb as a marquee fixture nears and the best sections sell through. Watching a venue's listings across the cycle helps you buy when a fair price and section line up.",
    ),
    (
        'Can I buy tickets for a group in the same section?',
        'Buying multiple tickets from one listing gives the best chance of sitting together. Larger groups may need to split across two adjacent listings in the same section.',
    ),
    (
        'Are there venues in the Middle East?',
        'Yes. Regional venues such as the Coca-Cola Arena in Dubai host music, comedy and sport across the year, and each carries its own listings page.',
    ),
    (
        'What happens if an event at a venue is postponed?',
        'The 150% money-back guarantee protects your order, and a rescheduled event is handled according to the terms attached to the purchase. Keep your confirmation and watch for the new date.',
    ),
]


def _replace_faq_items(section: PageSection, rows: list[tuple[str, str]]) -> None:
    SectionItem.objects.filter(section=section).delete()
    for index, (title, body) in enumerate(rows, start=1):
        _card(section, title, index * 10, body=body)


def seed_venues_faqs(page: SitePage | None = None) -> SitePage:
    """Upsert the faqs section and Q&A items on the venues directory page."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_VENUES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_VENUES!r}')

    existing = PageSection.objects.filter(page=page, key=VENUE_FAQS_SECTION_KEY).first()
    preserved = is_cms_preserved((existing.extra if existing else None) or {})

    faqs = _section(
        page,
        VENUE_FAQS_SECTION_KEY,
        110,
        heading='Frequently Asked Questions About Venue Tickets',
        subheading='FAQ',
        body='',
        extra={'source': 'cms', 'footer': VENUE_FAQS_FOOTER},
    )

    should_replace_items = seed_force_enabled() or (
        not preserved
        and (not faqs.items.exists() or faqs.items.count() != len(VENUE_FAQ_ROWS))
    )
    if should_replace_items:
        _replace_faq_items(faqs, VENUE_FAQ_ROWS)

    return page
