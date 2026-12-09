from __future__ import annotations

from django.db import transaction

from cms.pages.kinds import (
    DIRECTORY_ARTISTS,
    DIRECTORY_FOOTBALL_TEAMS,
    DIRECTORY_FOOTBALL_TOURNAMENTS,
    ENTITY_ARTIST,
    ENTITY_TEAM,
    ENTITY_TOURNAMENT,
)
from cms.pages.factory import sync_all_artist_entity_pages, sync_all_team_entity_pages
from cms.models import PageSection, SectionItem, SitePage
from cms.content.reviews import FOOTBALL_TICKETS_REVIEWS, review_item_extra
from cms.content.core import TRUSTPILOT_REVIEW_URL, _card, _section
from cms.content.force import seed_force_enabled
from cms.content.football_browse_copy import (
    CONTINENTAL_BODY,
    CONTINENTAL_BULLETS,
    CONTINENTAL_FOOTNOTE,
    CONTINENTAL_TABLE,
    DATA_SOURCE_NOTE,
    DELIVERY_BODY,
    DELIVERY_FOOTNOTE,
    DELIVERY_TABLE,
    DOMESTIC_CUPS_BODY,
    DOMESTIC_CUPS_FOOTNOTE,
    DOMESTIC_CUPS_TABLE,
    HOSPITALITY_BODY,
    HOSPITALITY_TABLE,
    HOW_TO_BUY_STEPS,
    INTERNATIONAL_BODY,
    LEAGUE_CALENDAR_BODY,
    LEAGUE_CALENDAR_TABLE,
    LIVE_WHY_US_CARDS,
    LIVE_WHY_US_CTA,
    LIVE_WHY_US_HEADING,
    LIVE_WHY_US_INTRO,
    LIVE_WHY_US_SUBHEADING,
    NATIONAL_BODY,
    NATIONAL_FOOTNOTE,
    NATIONAL_TABLE,
    PRICING_BODY,
    PRICING_BULLETS,
    PRICING_FOOTNOTE,
    PRICING_TABLE,
    RIVAL_BODY,
    RIVAL_TABLE,
    SEAT_BODY,
    SEAT_FOOTNOTE,
    SEAT_TABLE,
    TEAMS_GRID_HEADING,
    TEAMS_HERO_BODY,
    TEAMS_HERO_HEADING,
    TEAMS_HERO_SUBHEADING,
    TEAMS_SEO_DESCRIPTION,
    TEAMS_SEO_TITLE,
    TOURNAMENT_FAQS,
    TOURNAMENTS_HERO_BODY,
    TOURNAMENTS_INTRO_BODY,
    TOURNAMENTS_SEO_DESCRIPTION,
    TOURNAMENTS_SEO_TITLE,
    VALUE_BODY,
    VALUE_BULLETS,
)

FOOTBALL_TOURNAMENTS_SECTION_KEYS = [
    'hero',
    'entity-grid',
    'intro-density',
    'league-calendar-guide',
    'continental-competitions-guide',
    'domestic-cups-guide',
    'national-tournaments-guide',
    'pricing-factors',
    'seat-categories',
    'rival-supporters',
    'hospitality',
    'delivery-entry',
    'how-to-buy',
    'value-tips',
    'international-buyers',
    'faqs',
    'data-source',
    'why-us',
    'reviews',
    'stats',
]

FOOTBALL_TEAMS_SECTION_KEYS = [
    'hero',
    'entity-grid',
    'why-us',
    'reviews',
    'stats',
]

ARTISTS_DIRECTORY_SECTION_KEYS = [
    'hero',
    'entity-grid',
    'featured-fixtures',
    'popular-competitions',
    'stats',
    'teams',
    'reviews',
    'why-us',
    'faqs',
]


def _replace_section_cards(section: PageSection, rows: list[tuple[str, str]]) -> None:
    if section.items.exists() and not seed_force_enabled():
        return
    if seed_force_enabled():
        SectionItem.objects.filter(section=section).delete()
    for index, (title, body) in enumerate(rows, start=1):
        _card(section, title, index * 10, body=body)


def _seed_reviews_section(
    page: SitePage,
    sort_order: int = 80,
    *,
    heading: str = 'What Fans Say About Us',
    subheading: str = 'Verified Reviews',
) -> None:
    reviews = _section(
        page,
        'reviews',
        sort_order,
        heading=heading,
        subheading=subheading,
        cta_label='Read on Trustpilot',
        cta_href=TRUSTPILOT_REVIEW_URL,
        extra={
            'rating': '4.0',
            'review_count': 330,
            'source': 'Trustpilot',
            'content_source': 'cms',
            'rating_label': 'Rated 4/5 on Trustpilot',
            'cta_label': 'Read on Trustpilot',
            'cta_href': TRUSTPILOT_REVIEW_URL,
        },
    )
    if reviews.items.exists() and not seed_force_enabled():
        return
    if seed_force_enabled():
        SectionItem.objects.filter(section=reviews).delete()
    for index, (title, body, author, country, date, stars) in enumerate(FOOTBALL_TICKETS_REVIEWS[:4], start=1):
        _card(
            reviews,
            title,
            index * 10,
            body=body,
            extra=review_item_extra(author, country, date, stars),
        )


def _seed_why_us_section(page: SitePage, sort_order: int = 90) -> None:
    why = _section(
        page,
        'why-us',
        sort_order,
        heading='Why Fans Choose 1BoxOffice',
        subheading='Our benefits',
        extra={'layout': 'benefits_grid'},
    )
    _replace_section_cards(
        why,
        [
            ('20+ Years Online', 'Helping fans buy and sell tickets since 2006.'),
            ('150% Ticket Guarantee', 'Every order is protected if something goes wrong.'),
            ('SSL Secure Checkout', 'Encrypted payments — we do not sell your data.'),
            ('Fast Secure Delivery', 'Tickets delivered on time for your event.'),
        ],
    )


def _seed_live_why_us_section(page: SitePage, sort_order: int) -> None:
    why = _section(
        page,
        'why-us',
        sort_order,
        heading=LIVE_WHY_US_HEADING,
        subheading=LIVE_WHY_US_SUBHEADING,
        body=LIVE_WHY_US_INTRO,
        cta_label=LIVE_WHY_US_CTA,
        cta_href='/register',
        extra={'layout': 'benefits_grid', 'content_source': 'cms'},
    )
    _replace_section_cards(why, LIVE_WHY_US_CARDS)


def _seed_live_reviews_section(page: SitePage, sort_order: int) -> None:
    _seed_reviews_section(
        page,
        sort_order,
        heading='We\'re rated as "Great" by our customers!',
        subheading='Thousands trust 1BoxOffice',
    )


def _seed_live_stats_section(page: SitePage, sort_order: int) -> None:
    stats = _section(
        page,
        'stats',
        sort_order,
        extra={'source': 'cms', 'layout': 'stat_row', 'content_source': 'cms'},
    )
    _replace_section_cards(
        stats,
        [
            ('150%', 'Money-back guarantee'),
            ('Verified marketplace', 'Every order checked'),
            ('Trusted by Football Fans Since 2006', '20 years serving fans'),
            ('Secure checkout', 'Encrypted payments'),
        ],
    )


def _seed_guide_section(
    page: SitePage,
    key: str,
    sort_order: int,
    *,
    heading: str,
    body: str,
    table: dict | None = None,
    bullets: list[str] | None = None,
    bullets_intro: str = '',
    footnote: str = '',
) -> None:
    extra: dict = {'content_source': 'cms', 'layout': 'rich_text'}
    if table:
        extra['table'] = table
    if bullets:
        extra['bullets'] = bullets
    if bullets_intro:
        extra['bullets_intro'] = bullets_intro
    if footnote:
        extra['footnote'] = footnote
    _section(page, key, sort_order, heading=heading, body=body, extra=extra)


_STALE_DIRECTORY_KEYS = (
    'benefits',
    'featured-fixtures',
    'popular-competitions',
    'teams',
    'major-leagues',
    'tournaments',
    'faqs',
)


def _drop_obsolete_sections(page: SitePage, keep: list[str]) -> None:
    qs = PageSection.objects.filter(page=page).exclude(key__in=keep)
    if not seed_force_enabled():
        qs = qs.filter(key__in=_STALE_DIRECTORY_KEYS)
    qs.delete()


def _seed_faqs_section(page: SitePage, sort_order: int = 100, heading: str = 'Frequently Asked Questions') -> None:
    faqs = _section(page, 'faqs', sort_order, heading=heading)
    if faqs.items.exists():
        return
    for index, (title, body) in enumerate(
        [
            (
                'Are these official tickets?',
                '1BoxOffice is a verified resale marketplace — listings come from vetted sellers with our 150% guarantee.',
            ),
            (
                'When will I receive my tickets?',
                'Delivery method and timing are shown on each listing before you checkout.',
            ),
            (
                'Can I trust the price shown?',
                'Listings show the current seat price; resale prices may differ from face value.',
            ),
        ],
        start=1,
    ):
        _card(faqs, title, index * 10, body=body)


@transaction.atomic
def seed_football_teams_directory() -> SitePage:
    from cms.hub_slugs import reclaim_slug_for_hub
    from cms.models import SitePage as SP

    reclaim_slug_for_hub(DIRECTORY_FOOTBALL_TEAMS, hub_page_type=SP.TYPE_DIRECTORY)
    page, _ = SitePage.objects.update_or_create(
        slug=DIRECTORY_FOOTBALL_TEAMS,
        defaults={
            'title': 'Football Teams',
            'page_type': SitePage.TYPE_DIRECTORY,
            'is_published': True,
            'seo_title': TEAMS_SEO_TITLE,
            'seo_description': TEAMS_SEO_DESCRIPTION,
            'extra': {
                'entity_kind': ENTITY_TEAM,
                'storefront_path': '/teams',
                'breadcrumbs': [
                    {'label': 'Sports', 'href': '/sports-tickets'},
                    {'label': 'Football', 'href': '/football-tickets'},
                    {'label': 'Football Teams', 'href': '/football-teams'},
                ],
            },
        },
    )
    _drop_obsolete_sections(page, FOOTBALL_TEAMS_SECTION_KEYS)
    _section(
        page,
        'hero',
        10,
        heading=TEAMS_HERO_HEADING,
        subheading=TEAMS_HERO_SUBHEADING,
        body=TEAMS_HERO_BODY,
        extra={
            'search_placeholder': 'Search teams',
            'search_endpoint': '/api/search/',
            'heading_tag': 'h1',
            'subheading_tag': 'h5',
        },
    )
    _section(
        page,
        'entity-grid',
        20,
        heading=TEAMS_GRID_HEADING,
        extra={
            'source': 'catalog',
            'layout': 'entity_grid',
            'default_sort': 'name_asc',
            'per_page': 10,
            'load_more_label': 'See more',
            'sort_options': [{'value': 'name_asc', 'label': 'SORT BY: A TO Z'}],
            'filters': {
                'country': {'label': 'Filter by Country', 'param': 'country'},
                'tournament': {'label': 'Filter by Tournaments', 'param': 'tournament'},
            },
        },
    )
    _seed_live_why_us_section(page, 30)
    _seed_live_reviews_section(page, 40)
    _seed_live_stats_section(page, 50)
    return page


@transaction.atomic
def seed_football_tournaments_directory() -> SitePage:
    from cms.hub_slugs import reclaim_slug_for_hub
    from cms.models import SitePage as SP

    reclaim_slug_for_hub(DIRECTORY_FOOTBALL_TOURNAMENTS, hub_page_type=SP.TYPE_DIRECTORY)
    page, _ = SitePage.objects.update_or_create(
        slug=DIRECTORY_FOOTBALL_TOURNAMENTS,
        defaults={
            'title': 'Football Tournaments',
            'page_type': SitePage.TYPE_DIRECTORY,
            'is_published': True,
            'seo_title': TOURNAMENTS_SEO_TITLE,
            'seo_description': TOURNAMENTS_SEO_DESCRIPTION,
            'extra': {
                'entity_kind': ENTITY_TOURNAMENT,
                'storefront_path': '/football-tournaments',
                'breadcrumbs': [
                    {'label': 'Sports', 'href': '/sports-tickets'},
                    {'label': 'Football Tournaments', 'href': '/football-tournaments'},
                ],
            },
        },
    )
    _drop_obsolete_sections(page, FOOTBALL_TOURNAMENTS_SECTION_KEYS)
    _section(
        page,
        'hero',
        10,
        heading='Football Tournaments',
        body=TOURNAMENTS_HERO_BODY,
        extra={
            'search_placeholder': 'Search competitions',
            'search_endpoint': '/api/search/',
            'heading_tag': 'h1',
            'sort_label': 'SORT BY: A TO Z',
        },
    )
    _section(
        page,
        'entity-grid',
        20,
        extra={
            'source': 'catalog',
            'layout': 'entity_grid',
            'default_sort': 'name_asc',
            'per_page': 10,
            'load_more_label': 'See more',
            'sort_options': [{'value': 'name_asc', 'label': 'SORT BY: A TO Z'}],
            'filters': {
                'country': {'label': 'Country', 'param': 'country'},
                'category': {'label': 'Tournament / league', 'param': 'category'},
            },
        },
    )
    _seed_guide_section(
        page,
        'intro-density',
        30,
        heading='',
        body=TOURNAMENTS_INTRO_BODY,
    )
    _seed_guide_section(
        page,
        'league-calendar-guide',
        40,
        heading='The 2026/27 League Calendar and When Tickets Reach the Market',
        body=LEAGUE_CALENDAR_BODY,
        table=LEAGUE_CALENDAR_TABLE,
    )
    _seed_guide_section(
        page,
        'continental-competitions-guide',
        50,
        heading='Continental Club Competitions and How Their Ticket Windows Work',
        body=CONTINENTAL_BODY,
        table=CONTINENTAL_TABLE,
        bullets=CONTINENTAL_BULLETS,
        bullets_intro='Three points about two-legged ties that buyers routinely get wrong:',
        footnote=CONTINENTAL_FOOTNOTE,
    )
    _seed_guide_section(
        page,
        'domestic-cups-guide',
        60,
        heading='Domestic Cups and Super Cups',
        body=DOMESTIC_CUPS_BODY,
        table=DOMESTIC_CUPS_TABLE,
        footnote=DOMESTIC_CUPS_FOOTNOTE,
    )
    _seed_guide_section(
        page,
        'national-tournaments-guide',
        70,
        heading='Major National Team Tournaments Between Now and 2030',
        body=NATIONAL_BODY,
        table=NATIONAL_TABLE,
        footnote=NATIONAL_FOOTNOTE,
    )
    _seed_guide_section(
        page,
        'pricing-factors',
        80,
        heading='What Actually Drives Tournament Ticket Prices',
        body=PRICING_BODY,
        table=PRICING_TABLE,
        bullets=PRICING_BULLETS,
        footnote=PRICING_FOOTNOTE,
    )
    _seed_guide_section(
        page,
        'seat-categories',
        90,
        heading='Choosing a Seat When a Venue Uses Categories',
        body=SEAT_BODY,
        table=SEAT_TABLE,
        footnote=SEAT_FOOTNOTE,
    )
    _seed_guide_section(
        page,
        'rival-supporters',
        100,
        heading='Where Rival Supporters Sit at a Neutral Venue Final',
        body=RIVAL_BODY,
        table=RIVAL_TABLE,
    )
    _seed_guide_section(
        page,
        'hospitality',
        110,
        heading='Hospitality for Finals and Knockout Ties',
        body=HOSPITALITY_BODY,
        table=HOSPITALITY_TABLE,
    )
    _seed_guide_section(
        page,
        'delivery-entry',
        120,
        heading='Ticket Delivery and Entry for Tournament Matches',
        body=DELIVERY_BODY,
        table=DELIVERY_TABLE,
        footnote=DELIVERY_FOOTNOTE,
    )
    how_to = _section(
        page,
        'how-to-buy',
        130,
        heading='How to Buy Football Tournament Tickets on 1BoxOffice',
        extra={'content_source': 'cms', 'layout': 'steps'},
    )
    _replace_section_cards(how_to, HOW_TO_BUY_STEPS)
    _seed_guide_section(
        page,
        'value-tips',
        140,
        heading=VALUE_BODY,
        body='',
        bullets=VALUE_BULLETS,
    )
    _seed_guide_section(
        page,
        'international-buyers',
        150,
        heading='Buying From Outside the Host Country',
        body=INTERNATIONAL_BODY,
    )
    faqs = _section(
        page,
        'faqs',
        160,
        heading='Frequently Asked Questions About Football Tournament Tickets',
        extra={'content_source': 'cms'},
    )
    _replace_section_cards(faqs, TOURNAMENT_FAQS)
    _seed_guide_section(
        page,
        'data-source',
        170,
        heading='',
        body=DATA_SOURCE_NOTE,
    )
    _seed_live_why_us_section(page, 180)
    _seed_live_reviews_section(page, 190)
    _seed_live_stats_section(page, 200)
    return page


@transaction.atomic
def seed_artists_directory() -> SitePage:
    from cms.hub_slugs import reclaim_slug_for_hub
    from cms.models import SitePage as SP

    reclaim_slug_for_hub(DIRECTORY_ARTISTS, hub_page_type=SP.TYPE_DIRECTORY)
    page, _ = SitePage.objects.update_or_create(
        slug=DIRECTORY_ARTISTS,
        defaults={
            'title': 'Artists',
            'page_type': SitePage.TYPE_DIRECTORY,
            'is_published': True,
            'seo_title': 'Concert & Show Artists | 1BoxOffice',
            'seo_description': 'Browse artists, comedians and live acts with verified resale tickets.',
            'extra': {
                'entity_kind': ENTITY_ARTIST,
                'breadcrumbs': [
                    {'label': 'Music & Shows', 'href': '/music-show-tickets'},
                    {'label': 'Artists', 'href': f'/{DIRECTORY_ARTISTS}'},
                ],
            },
        },
    )
    _section(
        page,
        'hero',
        10,
        heading='Artists & Live Acts',
        subheading='Concerts, comedy and theatre',
        body='Browse verified tickets for stadium tours, arena shows, comedy and theatre.',
        extra={
            'search_placeholder': 'Search artist or show…',
            'search_endpoint': '/api/search/',
            'heading_tag': 'h1',
        },
    )
    _section(
        page,
        'entity-grid',
        20,
        heading='Browse artists',
        extra={'source': 'catalog', 'layout': 'entity_grid'},
    )
    _section(
        page,
        'featured-fixtures',
        25,
        heading='Featured shows',
        cta_label='See all events',
        cta_href='/events',
        extra={'source': 'catalog', 'limit': 8},
    )
    _section(
        page,
        'popular-competitions',
        30,
        heading='Popular artists & genres',
        extra={
            'source': 'catalog',
            'tabs': ['Concerts', 'Comedy & theatre', 'Festivals'],
            'limit_per_tab': 8,
        },
    )
    _section(page, 'stats', 35, extra={'source': 'catalog', 'layout': 'stat_row'})
    _section(
        page,
        'teams',
        40,
        heading='Popular artists & performers',
        extra={'source': 'catalog', 'limit': 16},
    )
    _seed_reviews_section(page, 70)
    _seed_why_us_section(page, 80)
    _seed_faqs_section(page, 90)
    return page


def seed_entity_directories(
    *,
    sync_entity_pages: bool = False,
    entity_sync_limit: int = 5000,
    skip_tournament_sync: bool = False,
    log=None,
) -> dict[str, SitePage]:
    """
    Ensure football teams / tournaments / artists *directory* hub pages exist.

    Full catalog → entity detail page sync is expensive (thousands of rows).
    Use ``sync_entity_pages=True`` only when you intend that, or run
    ``python manage.py sync_entity_cms_pages`` separately.
    """
    pages = {
        DIRECTORY_FOOTBALL_TEAMS: seed_football_teams_directory(),
        DIRECTORY_FOOTBALL_TOURNAMENTS: seed_football_tournaments_directory(),
        DIRECTORY_ARTISTS: seed_artists_directory(),
    }
    if not skip_tournament_sync:
        from cms.content.tournament_catalog_sync import sync_tournament_catalog_fast

        tour_limit = max(1, int(entity_sync_limit or 5000))
        if not sync_entity_pages:
            tour_limit = max(tour_limit, 10_000)
        if log:
            log('Syncing tournament catalog (storefront hrefs + CMS API pages)…')
        sync_tournament_catalog_fast(
            limit=tour_limit,
            ensure_sections=sync_entity_pages,
            apply_priority_packs=True,
            log=log,
        )
    if sync_entity_pages:
        limit = max(1, int(entity_sync_limit or 5000))
        if log:
            log('Syncing artist + team entity CMS pages…')
        sync_all_artist_entity_pages(limit=limit)
        sync_all_team_entity_pages(limit=limit)
    return pages
