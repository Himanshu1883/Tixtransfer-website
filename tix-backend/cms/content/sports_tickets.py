from __future__ import annotations

from cms.models import PageSection, SitePage
from cms.content.core import TRUSTPILOT_REVIEW_URL, _asset, _card, _section
from cms.content.reviews import FOOTBALL_TICKETS_REVIEWS, review_item_extra

SPORTS_TICKETS_SECTION_KEYS = [
    'hero',
    'upcoming-fixtures',
    'popular-competitions',
    'stats',
    'major-leagues',
    'tournaments',
    'reviews',
    'faqs-highlight',
    'no-membership',
    'browse-categories',
    'major-tournaments',
    'ticket-prices',
    'ticket-types',
    'delivery-entry',
    'how-to-buy',
    'buying-tips',
    'international-fans',
    'trust-banner',
    'faqs',
    'related-pages',
    'why-us',
]

_SPORTS_EDITORIAL_SECTION_KEYS = (
    'reviews',
    'faqs-highlight',
    'no-membership',
    'browse-categories',
    'major-tournaments',
    'ticket-prices',
    'ticket-types',
    'delivery-entry',
    'how-to-buy',
    'buying-tips',
    'international-fans',
    'trust-banner',
    'faqs',
    'related-pages',
    'why-us',
)

_SPORTS_CATEGORY_ROWS = [
    (
        'Formula 1',
        'Motorsport',
        'Buy Formula 1 tickets for every Grand Prix on the calendar. From Silverstone to Monaco, compare verified '
        'listings for race day, qualifying and hospitality packages.',
        '/f1-tickets',
    ),
    (
        'Tennis',
        'Grand Slams & tours',
        'Secure tennis tickets for Wimbledon, the US Open, Roland Garros and the Australian Open. Centre Court, '
        'Arthur Ashe and more — verified sellers, guaranteed delivery.',
        '/sports-tickets/tennis-tickets',
    ),
    (
        'Boxing',
        'Fight night',
        'Find boxing tickets for world title fights, arena showdowns and Las Vegas main events. Compare ringside, '
        'floor and upper-tier listings before fight night.',
        '/sports-tickets/boxing-tickets',
    ),
    (
        'NFL',
        'American football',
        'Buy NFL tickets for London Games, the Super Bowl and regular-season matchups. Wembley, Tottenham Hotspur '
        'Stadium and US stadiums — verified listings on every order.',
        '/sports-tickets/nfl-tickets',
    ),
    (
        'Rugby',
        'Union & internationals',
        'Browse rugby tickets for the Six Nations, Autumn Internationals and Rugby World Cup. Twickenham, Aviva '
        'Stadium, Stade de France and more.',
        '/sports-tickets/rugby-tickets',
    ),
    (
        'Cricket',
        'Tests, ODIs & T20',
        "Get cricket tickets for The Ashes, ICC World Cup and T20 fixtures. Lord's, The Oval, Old Trafford and "
        'international venues worldwide.',
        '/sports-tickets/cricket-tickets',
    ),
    (
        'LA 2028',
        'Olympic Games',
        'Plan ahead for the Los Angeles 2028 Olympic Games. Buy verified tickets for athletics, swimming, '
        'gymnastics, basketball and every sport across LA venues.',
        '/sports-tickets/la-2028-tickets',
    ),
    (
        'Basketball',
        'Courtside action',
        'Buy basketball tickets for EuroLeague, FIBA World Cup and international fixtures. Compare verified '
        'listings for the biggest games on the calendar.',
        '/sports-tickets/basketball-tickets',
    ),
    (
        'Motorsports',
        'Beyond Formula 1',
        'Browse motorsports tickets for MotoGP, WEC Le Mans, IndyCar and endurance racing. Verified listings for '
        "the world's greatest circuits.",
        '/sports-tickets/motorsports-tickets',
    ),
    (
        'NBA',
        'Global games',
        'Secure NBA tickets for London Games, Paris showcases and the NBA Finals. Verified resale listings for the '
        "world's premier basketball league.",
        '/sports-tickets/nba-tickets',
    ),
    (
        'UFC',
        'Mixed martial arts',
        'Find UFC tickets for London, Las Vegas and Abu Dhabi fight nights. Compare floor, lower bowl and '
        'hospitality packages before fight week.',
        '/sports-tickets/ufc-tickets',
    ),
    (
        'Wrestling',
        'WWE & AEW',
        'Get wrestling tickets for WrestleMania, Royal Rumble and AEW All In. Verified listings for the biggest '
        'nights in sports entertainment.',
        '/sports-tickets/wrestling-tickets',
    ),
]

_BROWSE_CATEGORY_ROWS = [
    (
        'Formula 1',
        'Grand Prix weekends from Monaco and Silverstone to Abu Dhabi — practice, qualifying and race day.',
        '/f1-tickets',
    ),
    (
        'Motorsports',
        'MotoGP, WEC Le Mans, IndyCar and endurance racing beyond the F1 calendar.',
        '/sports-tickets/motorsports-tickets',
    ),
    (
        'Rugby',
        'Six Nations, Rugby World Cup, autumn internationals and club fixtures worldwide.',
        '/sports-tickets/rugby-tickets',
    ),
    (
        'Cricket',
        'The Ashes, ICC World Cup, Indian Premier League and international Test series.',
        '/sports-tickets/cricket-tickets',
    ),
    (
        'Tennis',
        'Wimbledon, the US Open, Roland Garros and the Australian Open — every Grand Slam.',
        '/sports-tickets/tennis-tickets',
    ),
    (
        'Basketball',
        'EuroLeague, FIBA World Cup and international fixtures on hardwood courts.',
        '/sports-tickets/basketball-tickets',
    ),
    (
        'NBA',
        "London Games, Paris showcases and the NBA Finals — the world's premier league.",
        '/sports-tickets/nba-tickets',
    ),
    (
        'NFL',
        'NFL London Games, the Super Bowl and the International Series across Europe.',
        '/sports-tickets/nfl-tickets',
    ),
    (
        'Boxing',
        'Title fights, Las Vegas nights and arena cards from Anthony Joshua to Canelo Álvarez.',
        '/sports-tickets/boxing-tickets',
    ),
    (
        'UFC',
        'Fight nights in London, Las Vegas and Abu Dhabi — floor seats to hospitality packages.',
        '/sports-tickets/ufc-tickets',
    ),
    (
        'Wrestling',
        "WWE WrestleMania, Royal Rumble and AEW All In — sports entertainment's biggest nights.",
        '/sports-tickets/wrestling-tickets',
    ),
]

_TICKET_TYPE_ROWS = [
    ('Single-session', 'One match, race or session only', 'Fans attending one day or one event'),
    (
        'Weekend / multi-day pass',
        'Access across practice, qualifying and race — or multiple Olympic sessions',
        'Full event experience',
    ),
    (
        'General admission',
        'Open viewing areas without a reserved seat',
        'Flexible trackside or festival-style access',
    ),
    (
        'Reserved seating',
        'Named seat in a grandstand, court or arena section',
        'Guaranteed spot for the session',
    ),
    (
        'Hospitality package',
        'Premium seat plus lounge, catering or paddock access',
        'Corporate entertainment and special occasions',
    ),
    (
        'Away / fan zone allocation',
        'Designated supporter section at away fixtures',
        'International and travelling fans',
    ),
]


def _purge_stale_sports_sections(page: SitePage) -> None:
    PageSection.objects.filter(page=page, key__in=_SPORTS_EDITORIAL_SECTION_KEYS).delete()


def seed_sports_tickets_page() -> SitePage:
    from cms.hub_slugs import reclaim_slug_for_hub

    reclaim_slug_for_hub('sports-tickets')
    page, _ = SitePage.objects.update_or_create(
        slug='sports-tickets',
        defaults={
            'title': 'Sports Tickets',
            'page_type': SitePage.TYPE_CATEGORY_HUB,
            'is_published': True,
            'seo_title': 'Sports Tickets Online 2025/2026 | Buy & Sell | 1BoxOffice',
            'seo_description': (
                'Buy verified sports tickets for Formula 1, tennis, NFL, rugby, cricket, boxing and more. '
                'Every order is 150% guaranteed.'
            ),
            'extra': {
                'catalog_nav_slug': 'sports-tickets',
                'breadcrumbs': [
                    {'label': 'Home', 'href': '/'},
                    {'label': 'Sports', 'href': '/sports-tickets'},
                ],
            },
        },
    )

    _section(
        page,
        'hero',
        10,
        heading='Sports Tickets',
        subheading='Beyond football',
        extra={
            'search_placeholder': 'Search sport, event or venue…',
            'search_endpoint': '/api/search/',
            'heading_tag': 'h1',
            'subheading_tag': 'p',
        },
    )
    _section(
        page,
        'upcoming-fixtures',
        20,
        heading='Upcoming Sports Events',
        subheading='All Sports',
        cta_label='View all events',
        cta_href='/events',
        extra={
            'source': 'catalog',
            'limit': 30,
            'layout': 'events_with_sidecard',
            'sidecard': {
                'subheading': 'Live sport',
                'heading': 'Sports Tickets',
                'body': (
                    'Browse verified tickets for Formula 1, tennis, rugby, cricket, boxing and NFL events worldwide.'
                ),
                'body_secondary': (
                    'Every order on 1BoxOffice is covered by our 150% money-back guarantee.'
                ),
                'background_image_url': _asset('/assets/mosaic-stadium.jpg'),
            },
        },
    )
    _section(
        page,
        'popular-competitions',
        30,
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
        40,
        heading='',
        subheading='',
        extra={'source': 'catalog', 'layout': 'stat_row'},
    )

    _purge_stale_sports_sections(page)

    categories = _section(
        page,
        'major-leagues',
        50,
        heading='Sports Categories',
        subheading='Browse by sport',
        body='From Grand Prix weekends to Grand Slam finals — find verified tickets across every major sport.',
        extra={'layout': 'category_cards', 'source': 'cms'},
    )
    for index, (title, subtitle, body, href) in enumerate(_SPORTS_CATEGORY_ROWS, start=1):
        _card(
            categories,
            title,
            index * 10,
            subtitle=subtitle,
            body=body,
            href=href,
            extra={'cta_label': 'Browse tickets'},
        )

    _section(
        page,
        'tournaments',
        60,
        heading='Top Sports Events',
        subheading='Event directory',
        body=(
            'Browse Formula 1 Grands Prix, LA 2028 Olympic sports, major football leagues and rugby tournaments — '
            'jump straight to verified ticket listings where routes exist.'
        ),
        extra={
            'source': 'catalog',
            'layout': 'tournaments_accordion',
            'accordion_label': 'Events',
        },
    )

    reviews = _section(
        page,
        'reviews',
        70,
        heading='What Football Fans Say About Us',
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
    for index, (title, body, author, country, date, stars) in enumerate(FOOTBALL_TICKETS_REVIEWS, start=1):
        _card(
            reviews,
            title,
            index * 10,
            body=body,
            extra=review_item_extra(author, country, date, stars),
        )

    faqs_highlight = _section(
        page,
        'faqs-highlight',
        75,
        heading='Sports Tickets Faqs',
        subheading='Help centre',
        extra={
            'image_url': _asset('/assets/mosaic-stadium.jpg'),
            'image_alt': 'Sports fans at a live stadium event',
        },
    )
    for index, (title, body) in enumerate(
        [
            (
                'Are sports tickets on 1BoxOffice guaranteed?',
                'Every order is covered by our 150% money-back guarantee. If your ticket fails to grant entry, you '
                'receive a full refund plus 50% compensation.',
            ),
            (
                'When is the best time to buy sports tickets?',
                'Booking early gives you the widest choice. Prices typically rise in the final fortnight before major events.',
            ),
            (
                'Can I buy tickets for international sports events?',
                'Yes — 1BoxOffice lists verified resale tickets for events worldwide, with delivery options that work '
                'internationally.',
            ),
            (
                'What delivery methods are available?',
                'Most listings offer mobile transfer or e-tickets. Physical delivery and collection options are shown on '
                'each listing.',
            ),
        ],
        start=1,
    ):
        _card(faqs_highlight, title, index * 10, body=body)

    confidence = _section(
        page,
        'no-membership',
        80,
        heading='Buy Sports Tickets With Confidence',
        subheading='Sports tickets, your way',
        body=(
            '1BoxOffice connects buyers to sporting events across the world — from Formula 1 Grands Prix and Grand Slam '
            'tennis to NFL London Games, rugby internationals and LA 2028 Olympic sessions. Compare verified resale '
            'listings by seat category, session type and delivery method before you book, with every order backed by '
            'our 150% money-back guarantee.'
        ),
        extra={
            'layout': 'confidence_with_sidecards',
            'sidecards': [
                {
                    'key': 'promo',
                    'subheading': 'Live sport',
                    'heading': 'Every Arena.',
                    'body': (
                        'Compare verified listings by grandstand, court, session and delivery method before checkout. '
                        'Every order is backed by our 150% money-back guarantee.'
                    ),
                    'image_url': _asset('/assets/mosaic-stadium.jpg'),
                    'image_alt': 'Sports fans at a live stadium event',
                    'cta_label': 'Browse sports',
                    'cta_href': '/sports-tickets',
                },
                {
                    'key': 'quick_facts',
                    'subheading': 'Live sport',
                    'heading': 'Quick facts',
                    'image_url': _asset('/assets/mosaic-stadium.jpg'),
                    'image_alt': 'Sports tickets',
                    'facts': [
                        'Formula 1, tennis, rugby, cricket, boxing and NFL',
                        'LA 2028 Olympic sessions across LA venues',
                        'Verified resale listings on every order',
                        '150% money-back guarantee included',
                    ],
                    'badges': [
                        {'icon': 'shield', 'label': '150% ticket guarantee'},
                        {'icon': 'ticket', 'label': 'From £65'},
                    ],
                    'cta_label': 'Browse sports',
                    'cta_href': '/sports-tickets',
                },
            ],
        },
    )

    browse = _section(
        page,
        'browse-categories',
        90,
        heading='Sports Categories',
        subheading='Browse sports',
        body=(
            'From Grand Prix weekends to Grand Slam finals — explore verified tickets across every major sport on '
            '1BoxOffice.'
        ),
        extra={'layout': 'category_grid', 'source': 'cms'},
    )
    for index, (title, body, href) in enumerate(_BROWSE_CATEGORY_ROWS, start=1):
        _card(
            browse,
            title,
            index * 10,
            body=body,
            href=href,
            extra={'cta_label': 'Browse tickets'},
        )

    major = _section(
        page,
        'major-tournaments',
        100,
        heading='Major Tournaments And Competitions',
        subheading='Marquee events',
        body=(
            'The fixtures that define the sporting calendar — compare verified listings for the tournaments fans '
            'travel furthest to attend.'
        ),
        extra={'source': 'cms'},
    )
    for index, (title, body, href) in enumerate(
        [
            (
                'World Cup 2026',
                '48 teams, 104 matches across the United States, Mexico and Canada — knockout ties at the hardest '
                'venues to secure.',
                '/sports-tickets/world-cup-2026-tickets',
            ),
            (
                'Rugby World Cup 2027',
                'The pinnacle of international rugby — pool stages and knockout rounds with global travel demand.',
                '/sports-tickets/rugby-world-cup-2027-tickets',
            ),
            (
                'Premier League',
                "380 fixtures each season — marquee visits and title-race weekends at England's biggest grounds.",
                '/premier-league-tickets',
            ),
        ],
        start=1,
    ):
        _card(major, title, index * 10, body=body, href=href)

    _section(
        page,
        'ticket-prices',
        110,
        heading='What Drives Sports Ticket Prices',
        subheading='Pricing factors',
        body=(
            'Sports ticket prices move with demand, capacity and how close you are to the action. A sold-out Grand Prix '
            'weekend behaves very differently from a midweek tennis session — and Olympic finals carry premiums that '
            'group-stage heats do not. Use the table below as a guide when comparing verified listings.'
        ),
        extra={
            'footnote': (
                'Data sourced from venue and competition event information and 1BoxOffice marketplace listings.'
            ),
            'pricing_table': {
                'columns': ['Category / tier', 'Typical position', 'What you get', 'Relative price'],
                'rows': [
                    [
                        'Category 4 / upper tier',
                        'Furthest from the action',
                        'Standard entry with a distant sightline',
                        'Lowest entry point',
                    ],
                    [
                        'Category 3',
                        'Mid-tier seating',
                        'Solid view at most venues and circuits',
                        'Mid-range',
                    ],
                    [
                        'Category 2',
                        'Lower bowl / mid grandstand',
                        'Closer sightlines and better atmosphere',
                        'Upper mid-range',
                    ],
                    [
                        'Category 1 / premium',
                        'Near the action',
                        'Best standard seats at the venue',
                        'High demand',
                    ],
                    [
                        'Hospitality / VIP',
                        'Lounges and suites',
                        'Premium seating plus catering, lounge access or paddock entry',
                        'Top tier — often £500–£5,000+',
                    ],
                ],
            },
        },
    )

    ticket_types = _section(
        page,
        'ticket-types',
        120,
        heading='Sports Ticket Types Explained',
        subheading='Ticket guide',
        extra={
            'kicker': 'Ticket types',
            'image_url': _asset('/assets/mosaic-stadium.jpg'),
            'image_alt': 'Sports event atmosphere',
            'types_table': {
                'columns': ['Ticket type', 'What you get', 'Typical use'],
                'rows': [list(row) for row in _TICKET_TYPE_ROWS],
            },
        },
    )
    for index, (title, covers, appeal) in enumerate(_TICKET_TYPE_ROWS, start=1):
        _card(ticket_types, title, index * 10, body=covers, extra={'typical_use': appeal})

    delivery = _section(
        page,
        'delivery-entry',
        130,
        heading='Sports Ticket Delivery And Entry',
        subheading='Delivery & entry',
        extra={
            'delivery_table': {
                'columns': ['Delivery type', 'How it works', 'When you receive tickets'],
                'rows': [
                    [
                        'Mobile transfer',
                        'Tickets sent to your email or venue app for scan-at-gate entry',
                        'Usually 24–72 hours before the event',
                    ],
                    [
                        'E-ticket (PDF)',
                        'Digital file to show on your phone or print at home',
                        '1–5 days before the event',
                    ],
                    [
                        'Physical delivery',
                        'Courier to your address — check listing for supported regions',
                        '5–14 days before the event',
                    ],
                    [
                        'Collection near venue',
                        'Pick-up point instructions sent before match or race day',
                        'Day before or day of the event',
                    ],
                ],
            },
        },
    )
    for index, (title, how, when) in enumerate(
        [
            (
                'Mobile transfer',
                'Tickets sent to your email or venue app for scan-at-gate entry',
                'Usually 24–72 hours before the event',
            ),
            (
                'E-ticket (PDF)',
                'Digital file to show on your phone or print at home',
                '1–5 days before the event',
            ),
            (
                'Physical delivery',
                'Courier to your address — check listing for supported regions',
                '5–14 days before the event',
            ),
            (
                'Collection near venue',
                'Pick-up point instructions sent before match or race day',
                'Day before or day of the event',
            ),
        ],
        start=1,
    ):
        _card(delivery, title, index * 10, body=how, extra={'when': when})

    how = _section(
        page,
        'how-to-buy',
        140,
        heading='How To Buy Sports Tickets On 1boxoffice',
        subheading='Simple checkout',
    )
    for index, (title, body) in enumerate(
        [
            (
                'Choose your sport or event',
                'Open the sports tickets hub on 1BoxOffice and select the category you want — Formula 1, tennis, rugby, '
                'NFL or any other sport on the calendar.',
            ),
            (
                'Pick the fixture or session',
                'Browse upcoming events and open the Grand Prix, match, fight or Olympic session that fits your dates. '
                'Each listing shows the session, seat area and current price.',
            ),
            (
                'Create or log in',
                'Register for a new account or sign in. An account is required to complete checkout and receive your tickets.',
            ),
            (
                'Compare listings',
                'Review seat location, quantity available and delivery method side by side. Use category guides to '
                'understand typical price ranges for your chosen event.',
            ),
            (
                'Select your tickets',
                'Choose the listing that matches your budget and viewing preference — general admission, reserved seating '
                'or a hospitality package.',
            ),
            (
                'Review at checkout',
                'Confirm the date, session, seat area and delivery method. Check travel plans align with the event schedule.',
            ),
            (
                'Complete payment',
                'Pay securely by card. The 150% money-back guarantee applies automatically — if your ticket fails to '
                'grant entry, you receive a full refund plus 50% compensation.',
            ),
            (
                'Receive and track',
                'Digital tickets arrive ahead of the event. Track your order status through your account and download '
                'tickets before you travel.',
            ),
        ],
        start=1,
    ):
        _card(how, title, index * 10, body=body, extra={'step': index})

    tips = _section(
        page,
        'buying-tips',
        150,
        heading='Tips For Finding Better-Value Sports Tickets',
        subheading='Smart buying',
    )
    for index, body in enumerate(
        [
            'Book early for marquee events — Monaco, Wimbledon, Super Bowl and Olympic finals sell out fastest and resale prices climb sharply',
            'Weekend passes often offer better value than buying individual sessions separately at F1 and multi-day tournaments',
            'Compare seat maps before checkout — a corner grandstand can deliver more action than start/finish for the same price',
            'Check whether tickets are seated together when buying for a group',
            'Prefer mobile and e-ticket listings when travelling internationally — no postal address required',
            'Watch pricing across the cycle — listings can soften once the initial on-sale rush settles',
            'Buy from listings with clear seat detail and delivery notes to avoid last-minute uncertainty at the gate',
        ],
        start=1,
    ):
        _card(tips, f'Tip {index}', index * 10, body=body)

    _section(
        page,
        'international-fans',
        160,
        heading='Sports Tickets For International Fans',
        subheading='Travelling fans',
        body=(
            'Travelling in for a sporting event adds moving parts, and delivery is the one to plan around first. Mobile and '
            'e-ticket listings suit international buyers best because they do not depend on a postal address, while physical '
            'tickets need a dispatch window that lines up with your arrival.\n\n'
            'Whether you are flying in for an F1 weekend, a Grand Slam final or an NFL London Game, compare delivery options '
            'on each listing before you commit. Carry valid photo ID matching the name on the order for entry and collection, '
            'and allow extra travel time between venues when planning Olympic sessions across the Los Angeles region.'
        ),
        extra={
            'plan_label': 'Plan your trip',
            'image_url': _asset('/assets/mosaic-stadium.jpg'),
            'image_alt': 'International sports fans at a live event',
        },
    )

    _section(
        page,
        'trust-banner',
        170,
        heading='Your Trusted Source For Sports Tickets',
        subheading='Buy with confidence',
        body=(
            '1BoxOffice is a verified resale marketplace established in 2006, backed by a 150% money-back guarantee and '
            'vetted sellers — your sports booking is protected from search to entry.'
        ),
        cta_label='Browse sports',
        cta_href='/sports-tickets',
        extra={
            'highlights': [
                {'title': '150% money-back guarantee', 'body': 'Every order protected, no exceptions.'},
                {'title': 'Verified marketplace', 'body': 'Every listing checked before it goes live.'},
                {'title': 'Secure checkout', 'body': 'SSL-encrypted payments, every time.'},
                {'title': 'Fan support', 'body': 'Help all the way to your seat.'},
            ],
        },
    )

    faqs = _section(
        page,
        'faqs',
        180,
        heading='Sports Tickets Faqs',
        subheading='Help centre',
        body=(
            'Answers to the questions fans ask most often about buying, pricing, delivery and entry for sports events on '
            '1BoxOffice.'
        ),
        extra={
            'image_url': _asset('/assets/mosaic-stadium.jpg'),
            'image_alt': 'Sports event atmosphere',
            'footnote': (
                'Data sourced from venue and competition event information and 1BoxOffice marketplace listings.'
            ),
        },
    )
    faq_rows = [
        (
            'Are sports tickets on 1BoxOffice guaranteed?',
            'Every order is covered by our 150% money-back guarantee. If your ticket fails to grant entry, you receive a full refund plus 50% compensation.',
        ),
        (
            'When is the best time to buy sports tickets?',
            'Booking early gives you the widest choice. Prices typically rise in the final fortnight before major events such as Grand Prix weekends, Grand Slam finals and knockout rounds.',
        ),
        (
            'Can I buy tickets for international sports events?',
            'Yes — 1BoxOffice lists verified resale tickets for events worldwide, with delivery options that work internationally including mobile transfer and e-tickets.',
        ),
        (
            'What delivery methods are available for sports tickets?',
            'Most listings offer mobile transfer or e-tickets. Physical delivery and collection options are shown on each listing before checkout.',
        ),
        (
            'How do F1 weekend tickets work?',
            'Most Formula 1 tickets are sold as single-session passes or full weekend passes covering practice, qualifying and race day. Each listing states exactly which sessions are included.',
        ),
        (
            'Can I buy LA 2028 Olympic tickets on 1BoxOffice?',
            'Yes — browse athletics, swimming, gymnastics and every sport on the LA 2028 hub. Verified resale listings appear once sessions sell through primary allocation.',
        ),
        (
            'What is the difference between Category A, B and C at Olympic sessions?',
            'Categories reflect seat location and sightline. Category A is closest to the action; Category C is upper tier. Resale prices scale accordingly — finals carry the largest premiums.',
        ),
        (
            'Are NFL London Game tickets available?',
            'Yes — compare verified listings for NFL London Games and the International Series. Mobile delivery suits international buyers travelling to the UK.',
        ),
        (
            'Can I buy rugby and cricket tickets for away fixtures?',
            'Yes — browse Six Nations, Rugby World Cup, The Ashes and ICC events. Check whether listings specify a fan zone or away allocation where relevant.',
        ),
        (
            'Do sports tickets include hospitality?',
            'Standard listings cover entry and reserved seating where stated. Hospitality and VIP packages — Paddock Club, lounge access or suite packages — are listed separately with full inclusions shown.',
        ),
        (
            'Can I buy tickets for a group?',
            'Yes — filter by quantity and check that listings confirm seats together. Buying from a single listing keeps your party in the same block.',
        ),
        (
            'What happens if an event is postponed or cancelled?',
            'If an event is cancelled without a replacement, our guarantee applies. For postponements, sellers typically honour tickets for the rescheduled date — check listing terms at checkout.',
        ),
        (
            'How do I know my sports tickets are legitimate?',
            'Every listing on 1BoxOffice comes from verified sellers. Our 150% money-back guarantee protects you if a ticket fails to grant entry on the day.',
        ),
        (
            'Can I sell sports tickets I no longer need?',
            'Yes — list tickets through our sell tickets page. Verified sellers can reach buyers worldwide for F1, tennis, rugby, NFL and every sport on the calendar.',
        ),
        (
            'Which sports events are hardest to get tickets for?',
            'Monaco and Singapore Grands Prix, Wimbledon Centre Court, Super Bowl, Olympic opening ceremony and Rugby World Cup knockout rounds typically sell out fastest and command the highest resale premiums.',
        ),
    ]
    for index, (title, body) in enumerate(faq_rows, start=1):
        _card(faqs, title, index * 10, body=body)

    related = _section(
        page,
        'related-pages',
        190,
        heading='Related Pages',
        subheading='Explore more',
        extra={'source': 'cms'},
    )
    for index, (title, body, href) in enumerate(
        [
            (
                'Music & show tickets',
                'Concerts, comedy, theatre and festivals from arena tours to West End runs.',
                '/music-show-tickets',
            ),
            (
                'Event tickets by city',
                'Browse live events in London, Paris, New York and destinations worldwide.',
                '/events-by-city',
            ),
        ],
        start=1,
    ):
        _card(related, title, index * 10, body=body, href=href)

    why = _section(
        page,
        'why-us',
        200,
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

    return page
