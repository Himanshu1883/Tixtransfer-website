from __future__ import annotations

from cms.models import PageSection, SitePage
from cms.content.core import _asset, _card, _section
from cms.content.reviews import MUSIC_SHOW_TICKETS_REVIEWS, review_item_extra

MUSIC_SHOW_TICKETS_SECTION_KEYS = [
    'hero',
    'upcoming-fixtures',
    'stats',
    'teams',
    'major-leagues',
    'tournaments',
    'reviews',
    'no-membership',
    'ticket-prices',
    'ticket-types',
    'delivery-entry',
    'how-to-buy',
    'buying-tips',
    'international-fans',
    'trust-banner',
    'why-us',
]

# Legacy / removed sections (football copy-paste or superseded by Vercel music hub).
_MUSIC_OBSOLETE_SECTION_KEYS = (
    'football-history',
    'match-types',
    'featured-fixtures',
    'popular-competitions',
    'hospitality',
    'season-calendar',
    'live-music-history',
    'show-types',
    'faqs',
)

_MUSIC_EDITORIAL_SECTION_KEYS = (
    'reviews',
    'no-membership',
    'ticket-prices',
    'ticket-types',
    'delivery-entry',
    'how-to-buy',
    'buying-tips',
    'international-fans',
    'trust-banner',
    'why-us',
)


def _purge_stale_music_sections(page: SitePage) -> None:
    PageSection.objects.filter(
        page=page,
        key__in=_MUSIC_OBSOLETE_SECTION_KEYS + _MUSIC_EDITORIAL_SECTION_KEYS,
    ).delete()


def seed_music_show_tickets_page() -> SitePage:
    from cms.hub_slugs import reclaim_slug_for_hub

    reclaim_slug_for_hub('music-show-tickets')
    page, _ = SitePage.objects.update_or_create(
        slug='music-show-tickets',
        defaults={
            'title': 'Music & Show Tickets',
            'page_type': SitePage.TYPE_CATEGORY_HUB,
            'is_published': True,
            'seo_title': 'Music & Show Tickets Online 2025/2026 | Buy & Sell | 1BoxOffice',
            'seo_description': (
                'Buy verified music, concert and show tickets for concerts, comedy, theatre and festivals. '
                'Every order is 150% guaranteed.'
            ),
            'extra': {
                'catalog_nav_slug': 'music-show-tickets',
                'breadcrumbs': [
                    {'label': 'Home', 'href': '/'},
                    {'label': 'Music & Show Tickets', 'href': '/music-tickets'},
                ],
            },
        },
    )
    _section(
        page,
        'hero',
        10,
        heading='Music & show tickets',
        subheading='Live on stage',
        extra={
            'search_placeholder': 'Search artist, show or venue…',
            'search_endpoint': '/api/search/',
            'heading_tag': 'h1',
            'subheading_tag': 'p',
        },
    )
    _section(
        page,
        'upcoming-fixtures',
        20,
        heading='Music & Show Events',
        subheading='Upcoming Shows',
        cta_label='View all events',
        cta_href='/events',
        extra={
            'source': 'catalog',
            'limit': 48,
            'layout': 'events_with_sidecard',
            'sidecard': {
                'subheading': 'Live on stage',
                'heading': 'Music & Show Tickets',
                'body': (
                    '1BoxOffice connects buyers to major concerts and shows, with listings that let you compare seats '
                    'and packages from verified sellers.'
                ),
                'body_secondary': (
                    'Demand for marquee nights runs high. A resale marketplace gives you a route in when a show has '
                    'already sold through official channels.'
                ),
                'background_image_url': _asset('/assets/mosaic-concert.jpg'),
            },
        },
    )
    _section(
        page,
        'stats',
        30,
        heading='',
        subheading='',
        extra={'source': 'catalog', 'layout': 'stat_row'},
    )
    _section(
        page,
        'teams',
        40,
        heading='Popular artists & performers',
        subheading='The biggest names',
        body=(
            'Some names drive the calendar on their own, from stadium pop to classical crossover and arena comedy. '
            'Compare listings for the most in-demand acts.'
        ),
        cta_label='Browse all shows',
        cta_href='/music-tickets',
        extra={'source': 'catalog', 'limit': 32},
    )
    _section(
        page,
        'major-leagues',
        50,
        heading='Browse Music & Shows',
        subheading='Browse by show type',
        body=(
            'The category spans every kind of live night out. Start from the type of show you want — festivals, '
            'comedy, theatre, dance or award ceremonies.'
        ),
        extra={'source': 'catalog', 'limit': 6},
    )
    _section(
        page,
        'tournaments',
        60,
        heading='Popular Artists & Performers',
        subheading='All performers',
        extra={
            'source': 'catalog',
            'layout': 'music_categories_accordion',
            'accordion_label': 'Artists',
        },
    )

    _purge_stale_music_sections(page)

    reviews = _section(
        page,
        'reviews',
        70,
        heading='What Concert-Goers Say About Us',
        subheading='Verified Reviews',
        extra={
            'rating': '4.0',
            'review_count': 330,
            'source': 'Trustpilot',
            'content_source': 'cms',
            'rating_label': 'Rated 4.0 / 5',
            'cta_label': 'Read on Trustpilot',
        },
    )
    for index, (title, body, author, country, date, stars) in enumerate(MUSIC_SHOW_TICKETS_REVIEWS, start=1):
        _card(
            reviews,
            title,
            index * 10,
            body=body,
            extra=review_item_extra(author, country, date, stars),
        )

    confidence = _section(
        page,
        'no-membership',
        80,
        heading='Buy Music & Show Tickets With Confidence',
        subheading='Music & show tickets, your way',
        body=(
            '1BoxOffice connects buyers to the biggest concerts and shows across the world, with listings that let you '
            'weigh seats, standing areas and packages side by side. For a single artist or a specific night, the concert '
            'tickets catalogue drills into individual tours from the same verified sellers.'
        ),
        extra={
            'layout': 'confidence_with_sidecards',
            'body_secondary': (
                'Demand for the marquee nights runs high. The best seats and standing spots clear fast when a major name '
                'announces a run, often before general sale settles. A resale marketplace gives you a route in when a '
                'show has already sold through its own channels.'
            ),
            'sidecards': [
                {
                    'key': 'promo',
                    'subheading': 'Live on stage',
                    'heading': 'Lights Up.',
                    'body': (
                        'Compare verified listings by section, standing area and delivery method before checkout. '
                        'Every order is backed by our 150% money-back guarantee.'
                    ),
                    'image_url': _asset('/assets/mosaic-concert.jpg'),
                    'image_alt': 'Live concert atmosphere',
                },
                {
                    'key': 'quick_facts',
                    'subheading': 'Live on stage',
                    'heading': 'Quick facts',
                    'image_url': _asset('/assets/mosaic-stadium.jpg'),
                    'image_alt': 'Concert crowd',
                    'facts': [
                        'Concerts, comedy, theatre and festivals in one place',
                        'Seated, standing and VIP packages compared side by side',
                        'Verified resale listings on every order',
                        '150% money-back guarantee included',
                    ],
                    'badges': [
                        {'icon': 'shield', 'label': '150% ticket guarantee'},
                        {'icon': 'ticket', 'label': 'From £65'},
                    ],
                    'cta_label': 'Browse events',
                    'cta_href': '/events',
                },
            ],
        },
    )
    for index, title in enumerate(
        [
            'Stadium tours, arena shows and West End runs',
            'Seated, standing and VIP packages compared',
            'Mobile, e-ticket and physical delivery options',
            'Verified sellers with guaranteed entry',
        ],
        start=1,
    ):
        _card(confidence, title, index * 10, body='')

    _section(
        page,
        'ticket-prices',
        90,
        heading='What Drives Music & Show Ticket Prices',
        subheading='Pricing factors',
        body=(
            'Pricing is not random. Five factors do most of the work: the profile of the act, the size of the venue, '
            'whether you want a seat or a standing spot, how hot the run is and whether a package adds VIP extras. '
            'A sold-out stadium tour behaves very differently from a midweek club gig. Because a single show can list '
            'everything from the balcony to the standing floor at once, direct comparison is the sharpest tool a buyer has.'
        ),
        extra={
            'intro': (
                'The table below shows how the common ticket types tend to sit against one another. Exact figures shift '
                'by act, seat and how late in the cycle you are buying.'
            ),
            'footnote': (
                'Prices reflect typical resale positions and may change as demand and availability shift closer to the show.'
            ),
            'pricing_table': {
                'columns': ['Ticket type', 'Relative price position', 'Best for', 'Notes'],
                'rows': [
                    [
                        'Upper tier / balcony',
                        'Lower entry point',
                        'Budget-conscious fans',
                        'Furthest from the stage, still a full show',
                    ],
                    [
                        'Standard seated',
                        'Mid',
                        'A reserved seat in the main room',
                        'A solid balance of view and value',
                    ],
                    [
                        'General admission standing',
                        'Upper',
                        'Being in the crowd near the stage',
                        'No reserved spot, first-come within the area',
                    ],
                    [
                        'Premium seated',
                        'Upper',
                        'The best central sightlines',
                        'Close enough to see the stage in detail',
                    ],
                    [
                        'VIP / hospitality',
                        'Highest',
                        'A premium spot plus extras',
                        'Early entry, hosting or merchandise where offered',
                    ],
                ],
            },
        },
    )

    _TICKET_TYPE_ROWS = [
        ('Upper tier / balcony', 'A reserved seat in the upper level', 'The lowest outlay with a full view'),
        ('Standard seated', 'A reserved seat in the main room', 'The core night out'),
        ('General admission', 'Standing access on the floor', 'Being in the crowd, with no reserved spot'),
        ('Premium seated', 'Central premium seats', 'The best sightlines of the stage'),
        (
            'VIP package',
            'A premium spot plus extras',
            'Early entry, hosting or merchandise where offered',
        ),
    ]
    ticket_types = _section(
        page,
        'ticket-types',
        100,
        heading='Music & Show Ticket Types Explained',
        subheading='Ticket guide',
        body=(
            'The ticket you hold decides where you experience the night and what comes with it. Seated tickets give a '
            'reserved spot, general admission puts you in the standing crowd, while premium and VIP products add the '
            'best positions or added extras.'
        ),
        extra={
            'kicker': 'Ticket types',
            'image_url': _asset('/assets/mosaic-concert.jpg'),
            'image_alt': 'Concert crowd',
            'types_table': {
                'columns': ['Ticket option', 'What it covers', 'Main appeal'],
                'rows': [list(row) for row in _TICKET_TYPE_ROWS],
            },
        },
    )
    for index, (title, covers, appeal) in enumerate(_TICKET_TYPE_ROWS, start=1):
        _card(
            ticket_types,
            title,
            index * 10,
            body=covers,
            extra={'main_appeal': appeal},
        )

    delivery = _section(
        page,
        'delivery-entry',
        110,
        heading='Music & Show Ticket Delivery And Entry',
        subheading='Delivery & entry',
        body=(
            'Tickets reach buyers in a few different ways, and the method affects how close to the show you receive them. '
            'Always read the delivery note on the listing before you buy.'
        ),
        extra={
            'delivery_table': {
                'columns': ['Delivery type', 'What to check'],
                'rows': [
                    [
                        'Mobile / e-ticket',
                        'Confirm the transfer method and keep your phone charged for scanning at the door',
                    ],
                    [
                        'Physical ticket',
                        'Check the dispatch window — some post only in the final weeks before the show',
                    ],
                    ['Print-at-home', 'Confirm you can print or store the barcode before you travel'],
                    [
                        'Box office collection',
                        'Bring valid photo ID matching the collection details in the listing',
                    ],
                ],
            },
            'footnote': (
                'Whatever the format, read the listing notes in full, carry a valid photo ID and check any age rule, '
                'since some shows carry adult content or age limits for standing areas.'
            ),
        },
    )
    for index, (title, body) in enumerate(
        [
            (
                'Mobile / e-ticket',
                'Confirm the transfer method and keep your phone charged for scanning at the door',
            ),
            (
                'Physical ticket',
                'Check the dispatch window — some post only in the final weeks before the show',
            ),
            ('Print-at-home', 'Confirm you can print or store the barcode before you travel'),
            (
                'Box office collection',
                'Bring valid photo ID matching the collection details in the listing',
            ),
        ],
        start=1,
    ):
        _card(delivery, title, index * 10, body=body)

    how = _section(
        page,
        'how-to-buy',
        120,
        heading='How To Buy Music & Show Tickets On 1boxoffice',
        subheading='Simple checkout',
    )
    for index, (title, body) in enumerate(
        [
            (
                'Find the show',
                'Search the artist, event or venue on 1BoxOffice and open the event to see every available listing. '
                'Each listing shows the seat area or standing section and the current price before you commit.',
            ),
            (
                'Create or log in to your account',
                'Register at 1BoxOffice if you are buying for the first time. Existing customers log in directly. '
                'An account is required to complete checkout and receive your tickets.',
            ),
            (
                'Choose seated or standing',
                'Filter by seated area, general admission and price, and check the position on the venue map before '
                'you commit. Premium seats and VIP packages are listed separately.',
            ),
            (
                'Review before checkout',
                'Confirm the act, venue and date, check the delivery method and note any age rule for standing areas. '
                'Some shows set an age limit or carry adult content.',
            ),
            (
                'Compare before you settle',
                'Weigh a few listings against one another rather than taking the first result. A small step between '
                'areas can buy a much better view of the stage.',
            ),
            (
                'Add to your basket',
                'Confirm the area and quantity, then add your chosen tickets to the basket ready for checkout.',
            ),
            (
                'Complete payment',
                'All major credit and debit cards are accepted. The 150% money-back guarantee applies automatically '
                'to every order if the ticket fails to grant entry.',
            ),
            (
                'Track your order',
                'Follow delivery status and manage your booking through track order. Digital tickets arrive ahead of the show.',
            ),
        ],
        start=1,
    ):
        _card(how, title, index * 10, body=body, extra={'step': index})

    tips = _section(
        page,
        'buying-tips',
        130,
        heading='Tips For Finding Better-Value Music & Show Tickets',
        subheading='Smart buying',
    )
    for index, body in enumerate(
        [
            'Weigh the upper tier against the back of the lower tier — a good upper seat can deliver a clear view for a lower price.',
            'Decide between standing and seated early, because general admission suits fans who want the crowd while a seat guarantees your spot.',
            'Watch pricing across the cycle, as listings can soften once the early on-sale rush settles.',
            'Check for added dates, which often open fresh value when a run sells out quickly.',
            'Buy from listings with clear seat or standing detail and delivery notes to avoid last-minute uncertainty on entry.',
        ],
        start=1,
    ):
        _card(tips, f'Tip {index}', index * 10, body=body)

    _section(
        page,
        'international-fans',
        140,
        heading='Music & Show Tickets For International Fans',
        subheading='Travelling fans',
        body=(
            'Travelling in for a show adds moving parts, and delivery is the one to plan around first. Mobile and e-ticket '
            'listings suit international buyers best because they do not depend on a postal address, while physical tickets '
            'need a dispatch window that lines up with your arrival. If a show abroad is drawing you in, browsing by venue can '
            'help you build a night around an arena, theatre or stadium you want to visit.'
        ),
        extra={
            'plan_label': 'Plan your trip',
            'image_url': _asset('/assets/mosaic-concert.jpg'),
            'image_alt': 'International fans at a live show',
            'bullets': [
                'Prefer mobile and e-ticket listings when travelling — no postal address required.',
                'Buy from a single listing when attending with friends so your party stays together.',
                'Check doors and support act times — headliners usually play well into the evening.',
                'Carry valid photo ID matching the name on the order for entry and collection.',
                'Plan arrival around the delivery window if physical tickets are being posted abroad.',
            ],
        },
    )

    _section(
        page,
        'trust-banner',
        150,
        heading='Your Trusted Source For Music & Show Tickets',
        subheading='Buy with confidence',
        body=(
            '1BoxOffice is a verified resale marketplace established in 2006, backed by a 150% money-back guarantee and '
            'vetted sellers, so your music and show purchase is protected from search to entry.'
        ),
        cta_label='Browse events',
        cta_href='/events',
        extra={
            'highlights': [
                {'title': '150% money-back guarantee', 'body': 'Every order protected, no exceptions.'},
                {'title': 'Verified marketplace', 'body': 'Every listing checked before it goes live.'},
                {'title': 'Secure checkout', 'body': 'SSL-encrypted payments, every time.'},
                {'title': 'Fan support', 'body': 'Help all the way to your seat.'},
            ],
        },
    )

    why = _section(
        page,
        'why-us',
        160,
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

    PageSection.objects.filter(page=page, key__in=_MUSIC_OBSOLETE_SECTION_KEYS).delete()

    return page
