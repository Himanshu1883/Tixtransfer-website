"""Production copy for /cities FAQs section (key: faqs)."""

from __future__ import annotations

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_CITIES
from cms.preserve import is_cms_preserved
from cms.content.core import _card, _section
from cms.content.force import seed_force_enabled

CITY_FAQS_SECTION_KEY = 'faqs'
CITY_FAQS_SORT_ORDER = 110

CITY_FAQS_FOOTER = (
    'Data sourced from 1BoxOffice marketplace listings across its city and venue directories.'
)

CITY_FAQ_ROWS: list[tuple[str, str]] = [
    (
        'Are tickets on 1BoxOffice guaranteed?',
        'Yes. Every order is covered by a 150% money-back guarantee, and sellers are verified before their listings go live.',
    ),
    (
        'How do I find events in a specific city?',
        'Open the city page for your destination from the directory above. It gathers the football, concerts, sport and shows listed in that city into one place.',
    ),
    (
        'Which cities can I buy tickets for?',
        'The directory covers cities across the United Kingdom, Germany, France, Spain, Italy and the Gulf, along with Dublin, Istanbul and Warsaw. Each has its own city page.',
    ),
    (
        'Can I buy tickets for events in Abu Dhabi and Dubai?',
        'Yes. Abu Dhabi, Dubai and Doha each have a city page covering the sport, motorsport and concerts held across the Gulf through the year.',
    ),
    (
        'What kinds of events are listed by city?',
        'City pages cover football and other sport, arena and stadium concerts, motorsport, combat sport and live shows, depending on what each city hosts.',
    ),
    (
        'How are tickets delivered?',
        'Delivery methods include mobile transfer, physical tickets, print-at-home barcodes and box office collection. The method is stated on each listing.',
    ),
    (
        'Can international buyers purchase city event tickets?',
        'Yes. Mobile and e-ticket listings suit international buyers best because delivery does not rely on a postal address, which matters for a trip to another city.',
    ),
    (
        'Can I plan a trip around events in a city?',
        'Yes. Starting from the city lets you match a fixture or show to a trip you already want to take, then plan transport and timing around a single destination.',
    ),
    (
        'Can I buy tickets for a group together?',
        'Buying multiple tickets from a single listing gives the best chance of sitting or standing together. Larger groups may need to split across two adjacent listings.',
    ),
    (
        'How do I buy tickets for a city event?',
        'Open your city page, choose the event, compare listings and check out securely. The how-to steps above set out the full process from picking a city to tracking your order.',
    ),
    (
        'Are new cities added to the directory?',
        'The directory grows with demand as events are added in new cities. Check back for fresh destinations, or browse by country and venue in the meantime.',
    ),
    (
        'When is the best time to buy city event tickets?',
        'It depends on the event, since a marquee fixture or a headline show climbs as the date nears. Watching listings across the cycle helps you buy when value is stronger.',
    ),
]


def _replace_faq_items(section: PageSection, rows: list[tuple[str, str]]) -> None:
    SectionItem.objects.filter(section=section).delete()
    for index, (title, body) in enumerate(rows, start=1):
        _card(section, title, index * 10, body=body)


def seed_cities_faqs(page: SitePage | None = None) -> SitePage:
    """Upsert the faqs section and Q&A items on the cities directory page."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_CITIES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_CITIES!r}')

    existing = PageSection.objects.filter(page=page, key=CITY_FAQS_SECTION_KEY).first()
    preserved = is_cms_preserved((existing.extra if existing else None) or {})

    faqs = _section(
        page,
        CITY_FAQS_SECTION_KEY,
        CITY_FAQS_SORT_ORDER,
        heading='Frequently Asked Questions About City Event Tickets',
        subheading='FAQ',
        body='',
        extra={'source': 'cms', 'footer': CITY_FAQS_FOOTER},
    )

    if seed_force_enabled() or not preserved:
        faqs.heading = 'Frequently Asked Questions About City Event Tickets'
        merged = dict(faqs.extra or {})
        merged['source'] = 'cms'
        merged['footer'] = CITY_FAQS_FOOTER
        faqs.extra = merged
        faqs.save()

    should_replace_items = seed_force_enabled() or (
        not preserved
        and (not faqs.items.exists() or faqs.items.count() != len(CITY_FAQ_ROWS))
    )
    if should_replace_items:
        _replace_faq_items(faqs, CITY_FAQ_ROWS)

    return page
