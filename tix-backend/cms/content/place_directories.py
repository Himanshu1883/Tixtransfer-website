"""CMS pages for /venues, /cities, and /countries."""

from __future__ import annotations
from cms.visibility_writes import update_visibility

from django.db import transaction

from api.models import City, Country
from cms.models import SitePage
from cms.pages.kinds import (
    DIRECTORY_CITIES,
    DIRECTORY_COUNTRIES,
    DIRECTORY_VENUES,
    ENTITY_CITY,
    ENTITY_COUNTRY,
    ENTITY_VENUE,
)
from cms.preserve import is_cms_preserved
from cms.content.core import TRUSTPILOT_REVIEW_URL, _card, _section
from cms.content.reviews import FOOTBALL_TICKETS_REVIEWS, review_item_extra
from cms.content.cities_content_sections import seed_cities_content_sections
from cms.content.cities_feature_sections import seed_cities_feature_sections
from cms.content.venues_feature_sections import seed_venues_feature_sections
from cms.content.cities_steps_section import seed_cities_steps_section
from cms.content.venues_steps_section import seed_venues_steps_section
from cms.content.venues_table_sections import seed_venues_table_sections
from cms.content.venues_faqs import seed_venues_faqs
from cms.content.cities_benefits import seed_cities_benefits
from cms.content.cities_buying_tips import seed_cities_buying_tips
from cms.content.cities_faqs import seed_cities_faqs
from cms.content.cities_related_pages import seed_cities_related_pages
from cms.content.countries_benefits import seed_countries_benefits
from cms.content.countries_buying_tips import seed_countries_buying_tips
from cms.content.countries_content_sections import seed_countries_content_sections
from cms.content.countries_faqs import seed_countries_faqs
from cms.content.countries_feature_sections import seed_countries_feature_sections
from cms.content.countries_related_pages import seed_countries_related_pages
from cms.content.countries_steps_section import seed_countries_steps_section
from cms.content.countries_table_section import seed_countries_table_section
from cms.content.venues_tips_international import seed_venues_tips_international
from cms.cities_directory_images import cities_directory_public_url as _cities_img
from cms.countries_directory_images import countries_directory_public_url as _countries_img
from cms.venues_directory_images import venues_directory_public_url as _venues_img

VENUE_HERO_IMAGE = _venues_img('directory/hero.jpg')
VENUE_CONTENT_INTRO_IMAGE = _venues_img('directory/content-intro.jpg')
VENUES_HERO_BODY = (
    'Looking for official football team tickets? 1BoxOffice connects you to the biggest matches across '
    'Europe and beyond from international football matches such as the 2026 World Cup to top club '
    'competitions like the Champions League & Premier League. Whether you are planning ahead or buying '
    'last minute, secure your seats safely with instant booking, trusted sellers, and guaranteed delivery.'
)
VENUES_INTRO_BODY = (
    'Every great sporting memory is tied to a place. The slope of the stands at Anfield, the bowl of noise '
    'at the Etihad, the wide sweep of a World Cup stadium on opening night: the ground shapes the day as '
    'much as the fixture does. Browsing by venue lets you start from the stadium or arena you want to be '
    'inside, then find the match or event that takes you there.\n\n'
    '1BoxOffice lists tickets across hundreds of grounds in England, Europe and beyond, with the biggest '
    'matches on the football tickets calendar running through the same verified sellers. Whether you are '
    'planning a trip around a single stadium or checking what is on at a ground near you, this page is '
    'the way in.\n\n'
    'Demand is tied to the venue as much as the team. A sold-out ground with a small away allocation '
    'clears its resale listings fast, so knowing which stadium you are aiming for, and how it splits its '
    'seating, is the first step to a ticket that suits you.'
)
CITY_HERO_IMAGE = _cities_img('directory/hero.jpg')
CITY_DIRECTORY_IMAGE = _cities_img('directory/content-intro.jpg')
CITIES_INTRO_BODY = (
    'Sometimes the trip comes first and the event follows. Browsing event tickets by city '
    'turns a marketplace into a map, letting you see what is on wherever you are heading '
    'and build a night, a weekend or a whole trip around it. From a Premier League Saturday '
    'to an arena headliner or a Grand Prix weekend, the city page gathers what is available '
    'in one place.\n\n'
    '1BoxOffice lists events across Europe and the Gulf, so you can start from the '
    'destination rather than the fixture. If you would rather search by country, the '
    'countries directory takes the same approach at a wider level, all from the same verified '
    'sellers.'
)
CITIES_HOW_TO_BODY = (
    'City browsing suits fans with fixed travel dates who want to see everything on while they are '
    'there. Use these prompts to narrow your search:'
)
CITIES_PLANNING_ROWS = [
    (
        'Weekend city break',
        'Compare football, concerts and sport across Saturday and Sunday',
    ),
    (
        'Business trip',
        'Weekday arena shows and midweek fixtures often have better availability',
    ),
    (
        'International visit',
        'Mobile and e-ticket listings suit travellers without a UK postal address',
    ),
    (
        'Multi-city tour',
        'Browse each city separately, then link through country pages for wider context',
    ),
]
CITIES_PLANNING_TABLE = {
    'columns': ['Planning for', 'What to check'],
    'rows': [[title, body] for title, body in CITIES_PLANNING_ROWS],
}
COUNTRY_HERO_IMAGE = _countries_img('directory/hero.jpg')
COUNTRY_DIRECTORY_IMAGE = _countries_img('directory/content-intro.jpg')
COUNTRIES_INTRO_BODY = (
    'Looking for official football team tickets? 1BoxOffice connects you to the biggest matches across '
    'Europe and beyond from international football matches such as the 2026 World Cup to top club '
    'competitions like the Champions League & Premier League. Whether you are planning ahead or buying '
    'last minute, secure your seats safely with instant booking, trusted sellers, and guaranteed delivery.\n\n'
    'The country you are heading to shapes the whole trip. A La Liga night in Spain, a Bundesliga Saturday '
    'in Germany, a Grand Prix weekend in the Gulf: each destination has its own calendar, its own grounds '
    'and its own atmosphere. Browsing by country lets you start from the place you are travelling to, then '
    'find the match, race or show worth building the trip around.\n\n'
    '1BoxOffice connects buyers to live events across Europe and the Middle East, with the biggest fixtures '
    'on the football tickets calendar running through the same verified sellers. Whether you are following a '
    'team abroad or planning a weekend around one event, this page is the way in.\n\n'
    'Demand shifts by market. A marquee league in one country sells hard for its title run-ins, while a Gulf '
    'destination peaks around its Grand Prix or a headline concert. Knowing where you are going is the first '
    'step to a ticket that fits the trip.'
)

WHY_US_ROWS = [
    ('20+ Years Online', 'We have been online helping fans for more than 20+ years.'),
    (
        'SSL Secure Checkout',
        'We use high levels of data encryption here and do not share your data with any third party vendors!',
    ),
    ('Fast Secure Delivery', "All tickets are guaranteed to be delivered on time so you don't miss the events!"),
    ('150% Ticket Guarantee', 'Your tickets are guaranteed no matter what.'),
    ('Trusted and Verified Tickets', 'Providing your audience with a secure and reliable experience.'),
    ('Top-rated Support and Transparency', 'Ensuring clear communication and collaboration.'),
]

# Curated /cities directory (A–Z display titles; slug → /cities/{slug}).
CITY_ROWS = [
    ('abu-dhabi', 'Abu Dhabi Events', '', '', ''),
    (
        'barcelona',
        'Barcelona Events',
        '',
        '',
        'https://images.pexels.com/photos/1388030/pexels-photo-1388030.jpeg?auto=compress&cs=tinysrgb&w=2400',
    ),
    ('berlin', 'Berlin Events', '', '', ''),
    ('cologne', 'Cologne', '', '', ''),
    ('doha', 'Doha', '', '', ''),
    ('dortmund', 'Dortmund Events', '', '', ''),
    ('dubai', 'Dubai Events', '', '', ''),
    ('dublin', 'Dublin Events', '', '', ''),
    ('frankfurt', 'Frankfurt Events', '', '', ''),
    ('gelsenkirchen', 'Gelsenkirchen', '', '', ''),
    ('hamburg', 'Hamburg Events', '', '', ''),
    ('istanbul', 'Istanbul Events', '', '', ''),
    ('leipzig', 'Leipzig', '', '', ''),
    (
        'liverpool',
        'Liverpool Events',
        '',
        '',
        'https://upload.wikimedia.org/wikipedia/commons/thumb/f/f8/Liverpool_anfield_road_stadium.jpg/1280px-Liverpool_anfield_road_stadium.jpg',
    ),
    (
        'london',
        'London Events',
        '',
        '',
        'https://images.pexels.com/photos/460672/pexels-photo-460672.jpeg?auto=compress&cs=tinysrgb&w=2400',
    ),
    ('lyon', 'Lyon', '', '', ''),
    (
        'madrid',
        'Madrid Events',
        '',
        '',
        'https://upload.wikimedia.org/wikipedia/commons/thumb/3/3c/Estadio_Santiago_Bernab%C3%A9u_-_01.jpg/1280px-Estadio_Santiago_Bernab%C3%A9u_-_01.jpg',
    ),
    (
        'manchester',
        'Manchester Events',
        '',
        '',
        'https://upload.wikimedia.org/wikipedia/commons/thumb/e/ed/Manchester_United_Old_Trafford.jpg/1280px-Manchester_United_Old_Trafford.jpg',
    ),
    ('milan', 'Milan Events', '', '', ''),
    (
        'munich',
        'Munich Events',
        '',
        '',
        'https://images.pexels.com/photos/27110089/pexels-photo-27110089.jpeg?auto=compress&cs=tinysrgb&w=2400',
    ),
    (
        'paris',
        'Paris Events',
        '',
        '',
        'https://upload.wikimedia.org/wikipedia/commons/thumb/4/44/Parc_des_Princes_100.jpg/1280px-Parc_des_Princes_100.jpg',
    ),
    (
        'rome',
        'Rome Events',
        '',
        '',
        'https://upload.wikimedia.org/wikipedia/commons/thumb/5/5f/Stadio_Olimpico_2024.jpg/1280px-Stadio_Olimpico_2024.jpg',
    ),
    ('stuttgart', 'Stuttgart Events', '', '', ''),
    ('warsaw', 'Warsaw', '', '', ''),
    ('wolfsburg', 'Wolfsburg', '', '', ''),
]

CURATED_CITY_SLUGS = frozenset(slug for slug, *_ in CITY_ROWS)

COUNTRY_ROWS = [
    (
        'france',
        'France Events',
        'Ligue 1, rugby and grand-slam tennis',
        'https://images.pexels.com/photos/32536433/pexels-photo-32536433.jpeg?auto=compress&cs=tinysrgb&w=2400',
    ),
    (
        'germany',
        'Germany Events',
        'Bundesliga atmospheres and major arena tours',
        'https://images.pexels.com/photos/27110089/pexels-photo-27110089.jpeg?auto=compress&cs=tinysrgb&w=2400',
    ),
    (
        'ireland',
        'Ireland Events',
        'Football, rugby and concerts in Dublin and beyond',
        'https://images.pexels.com/photos/460672/pexels-photo-460672.jpeg?auto=compress&cs=tinysrgb&w=2400',
    ),
    (
        'italy',
        'Italy Events',
        "Serie A at historic grounds across the country",
        'https://images.pexels.com/photos/13498650/pexels-photo-13498650.jpeg?auto=compress&cs=tinysrgb&w=2400',
    ),
    (
        'poland',
        'Poland Events',
        'Domestic fixtures and internationals in Warsaw',
        'https://images.pexels.com/photos/1486222/pexels-photo-1486222.jpeg?auto=compress&cs=tinysrgb&w=2400',
    ),
    (
        'qatar',
        'Qatar',
        'Football and motorsport at 2022 World Cup venues',
        'https://images.pexels.com/photos/19918607/pexels-photo-19918607.jpeg?auto=compress&cs=tinysrgb&w=2400',
    ),
    (
        'spain',
        'Spain Events',
        'La Liga and the biggest fixtures in Madrid, Barcelona and Seville',
        'https://images.pexels.com/photos/34649356/pexels-photo-34649356.jpeg?auto=compress&cs=tinysrgb&w=2400',
    ),
    (
        'turkey',
        'Turkey Events',
        'Super Lig and the fierce Istanbul derbies',
        'https://images.pexels.com/photos/1486222/pexels-photo-1486222.jpeg?auto=compress&cs=tinysrgb&w=2400',
    ),
    (
        'united-arab-emirates',
        'United Arab Emirates Events',
        'Abu Dhabi Grand Prix, cricket, comedy and concerts',
        'https://images.pexels.com/photos/19918607/pexels-photo-19918607.jpeg?auto=compress&cs=tinysrgb&w=2400',
    ),
    (
        'united-kingdom',
        'United Kingdom Events',
        'Premier League, live music and major finals',
        'https://images.pexels.com/photos/28808436/pexels-photo-28808436.jpeg?auto=compress&cs=tinysrgb&w=2400',
    ),
]

CURATED_COUNTRY_SLUGS = frozenset(slug for slug, *_ in COUNTRY_ROWS)


def _seed_place(model, slug: str, **fields) -> None:
    """Create the row once. Later admin image uploads stay in place."""
    obj, created = model.objects.get_or_create(slug=slug, defaults=fields)
    if created or obj.image_locked:
        return
    updates = []
    for key, value in fields.items():
        if key == 'image' and obj.image:
            continue
        if getattr(obj, key) != value:
            setattr(obj, key, value)
            updates.append(key)
    if updates:
        obj.save(update_fields=updates)


def seed_place_records() -> None:
    for index, (slug, name, subtitle, body, image) in enumerate(CITY_ROWS, start=1):
        _seed_place(
            City,
            slug,
            name=name,
            subtitle=subtitle,
            body=body,
            image=image,
            sort_order=index * 10,
            is_published=True,
        )
    update_visibility(City.objects.exclude(slug__in=CURATED_CITY_SLUGS), is_published=False)
    for index, (slug, name, body, image) in enumerate(COUNTRY_ROWS, start=1):
        _seed_place(
            Country,
            slug,
            name=name,
            body=body,
            image=image,
            sort_order=index * 10,
            is_published=True,
        )
    update_visibility(Country.objects.exclude(slug__in=CURATED_COUNTRY_SLUGS), is_published=False)


def _seed_stats(page: SitePage, rows: list[tuple[str, str]], sort_order: int = 20) -> None:
    section = _section(
        page,
        'stats',
        sort_order,
        extra={'source': 'cms', 'layout': 'stat_row'},
    )
    if section.items.exists():
        return
    for index, (value, title) in enumerate(rows, start=1):
        _card(
            section,
            title,
            index * 10,
            extra={'value': value, 'entity_type': 'stat'},
        )


def _seed_reviews(page: SitePage, sort_order: int, heading: str) -> None:
    reviews = _section(
        page,
        'reviews',
        sort_order,
        heading=heading,
        subheading='Verified Reviews',
        cta_label='Read on Trustpilot',
        cta_href=TRUSTPILOT_REVIEW_URL,
        extra={
            'rating': '4.0',
            'review_count': 330,
            'source': 'Trustpilot',
            'content_source': 'cms',
            'rating_label': 'Rated 4.0 / 5',
        },
    )
    if reviews.items.exists():
        return
    for index, (title, body, author, country, date, stars) in enumerate(FOOTBALL_TICKETS_REVIEWS[:6], start=1):
        _card(reviews, title, index * 10, body=body, extra=review_item_extra(author, country, date, stars))


def _seed_why_us(page: SitePage, sort_order: int) -> None:
    why = _section(
        page,
        'why-us',
        sort_order,
        heading='Why Fans Choose 1boxoffice For Live Event Tickets',
        subheading='Our Benefits',
        extra={'layout': 'benefits_grid', 'source': 'cms'},
    )
    if why.items.exists():
        return
    for index, (title, body) in enumerate(WHY_US_ROWS, start=1):
        _card(why, title, index * 10, body=body)


def _seed_faqs(page: SitePage, sort_order: int, heading: str, rows: list[tuple[str, str]]) -> None:
    faqs = _section(page, 'faqs', sort_order, heading=heading, subheading='FAQ', extra={'source': 'cms'})
    if faqs.items.exists():
        return
    for index, (title, body) in enumerate(rows, start=1):
        _card(faqs, title, index * 10, body=body)


def _seed_steps(page: SitePage, key: str, sort_order: int, heading: str, rows: list[tuple[str, str]]) -> None:
    section = _section(page, key, sort_order, heading=heading, extra={'source': 'cms', 'layout': 'steps'})
    if section.items.exists():
        return
    for index, (title, body) in enumerate(rows, start=1):
        _card(section, title, index * 10, body=body)


def _seed_copy_block(page: SitePage, key: str, sort_order: int, heading: str, body: str) -> None:
    _section(page, key, sort_order, heading=heading, body=body, extra={'source': 'cms'})


def _pin_section_order(section, sort_order: int) -> None:
    if is_cms_preserved(section.extra):
        return
    if section.sort_order != sort_order:
        section.sort_order = sort_order
        section.save(update_fields=['sort_order', 'updated_at'])


def _seed_cities_how_to_browse(page: SitePage, sort_order: int) -> None:
    extra = {
        'source': 'cms',
        'layout': 'two_column_table',
        'table': CITIES_PLANNING_TABLE,
    }
    section = _section(
        page,
        'how-to-browse',
        sort_order,
        heading='How to Browse by City',
        subheading='Planning',
        body=CITIES_HOW_TO_BODY,
        extra=extra,
    )
    if is_cms_preserved(section.extra):
        return
    merged = dict(section.extra or {})
    merged['layout'] = 'two_column_table'
    merged['table'] = CITIES_PLANNING_TABLE
    merged['source'] = 'cms'
    section.extra = merged
    section.heading = 'How to Browse by City'
    section.subheading = 'Planning'
    section.body = CITIES_HOW_TO_BODY
    section.save()
    titles = list(section.items.values_list('title', flat=True))
    expected = [row[0] for row in CITIES_PLANNING_ROWS]
    if titles != expected:
        from cms.models import SectionItem

        SectionItem.objects.filter(section=section).delete()
        for index, (title, body) in enumerate(CITIES_PLANNING_ROWS, start=1):
            _card(section, title, index * 10, body=body)


@transaction.atomic
def seed_venues_directory() -> SitePage:
    from cms.hub_slugs import reclaim_slug_for_hub
    from cms.models import SitePage as SP

    reclaim_slug_for_hub(DIRECTORY_VENUES, hub_page_type=SP.TYPE_DIRECTORY)
    page, _ = SitePage.objects.update_or_create(
        slug=DIRECTORY_VENUES,
        defaults={
            'title': 'Venues',
            'page_type': SitePage.TYPE_DIRECTORY,
            'is_published': True,
            'seo_title': 'Venue Tickets — Stadiums & Arenas | 1BoxOffice',
            'seo_description': (
                'Browse stadium and arena tickets. Start from the ground you want to be inside, '
                'then find the match or event that takes you there.'
            ),
            'extra': {
                'entity_kind': ENTITY_VENUE,
                'breadcrumbs': [
                    {'label': 'Home', 'href': '/'},
                    {'label': 'More Tickets', 'href': '/categories/more'},
                    {'label': 'Venues', 'href': '/venues'},
                ],
            },
        },
    )
    _section(
        page,
        'hero',
        10,
        heading='Browse Stadiums',
        subheading='Browse Stadiums',
        body=VENUES_HERO_BODY,
        background_image_url=VENUE_HERO_IMAGE,
        extra={
            'search_placeholder': 'Search by Stadium...',
            'search_endpoint': '/api/search/',
            'heading_tag': 'h1',
            'subheading_tag': 'p',
        },
    )
    _section(
        page,
        'entity-grid',
        15,
        heading='',
        subheading='Sort by',
        extra={
            'source': 'catalog',
            'layout': 'entity_grid',
            'sort_label': 'A to Z',
            'default_sort': 'name',
            'sort_query_param': 'sort',
            'sort_options': [
                {'value': 'name', 'label': 'A to Z'},
                {'value': 'name_desc', 'label': 'Z to A'},
            ],
        },
    )
    _section(
        page,
        'content-intro',
        20,
        heading='',
        subheading='Stadium directory',
        body=VENUES_INTRO_BODY,
        background_image_url=VENUE_CONTENT_INTRO_IMAGE,
        extra={
            'source': 'cms',
            'body_links': [{'label': 'football tickets', 'href': '/football-tickets'}],
            'background_image': VENUE_CONTENT_INTRO_IMAGE,
            'bg_image': VENUE_CONTENT_INTRO_IMAGE,
        },
    )
    seed_venues_feature_sections(page)
    seed_venues_table_sections(page)
    seed_venues_steps_section(page)
    seed_venues_tips_international(page)
    _seed_reviews(page, 108, 'What Fans Say About Us')
    seed_venues_faqs(page)
    from cms.content.venues_benefits import seed_venues_benefits

    seed_venues_benefits(page)
    from cms.content.venues_browse_routes import seed_venues_browse_routes

    seed_venues_browse_routes(page)
    return page


@transaction.atomic
def seed_cities_directory() -> SitePage:
    from cms.hub_slugs import reclaim_slug_for_hub
    from cms.models import SitePage as SP

    reclaim_slug_for_hub(DIRECTORY_CITIES, hub_page_type=SP.TYPE_DIRECTORY)
    page, _ = SitePage.objects.update_or_create(
        slug=DIRECTORY_CITIES,
        defaults={
            'title': 'Cities',
            'page_type': SitePage.TYPE_DIRECTORY,
            'is_published': True,
            'seo_title': 'City Tickets — Browse by Destination | 1BoxOffice',
            'seo_description': (
                'Browse live event tickets by city. Football, concerts, sport and entertainment '
                'grouped by the destination you are visiting.'
            ),
            'extra': {
                'entity_kind': ENTITY_CITY,
                'breadcrumbs': [
                    {'label': 'Home', 'href': '/'},
                    {'label': 'More Tickets', 'href': '/categories/more'},
                    {'label': 'Cities', 'href': '/cities'},
                ],
            },
        },
    )
    _section(
        page,
        'hero',
        10,
        heading='Browse by City',
        subheading='City tickets',
        background_image_url=CITY_HERO_IMAGE,
        extra={
            'search_placeholder': 'Search by city name...',
            'search_endpoint': '/api/search/',
            'heading_tag': 'h1',
        },
    )
    _seed_stats(
        page,
        [
            ('25', 'Cities listed'),
            ('10,000+', 'Live events'),
            ('4+', 'Categories covered'),
            ('20+', 'Years experience'),
        ],
    )
    upcoming = _section(
        page,
        'upcoming-events',
        30,
        heading='Upcoming City Events',
        subheading='Upcoming events',
        extra={'source': 'catalog', 'limit': 30, 'layout': 'event_list'},
    )
    _pin_section_order(upcoming, 30)
    intro = _section(
        page,
        'content-intro',
        40,
        heading='City directory',
        subheading='City breaks',
        body=CITIES_INTRO_BODY,
        background_image_url=CITY_DIRECTORY_IMAGE,
        extra={
            'source': 'cms',
            'layout': 'split_image',
            'image_url': CITY_DIRECTORY_IMAGE,
            'bg_image': CITY_DIRECTORY_IMAGE,
            'background_image': CITY_DIRECTORY_IMAGE,
            'image_alt': 'City breaks',
            'badge': 'City breaks',
        },
    )
    _pin_section_order(intro, 40)
    grid = _section(
        page,
        'entity-grid',
        41,
        heading='Popular Destinations',
        subheading='Sort by',
        extra={
            'source': 'catalog',
            'layout': 'entity_grid',
            'sort_label': 'A to Z',
            'default_sort': 'name',
            'sort_query_param': 'sort',
            'sort_options': [
                {'value': 'name', 'label': 'A to Z'},
                {'value': 'name_desc', 'label': 'Z to A'},
            ],
            'group_by': 'letter',
            'search_placeholder': 'Search by city name...',
        },
    )
    _pin_section_order(grid, 41)
    seed_cities_feature_sections(page)
    seed_cities_content_sections(page)
    seed_cities_steps_section(page)
    seed_cities_buying_tips(page)
    _seed_reviews(page, 100, 'What Fans Say About Us')
    seed_cities_faqs(page)
    seed_cities_benefits(page)
    seed_cities_related_pages(page)
    return page


@transaction.atomic
def seed_countries_directory() -> SitePage:
    from cms.hub_slugs import reclaim_slug_for_hub
    from cms.models import SitePage as SP

    reclaim_slug_for_hub(DIRECTORY_COUNTRIES, hub_page_type=SP.TYPE_DIRECTORY)
    page, _ = SitePage.objects.update_or_create(
        slug=DIRECTORY_COUNTRIES,
        defaults={
            'title': 'Countries',
            'page_type': SitePage.TYPE_DIRECTORY,
            'is_published': True,
            'seo_title': 'Event Tickets by Country | 1BoxOffice',
            'seo_description': (
                'Browse tickets by country across Europe and the Middle East. Plan a trip around '
                'football, sport, concerts and festivals with verified resale listings.'
            ),
            'extra': {
                'entity_kind': ENTITY_COUNTRY,
                'breadcrumbs': [
                    {'label': 'Home', 'href': '/'},
                    {'label': 'More Tickets', 'href': '/categories/more'},
                    {'label': 'Countries', 'href': '/countries'},
                ],
            },
        },
    )
    _section(
        page,
        'hero',
        10,
        heading='Browse by Country',
        subheading='Browse Countries',
        background_image_url=COUNTRY_HERO_IMAGE,
        extra={
            'search_placeholder': 'Search by Country...',
            'search_endpoint': '/api/search/',
            'heading_tag': 'h1',
        },
    )
    _seed_stats(
        page,
        [
            ('10+', 'Countries listed'),
            ('24,000+', 'Live events'),
            ('10+', 'Leagues covered'),
            ('20+', 'Years experience'),
        ],
    )
    intro = _section(
        page,
        'content-intro',
        40,
        heading='Country directory',
        subheading='Browse Countries',
        body=COUNTRIES_INTRO_BODY,
        background_image_url=COUNTRY_DIRECTORY_IMAGE,
        extra={
            'source': 'cms',
            'layout': 'split_image',
            'image_url': COUNTRY_DIRECTORY_IMAGE,
            'bg_image': COUNTRY_DIRECTORY_IMAGE,
            'background_image': COUNTRY_DIRECTORY_IMAGE,
            'image_alt': 'Browse Countries',
            'badge': 'Browse Countries',
        },
    )
    _pin_section_order(intro, 40)
    grid = _section(
        page,
        'entity-grid',
        41,
        heading='Popular Destinations',
        subheading='Sort by',
        extra={
            'source': 'catalog',
            'layout': 'entity_grid',
            'sort_label': 'A to Z',
            'default_sort': 'name',
            'sort_query_param': 'sort',
            'sort_options': [
                {'value': 'name', 'label': 'A to Z'},
                {'value': 'name_desc', 'label': 'Z to A'},
            ],
            'group_by': 'letter',
            'search_placeholder': 'Search by Country...',
        },
    )
    _pin_section_order(grid, 41)
    seed_countries_feature_sections(page)
    seed_countries_table_section(page)
    seed_countries_content_sections(page)
    seed_countries_steps_section(page)
    seed_countries_buying_tips(page)
    _seed_reviews(page, 100, 'What Fans Say About Us')
    seed_countries_faqs(page)
    seed_countries_benefits(page)
    seed_countries_related_pages(page)
    return page


def seed_countries_directory_layout_sections() -> SitePage:
    """Create/refresh countries catalog rows, section order, directory intro/grid, and related CMS blocks."""
    from cms.models import SitePage as SP

    seed_place_records()
    page = SP.objects.filter(slug=DIRECTORY_COUNTRIES).first()
    if page is None:
        page = seed_countries_directory()
    intro = _section(
        page,
        'content-intro',
        40,
        heading='Country directory',
        subheading='Browse Countries',
        body=COUNTRIES_INTRO_BODY,
        background_image_url=COUNTRY_DIRECTORY_IMAGE,
        extra={
            'source': 'cms',
            'layout': 'split_image',
            'image_url': COUNTRY_DIRECTORY_IMAGE,
            'bg_image': COUNTRY_DIRECTORY_IMAGE,
            'background_image': COUNTRY_DIRECTORY_IMAGE,
            'image_alt': 'Browse Countries',
            'badge': 'Browse Countries',
        },
    )
    _pin_section_order(intro, 40)
    grid = _section(
        page,
        'entity-grid',
        41,
        heading='Popular Destinations',
        subheading='Sort by',
        extra={
            'source': 'catalog',
            'layout': 'entity_grid',
            'sort_label': 'A to Z',
            'default_sort': 'name',
            'sort_query_param': 'sort',
            'sort_options': [
                {'value': 'name', 'label': 'A to Z'},
                {'value': 'name_desc', 'label': 'Z to A'},
            ],
            'group_by': 'letter',
            'search_placeholder': 'Search by Country...',
        },
    )
    _pin_section_order(grid, 41)
    seed_countries_feature_sections(page)
    seed_countries_table_section(page)
    seed_countries_content_sections(page)
    seed_countries_steps_section(page)
    seed_countries_buying_tips(page)
    seed_countries_faqs(page)
    seed_countries_benefits(page)
    seed_countries_related_pages(page)
    return page


def seed_cities_directory_layout_sections() -> SitePage:
    """Create/refresh cities catalog rows, section order, directory intro/grid, and related CMS blocks."""
    from cms.models import SitePage as SP

    seed_place_records()
    page = SP.objects.filter(slug=DIRECTORY_CITIES).first()
    if page is None:
        page = seed_cities_directory()
    upcoming = page.sections.filter(key='upcoming-events').first()
    if upcoming is None:
        upcoming = _section(
            page,
            'upcoming-events',
            30,
            heading='Upcoming City Events',
            subheading='Upcoming events',
            extra={'source': 'catalog', 'limit': 30, 'layout': 'event_list'},
        )
    else:
        upcoming.subheading = 'Upcoming events'
        upcoming.save(update_fields=['subheading', 'updated_at'])
    _pin_section_order(upcoming, 30)
    intro = _section(
        page,
        'content-intro',
        40,
        heading='City directory',
        subheading='City breaks',
        body=CITIES_INTRO_BODY,
        background_image_url=CITY_DIRECTORY_IMAGE,
        extra={
            'source': 'cms',
            'layout': 'split_image',
            'image_url': CITY_DIRECTORY_IMAGE,
            'bg_image': CITY_DIRECTORY_IMAGE,
            'background_image': CITY_DIRECTORY_IMAGE,
            'image_alt': 'City breaks',
            'badge': 'City breaks',
        },
    )
    _pin_section_order(intro, 40)
    grid = _section(
        page,
        'entity-grid',
        41,
        heading='Popular Destinations',
        subheading='Sort by',
        extra={
            'source': 'catalog',
            'layout': 'entity_grid',
            'sort_label': 'A to Z',
            'default_sort': 'name',
            'sort_query_param': 'sort',
            'sort_options': [
                {'value': 'name', 'label': 'A to Z'},
                {'value': 'name_desc', 'label': 'Z to A'},
            ],
            'group_by': 'letter',
            'search_placeholder': 'Search by city name...',
        },
    )
    _pin_section_order(grid, 41)
    seed_cities_feature_sections(page)
    seed_cities_content_sections(page)
    seed_cities_steps_section(page)
    seed_cities_buying_tips(page)
    seed_cities_faqs(page)
    seed_cities_benefits(page)
    seed_cities_related_pages(page)
    return page


def seed_place_directories() -> dict[str, SitePage]:
    seed_place_records()
    return {
        DIRECTORY_VENUES: seed_venues_directory(),
        DIRECTORY_CITIES: seed_cities_directory(),
        DIRECTORY_COUNTRIES: seed_countries_directory(),
    }
