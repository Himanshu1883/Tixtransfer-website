"""Production copy for /countries FAQs section (key: faqs)."""

from __future__ import annotations

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_COUNTRIES
from cms.preserve import is_cms_preserved
from cms.content.core import _card, _section
from cms.content.force import seed_force_enabled

COUNTRY_FAQS_SECTION_KEY = 'faqs'
COUNTRY_FAQS_SORT_ORDER = 110

COUNTRY_FAQS_FOOTER = (
    'Data sourced from competition and venue event information and 1BoxOffice marketplace listings.'
)

COUNTRY_FAQ_ROWS: list[tuple[str, str]] = [
    (
        'Are tickets bought by country guaranteed?',
        'Yes. Every order is covered by a 150% money-back guarantee, and sellers are verified before their listings go live.',
    ),
    (
        'Which countries can I buy tickets for?',
        'The directory covers markets across Europe and the Middle East, including the United Kingdom, Spain, Germany, Italy, France, Turkey, Poland, Ireland, the United Arab Emirates and Qatar. Each has its own page.',
    ),
    (
        'Can I buy tickets for events in the UAE?',
        'Yes. The United Arab Emirates page lists live sport, comedy and concerts across Dubai and Abu Dhabi, including the Abu Dhabi Grand Prix and touring shows.',
    ),
    (
        'How do I find events on my travel dates?',
        'Open the country page for your destination and check the event dates listed there. Browsing by city or venue narrows it further to a specific location.',
    ),
    (
        'How are tickets delivered for events abroad?',
        'Mobile and e-ticket listings suit international trips best because delivery does not rely on a postal address. Physical tickets carry a dispatch window shown on the listing.',
    ),
    (
        'Can I buy tickets for a sold-out event abroad?',
        'Yes. The resale marketplace lists tickets held by other buyers, so you can find seats for an event that has sold out through its own channels in that country.',
    ),
    (
        'Are prices shown in my local currency?',
        'Pricing and currency are shown at checkout. Confirm the total and currency on the payment screen before you complete the order.',
    ),
    (
        'Do I need a local address to receive tickets?',
        'No, if you choose a mobile or e-ticket listing, since these deliver digitally. Physical tickets need a delivery address that works with the dispatch window.',
    ),
    (
        'Can I buy football tickets for clubs across Europe?',
        'Yes. The country pages cover the Premier League, La Liga, the Bundesliga, Serie A, Ligue 1 and the Super Lig, alongside internationals and cup ties.',
    ),
    (
        'What live events run in Qatar?',
        'Qatar stages football and motorsport at the grounds built for the 2022 World Cup, along with touring events in Doha. The Qatar page lists what is scheduled.',
    ),
    (
        'When is the best time to buy tickets for a trip?',
        'Book the event once your travel dates are firm, since prices in a market can climb as a marquee fixture nears and its best sections sell through.',
    ),
    (
        'Are home and away fans separated abroad?',
        'Most football matches segregate home and away support, and the rules vary by country and competition. Check the section note on the listing before buying.',
    ),
    (
        'Can I buy for more than one country in the same trip?',
        'Yes. A single account covers events in every listed country, so you can build a multi-stop trip and manage each booking in one place.',
    ),
    (
        'What happens if an event abroad is postponed?',
        'The 150% money-back guarantee protects your order, and a rescheduled event is handled according to the terms attached to the purchase. Keep your confirmation and watch for the new date.',
    ),
    (
        'Can I browse by city or venue instead?',
        'Yes. Browsing by city or by venue narrows a country down to a single location, which suits planning a trip around one match, race or show.',
    ),
]


def _replace_faq_items(section: PageSection, rows: list[tuple[str, str]]) -> None:
    SectionItem.objects.filter(section=section).delete()
    for index, (title, body) in enumerate(rows, start=1):
        _card(section, title, index * 10, body=body)


def seed_countries_faqs(page: SitePage | None = None) -> SitePage:
    """Upsert the faqs section and Q&A items on the countries directory page."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_COUNTRIES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_COUNTRIES!r}')

    existing = PageSection.objects.filter(page=page, key=COUNTRY_FAQS_SECTION_KEY).first()
    preserved = is_cms_preserved((existing.extra if existing else None) or {})

    faqs = _section(
        page,
        COUNTRY_FAQS_SECTION_KEY,
        COUNTRY_FAQS_SORT_ORDER,
        heading='Frequently Asked Questions About Tickets by Country',
        subheading='FAQ',
        body='',
        extra={'source': 'cms', 'footer': COUNTRY_FAQS_FOOTER},
    )

    if seed_force_enabled() or not preserved:
        faqs.heading = 'Frequently Asked Questions About Tickets by Country'
        merged = dict(faqs.extra or {})
        merged['source'] = 'cms'
        merged['footer'] = COUNTRY_FAQS_FOOTER
        faqs.extra = merged
        faqs.save()

    should_replace_items = seed_force_enabled() or (
        not preserved
        and (not faqs.items.exists() or faqs.items.count() != len(COUNTRY_FAQ_ROWS))
    )
    if should_replace_items:
        _replace_faq_items(faqs, COUNTRY_FAQ_ROWS)

    return page
