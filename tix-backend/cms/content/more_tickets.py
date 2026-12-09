from __future__ import annotations

from cms.models import SitePage
from cms.content.core import TRUSTPILOT_REVIEW_URL, _asset, _card, _section
from cms.content.reviews import FOOTBALL_TICKETS_REVIEWS, review_item_extra

MORE_TICKETS_SECTION_KEYS = [
    'hero',
    'popular-events',
    'popular-competitions',
    'stats',
    'browse-routes',
    'featured-artists',
    'venues-spotlight',
    'popular-cities',
    'popular-countries',
    'reviews',
    'content-intro',
    'venue-browse',
    'city-browse',
    'how-to-buy',
    'buying-tips',
    'delivery-entry',
    'trust-banner',
    'why-us',
    'faqs',
    'closing-cta',
]


def seed_more_tickets_page() -> SitePage:
    from cms.hub_slugs import reclaim_slug_for_hub

    reclaim_slug_for_hub('more-tickets')
    page, _ = SitePage.objects.update_or_create(
        slug='more-tickets',
        defaults={
            'title': 'More Tickets',
            'page_type': SitePage.TYPE_CATEGORY_HUB,
            'is_published': True,
            'seo_title': 'More Tickets | Venues, Cities & Countries | 1BoxOffice',
            'seo_description': (
                'Cross-category ticket browsing by venue, city and country. Football, music, sport and help resources '
                'in one hub. Every order is 150% guaranteed.'
            ),
            'extra': {
                'catalog_nav_slug': 'more-tickets',
                'breadcrumbs': [
                    {'label': 'Home', 'href': '/'},
                    {'label': 'More Tickets', 'href': '/categories/more'},
                ],
            },
        },
    )
    _section(
        page,
        'hero',
        10,
        heading='More Tickets',
        subheading='Cross-category calendar',
        extra={
            'search_placeholder': 'Search venue, city or event…',
            'search_endpoint': '/api/search/',
            'heading_tag': 'h1',
            'subheading_tag': 'p',
        },
    )
    _section(
        page,
        'popular-events',
        20,
        heading='Popular Events',
        subheading='Concerts, football, Formula 1 and more',
        body='Mixed highlights from across the marketplace.',
        cta_label='View all events',
        cta_href='/events',
        extra={'source': 'catalog', 'limit': 8},
    )
    _section(
        page,
        'popular-competitions',
        40,
        heading='Popular Competitions',
        subheading='The Biggest Stages',
        cta_label='See all',
        cta_href='/competitions',
        extra={
            'source': 'catalog',
            'tabs': ['Trending', 'Sports', 'Concerts'],
            'limit_per_tab': 8,
        },
    )
    _section(
        page,
        'stats',
        50,
        heading='',
        subheading='',
        extra={'source': 'catalog', 'layout': 'stat_row'},
    )
    browse = _section(
        page,
        'browse-routes',
        55,
        heading='Venues, Cities, Countries & Help',
        subheading='Browse your way',
        body=(
            'Start from where you want to be — a stadium, a destination city, or a country on your calendar — or jump '
            'straight to support and seller tools.'
        ),
    )
    browse_rows = [
        ('Venues', 'Stadiums, arenas and grounds — browse tickets by the place you want to be inside.', '/venues', 'Start here'),
        ('Cities', 'London, Manchester, Barcelona and more — find what is on in the city you are visiting.', '/cities', 'Explore'),
        ('Countries', 'Plan a trip around a country — football, sport, concerts and festivals in one view.', '/countries', 'Explore'),
        ('Track order', 'Follow delivery status and manage your booking after checkout.', '/track-order', 'Explore'),
        ('FAQs', 'Answers on buying, delivery, entry and our 150% money-back guarantee.', '/faqs', 'Explore'),
        ('Contact us', 'Reach our support team by email, phone or WhatsApp.', '/contact', 'Explore'),
        ('Sell tickets', 'List spare tickets on our verified marketplace — fast payout, vetted buyers.', '/sell-tickets', 'Explore'),
    ]
    for index, (title, body, href, badge) in enumerate(browse_rows, start=1):
        _card(browse, title, index * 10, body=body, href=href, badge=badge)

    artists = _section(
        page,
        'featured-artists',
        60,
        heading='Featured artists & performers',
        subheading='Live on stage',
        cta_label='All music & shows',
        cta_href='/music-tickets',
    )
    artist_rows = [
        ('Ed Sheeran', 'Stadium dates across the UK and Europe', '/music-tickets/ed-sheeran-tickets', True),
        ('Taylor Swift', 'One of the biggest tours in live music', '/music-tickets/taylor-swift-tickets', False),
        ('Coldplay', 'Stadium shows with the Xyloband experience', '/music-tickets/coldplay-tickets', False),
        ('Kevin Hart', 'Arena stand-up across the UK', '/music-tickets/kevin-hart-tickets', False),
        ('Andrea Bocelli', 'Classical crossover concert dates', '/music-tickets/andrea-bocelli-tickets', False),
        ('Hamilton', 'West End and touring production', '/music-tickets/hamilton-tickets', False),
        ('Beyonce', 'Headline arena and stadium runs', '/music-tickets/beyonce-tickets', False),
    ]
    for index, (title, body, href, featured) in enumerate(artist_rows, start=1):
        _card(
            artists,
            title,
            index * 10,
            body=body,
            href=href,
            badge='Featured' if featured else '',
        )

    venues = _section(
        page,
        'venues-spotlight',
        70,
        heading='Venues Spotlight',
        subheading='Stadium directory',
        body='Iconic grounds and arenas — browse verified listings for the venues fans search most.',
        cta_label='All venues',
        cta_href='/venues',
    )
    venue_rows = [
        ('Wembley Stadium', 'England internationals, cup finals and major concerts'),
        ('Anfield', 'Liverpool home nights and European atmospheres'),
        ('Old Trafford', 'Manchester United and international friendlies'),
        ('Camp Nou', 'Barcelona home fixtures and major European ties'),
        ('Allianz Arena', 'Bayern Munich and Bundesliga title races'),
        ('O2 Arena', 'Concerts, comedy and family shows in London'),
    ]
    for index, (title, body) in enumerate(venue_rows, start=1):
        slug = title.lower().replace(' ', '-')
        _card(venues, title, index * 10, body=body, href=f'/venues/{slug}')

    cities = _section(
        page,
        'popular-cities',
        75,
        heading='Popular Cities',
        subheading='Tickets by city',
        body=(
            'Heading to a city for a weekend? Browse what is on across football, concerts, sport and entertainment '
            'without jumping between categories.'
        ),
        cta_label='All cities',
        cta_href='/cities',
    )
    city_rows = [
        ('London', '3,200+ events', 'Football, concerts, rugby and NFL at Wembley, the O2 and Premier League grounds'),
        ('Manchester', '1,400+ events', 'Old Trafford, the Etihad and arena shows across Greater Manchester'),
        ('Liverpool', '980+ events', 'Anfield nights, concerts at the M&S Bank Arena and Merseyside sport'),
        ('Barcelona', '760+ events', 'Camp Nou, La Liga fixtures and festival weekends on the Mediterranean'),
        ('Madrid', '720+ events', 'Bernabéu, Atlético and major tennis and concert dates'),
        ('Paris', '690+ events', 'Parc des Princes, Roland Garros and arena entertainment'),
        ('Rome', '540+ events', 'Stadio Olimpico, Serie A and summer festival atmosphere'),
        ('Munich', '510+ events', 'Allianz Arena, Bundesliga and Oktoberfest-season events'),
    ]
    for index, (title, subtitle, body) in enumerate(city_rows, start=1):
        slug = title.lower()
        _card(cities, title, index * 10, subtitle=subtitle, body=body, href=f'/cities/{slug}')

    countries = _section(
        page,
        'popular-countries',
        80,
        heading='Popular Countries',
        subheading='Tickets by country',
        body=(
            'Planning a longer trip? Country browsing groups major competitions, tours and festivals so one destination '
            'can anchor your whole calendar.'
        ),
        cta_label='All countries',
        cta_href='/countries',
    )
    country_rows = [
        ('England', 'Premier League, Wembley finals, concerts and NFL London'),
        ('Spain', 'La Liga, European nights and Grand Prix weekends'),
        ('Italy', 'Serie A, San Siro and Rome\'s Olimpico'),
        ('Germany', 'Bundesliga atmospheres and major arena tours'),
        ('United States', 'NFL, NBA, World Cup 2026 hosts and stadium concerts'),
        ('France', 'Ligue 1, Roland Garros and Parisian arena shows'),
    ]
    for index, (title, body) in enumerate(country_rows, start=1):
        slug = title.lower().replace(' ', '-')
        _card(countries, title, index * 10, body=body, href=f'/countries/{slug}', extra={'cta_label': 'Browse events'})

    reviews = _section(
        page,
        'reviews',
        90,
        heading='What Fans Say About Us',
        subheading='Verified Reviews',
        cta_label='Read on Trustpilot',
        cta_href=TRUSTPILOT_REVIEW_URL,
        extra={
            'rating': '4.0',
            'review_count': 330,
            'source': 'Trustpilot',
            'content_source': 'cms',
            'rating_label': 'Rated 4.0 / 5',
            'cta_label': 'Read on Trustpilot',
            'cta_href': TRUSTPILOT_REVIEW_URL,
        },
    )
    for index, (title, body, author, country, date, stars) in enumerate(FOOTBALL_TICKETS_REVIEWS, start=1):
        _card(
            reviews,
            title,
            index * 10,
            body=body,
            extra=review_item_extra(author, country, date, stars),
        )

    intro = _section(
        page,
        'content-intro',
        95,
        heading='Browse Live Events By Venue, City Or Country',
        subheading='More tickets, your way',
        body=(
            'Not every great night out fits a single category. The More Tickets hub brings together the routes fans use '
            'when they already know where they want to be — a specific stadium, a city break, or a country on the '
            'calendar — alongside the help resources that keep a booking smooth from search to entry.'
        ),
        extra={
            'layout': 'confidence_with_sidecards',
            'body_secondary': (
                'Venue-led browsing suits fans who care about the ground as much as the fixture — from Premier League '
                'nights to award shows and stadium tours. City and country views help when travel dates are fixed, and '
                'quick links to track order, FAQs and contact keep support one click away.'
            ),
            'bullets': [
                'Stadium and arena directory with seating context',
                'City calendars for London, Manchester, Barcelona and more',
                'Country views for England, Spain, Italy and beyond',
                'Track order, FAQs and seller tools in one place',
            ],
            'image_url': _asset('more-tickets/stadium-atmosphere.jpg'),
            'sidecards': [
                {
                    'key': 'promo',
                    'subheading': 'Every live moment',
                    'heading': 'Every Stadium.',
                    'body': (
                        'Compare verified listings by section, delivery method and seller rating before checkout. '
                        'Every order is backed by our 150% money-back guarantee.'
                    ),
                    'image_url': _asset('more-tickets/stadium-atmosphere.jpg'),
                    'image_alt': 'Fans at a live stadium event',
                },
                {
                    'key': 'quick_facts',
                    'subheading': 'More to explore',
                    'heading': 'Quick links',
                    'image_url': _asset('/assets/mosaic-stadium.jpg'),
                    'image_alt': 'Stadium atmosphere',
                    'facts': [
                        'Venues, cities and countries in one hub',
                        'Football, music, sport and festivals cross-listed',
                        'Verified resale listings on every order',
                        '150% money-back guarantee included',
                    ],
                    'badges': [
                        {'icon': 'shield', 'label': '150% ticket guarantee'},
                        {'icon': 'check', 'label': 'Verified sellers'},
                    ],
                    'cta_label': 'Browse venues',
                    'cta_href': '/venues',
                },
            ],
        },
    )
    for index, title in enumerate(
        [
            'Stadium and arena directory with seating context',
            'City calendars for London, Manchester, Barcelona and more',
            'Country views for England, Spain, Italy and beyond',
            'Track order, FAQs and seller tools in one place',
        ],
        start=1,
    ):
        _card(intro, title, index * 10, body='')

    _section(
        page,
        'venue-browse',
        96,
        heading='Find Tickets At The Ground You Want',
        subheading='Browse by venue',
        body=(
            'Search hundreds of stadiums and arenas — from Premier League grounds to concert halls — and compare '
            'verified resale listings for every upcoming fixture or show at that venue.'
        ),
        cta_label='Browse venues',
        cta_href='/venues',
        extra={
            'image_url': _asset('more-tickets/stadium-atmosphere.jpg'),
            'image_badge': 'Stadium directory',
            'image_alt': 'Stadium seats and matchday atmosphere',
        },
    )

    _section(
        page,
        'city-browse',
        97,
        heading='What Is On In Your Destination',
        subheading='Browse by city',
        body=(
            'Planning a weekend away or a business trip? City browsing groups football, concerts, sport and '
            'entertainment so you can see everything on while you are in town — without switching categories.'
        ),
        cta_label='Browse all cities',
        cta_href='/cities',
        extra={
            'body_secondary': (
                'From London and Manchester to Barcelona, Madrid and Rome — each city page lists upcoming events with '
                'verified listings, travel-friendly delivery options and links to the venues hosting them.'
            ),
            'image_url': _asset('/assets/mosaic-concert.jpg'),
            'image_badge': 'City breaks',
            'image_alt': 'City skyline and live events',
        },
    )

    how = _section(
        page,
        'how-to-buy',
        100,
        heading='How To Buy Tickets On 1boxoffice',
        subheading='Simple checkout',
    )
    for index, (title, body) in enumerate(
        [
            (
                'Choose how you want to browse',
                'Start from a venue, city or country — or search a specific event. Each route surfaces verified listings '
                'with seat detail and delivery notes before checkout.',
            ),
            (
                'Create or log in to your account',
                'Register at 1BoxOffice if you are buying for the first time. An account is required to complete checkout '
                'and receive your tickets.',
            ),
            (
                'Compare listings side by side',
                'Filter by section, price and delivery method. Check the venue map or seating notes on the listing before '
                'you commit.',
            ),
            (
                'Review before checkout',
                'Confirm the event, venue and date, check the delivery method and note any age or ID rules for entry.',
            ),
            ('Complete payment', 'All major credit and debit cards are accepted. The 150% money-back guarantee applies automatically.'),
            (
                'Track your order',
                'Follow delivery status through track order. Digital tickets arrive ahead of the event; physical tickets '
                'show dispatch windows on the listing.',
            ),
        ],
        start=1,
    ):
        _card(how, title, index * 10, body=body, extra={'step': index})

    tips = _section(
        page,
        'buying-tips',
        105,
        heading='Tips For Browsing By Venue, City Or Country',
        subheading='Smart buying',
    )
    tip_rows = [
        'Browse by venue when the ground matters more than the opponent — resale demand often tracks the stadium as closely as the fixture.',
        'City browsing helps when travel dates are fixed but the event is flexible.',
        'Prefer mobile and e-ticket listings when travelling internationally — no postal address required.',
        'Check seating maps on venue pages before comparing listings — terminology changes from ground to ground.',
        'Use track order after checkout to confirm delivery timing, especially for physical tickets posted abroad.',
    ]
    for index, body in enumerate(tip_rows, start=1):
        _card(tips, f'Tip {index}', index * 10, body=body)

    delivery = _section(
        page,
        'delivery-entry',
        110,
        heading='Ticket Delivery And Entry',
        subheading='Delivery & entry',
        extra={
            'delivery_table': {
                'columns': ['Delivery type', 'What to check'],
                'rows': [
                    [
                        'Mobile / e-ticket',
                        'Confirm the transfer method and keep your device charged for scanning at the gate',
                    ],
                    [
                        'Physical ticket',
                        'Check the dispatch window — some post only in the final weeks before the event',
                    ],
                    ['Print-at-home', 'Confirm you can print or store the barcode before you travel'],
                    ['Box office collection', 'Bring valid photo ID matching the name on the order'],
                ],
            },
        },
    )
    for index, (title, body) in enumerate(
        [
            ('Mobile / e-ticket', 'Confirm the transfer method and keep your device charged for scanning at the gate'),
            ('Physical ticket', 'Check the dispatch window — some post only in the final weeks before the event'),
            ('Print-at-home', 'Confirm you can print or store the barcode before you travel'),
            ('Box office collection', 'Bring valid photo ID matching the name on the order'),
        ],
        start=1,
    ):
        _card(delivery, title, index * 10, body=body)

    _section(
        page,
        'trust-banner',
        115,
        heading='Your Trusted Source For Live Event Tickets',
        subheading='Buy with confidence',
        body=(
            '1BoxOffice is a verified resale marketplace established in 2006, backed by a 150% money-back guarantee and '
            'vetted sellers — your booking is protected from search to entry.'
        ),
        cta_label='Browse all events',
        cta_href='/events',
        extra={
            'highlights': [
                ('150% money-back guarantee', 'Every order protected, no exceptions.'),
                ('Verified marketplace', 'Every listing checked before it goes live.'),
                ('Secure checkout', 'SSL-encrypted payments, every time.'),
                ('Fan support', 'Help all the way to your seat.'),
            ],
        },
    )

    why = _section(
        page,
        'why-us',
        117,
        heading='Why Fans Choose 1boxoffice For Live Event Tickets',
        subheading='Our Benefits',
        cta_label='Join Now',
        cta_href='/auth/signup',
    )
    for index, (title, body) in enumerate(
        [
            ('20+ Years Online', 'We have been online helping fans for more than 20+ years.'),
            (
                'SSL Secure Checkout',
                'We use high levels of data encryption here and do not share your data with any third party vendors!',
            ),
            (
                'Fast Secure Delivery',
                "All tickets are guaranteed to be delivered on time so you don't miss the events!",
            ),
            ('150% Ticket Guarantee', 'Your tickets are guaranteed no matter what.'),
            (
                'Trusted and Verified Tickets',
                'Providing your audience with a secure and reliable experience.',
            ),
            (
                'Top-rated Support and Transparency',
                'Ensuring clear communication and collaboration.',
            ),
        ],
        start=1,
    ):
        _card(why, title, index * 10, body=body)

    faqs = _section(
        page,
        'faqs',
        120,
        heading='More Tickets Faqs',
        subheading='Help centre',
        body='Answers to the questions fans ask most often about browsing by venue, city and country on 1BoxOffice.',
    )
    faq_rows = [
        (
            'What is the More Tickets hub?',
            'It is a cross-category starting point for browsing by venue, city or country, plus help resources like track '
            'order, FAQs and contact support.',
        ),
        (
            'How do I browse tickets by venue?',
            'Open the Venues directory to search hundreds of stadiums and arenas. Each venue page lists upcoming fixtures '
            'and shows with verified resale listings.',
        ),
        (
            'Can I find events in a specific city?',
            'Yes. The Cities section groups popular destinations so you can see what is on when you are visiting.',
        ),
        (
            'How do I track my order?',
            'Use the Track Order page after checkout. You will see delivery status and can manage your booking through to entry.',
        ),
        (
            'Is every listing verified?',
            'Yes. Every order is covered by our 150% money-back guarantee if the ticket fails to grant entry.',
        ),
        (
            'Can I sell spare tickets here?',
            'Yes. Visit Sell Tickets to list verified inventory with fast payouts and vetted buyers.',
        ),
    ]
    for index, (title, body) in enumerate(faq_rows, start=1):
        _card(faqs, title, index * 10, body=body)

    _section(
        page,
        'closing-cta',
        130,
        heading='Start Anywhere.',
        subheading='Every live moment',
        body=(
            'Whether you begin from a stadium, a city break or a help link, every route leads to verified listings backed '
            'by our 150% money-back guarantee.'
        ),
        cta_label='Browse by venue',
        cta_href='/venues',
        extra={'secondary_cta_label': 'Browse all cities', 'secondary_cta_href': '/cities'},
    )

    return page
