from __future__ import annotations

from django.db import transaction
from django.utils.text import slugify

from cms.models import NavItem, NavMenu, PageSection, SectionItem, SitePage
from cms.locale_import import merge_extra, import_locale_pack
from cms.preserve import is_cms_preserved, merge_seed_extra
from cms.content.force import seed_force_enabled
from cms.content.reviews import FOOTBALL_TICKETS_REVIEWS, review_item_extra
from cms.pages.catalogs.homepage import CATALOG_ITEM_SECTION_KEYS, section_uses_catalog
from cms.catalog.navigation import (
    PRIMARY_NAV_MEGA_DEFAULTS,
    repair_nav_mega_roots,
    repair_primary_nav_mega,
)

# CMS image paths use /images/... in seed data; API rewrite resolves to S3 via cms_media_assets.library_path.

# Catalog-driven homepage blocks: merged on seed and repair so older DBs pick up source/limit flags.
HOMEPAGE_CATALOG_SECTION_EXTRA: dict[str, dict] = {
    'hero': {'source': 'catalog', 'limit': 5},
    'big-events': {'source': 'catalog', 'limit': 5, 'card_layout': 'spotlight', 'card_theme': 'brand'},
    'featured-events': {
        'tabs': ['Trending', 'Sports', 'Concerts'],
        'source': 'catalog',
        'limit_per_tab': 24,
    },
    'popular-competitions': {
        'tabs': ['Trending', 'Sports', 'Concerts'],
        'source': 'catalog',
        'limit_per_tab': 8,
    },
    'teams': {'source': 'catalog', 'limit': 24},
    'stats': {'source': 'catalog'},
}


def _slug(value: str) -> str:
    return slugify(value)[:80]


def _asset(path: str) -> str:
    """Path under site_images/, returned as /images/... for the CMS API."""
    if path.startswith('http://') or path.startswith('https://') or path.startswith('/images/'):
        return path
    relative = path[len('/assets/'):] if path.startswith('/assets/') else path.lstrip('/')
    return f'/images/{relative}'


def _menu(page: SitePage, key: str, label: str, sort_order: int, **extra) -> NavMenu:
    incoming_extra = extra or {}
    menu, created = NavMenu.objects.get_or_create(
        page=page,
        key=key,
        defaults={'label': label, 'slug': key, 'sort_order': sort_order, 'is_visible': True, 'extra': incoming_extra},
    )
    if not created:
        if is_cms_preserved(menu.extra) and not seed_force_enabled():
            return menu
        if not seed_force_enabled():
            menu.extra = merge_seed_extra(menu.extra, incoming_extra)
            menu.save(update_fields=['extra', 'updated_at'])
            return menu
        menu.label = label
        menu.sort_order = sort_order
        menu.is_visible = True
        menu.extra = merge_extra(menu.extra, incoming_extra)
        menu.save(update_fields=['label', 'sort_order', 'is_visible', 'extra', 'updated_at'])
    return menu


def _item(menu: NavMenu, label: str, href: str, sort_order: int, parent: NavItem | None = None, **kwargs) -> NavItem:
    slug = kwargs.pop('slug', None) or _slug(f'{parent.slug}-{label}' if parent else label)
    defaults = {
        'label': label,
        'href': href,
        'parent': parent,
        'sort_order': sort_order,
        'is_visible': True,
        'description': kwargs.pop('description', ''),
        'icon': kwargs.pop('icon', ''),
        'badge': kwargs.pop('badge', ''),
        'image_url': kwargs.pop('image_url', ''),
        'open_in_new_tab': kwargs.pop('open_in_new_tab', False),
        'extra': kwargs.pop('extra', {}),
    }
    item, created = NavItem.objects.get_or_create(menu=menu, slug=slug, defaults=defaults)
    if not created:
        if is_cms_preserved(item.extra) and not seed_force_enabled():
            return item
        if not seed_force_enabled():
            if 'extra' in defaults:
                item.extra = merge_seed_extra(item.extra, defaults['extra'])
                item.save(update_fields=['extra', 'updated_at'])
            return item
        if 'extra' in defaults:
            defaults['extra'] = merge_extra(item.extra, defaults['extra'])
        for field, value in defaults.items():
            setattr(item, field, value)
        item.save()
    return item


def _section(page: SitePage, key: str, sort_order: int, **defaults) -> PageSection:
    payload = {
        'heading': defaults.get('heading', ''),
        'subheading': defaults.get('subheading', ''),
        'body': defaults.get('body', ''),
        'cta_label': defaults.get('cta_label', ''),
        'cta_href': defaults.get('cta_href', ''),
        'background_image_url': defaults.get('background_image_url', ''),
        'is_visible': True,
        'sort_order': sort_order,
        'extra': defaults.get('extra', {}),
    }
    section, created = PageSection.objects.get_or_create(page=page, key=key, defaults=payload)
    if not created:
        if is_cms_preserved(section.extra) and not seed_force_enabled():
            return section
        if not seed_force_enabled():
            if 'extra' in payload:
                section.extra = merge_seed_extra(section.extra, payload['extra'])
                section.save(update_fields=['extra', 'updated_at'])
            return section
        if 'extra' in payload:
            payload = dict(payload)
            payload['extra'] = merge_extra(section.extra, payload['extra'])
            for field, value in payload.items():
                setattr(section, field, value)
            section.save()
    return section


def _purge_catalog_section_items(page: SitePage) -> None:
    """Remove stale CMS cards for sections whose API items come from the catalog."""
    if not seed_force_enabled():
        return
    for section in PageSection.objects.filter(page=page, key__in=CATALOG_ITEM_SECTION_KEYS):
        if is_cms_preserved(section.extra):
            continue
        if section_uses_catalog(section.key, section.extra):
            SectionItem.objects.filter(section=section).delete()


def repair_homepage_catalog_sections(page: SitePage) -> None:
    """Re-apply catalog section.extra defaults and drop legacy SectionItem rows."""
    for key, fragment in HOMEPAGE_CATALOG_SECTION_EXTRA.items():
        section = PageSection.objects.filter(page=page, key=key).first()
        if section is None:
            continue
        if is_cms_preserved(section.extra) and not seed_force_enabled():
            continue
        if not seed_force_enabled():
            merged = merge_seed_extra(section.extra, fragment)
        else:
            merged = merge_extra(section.extra, fragment)
        if merged != (section.extra or {}):
            section.extra = merged
            section.save(update_fields=['extra', 'updated_at'])
    _purge_catalog_section_items(page)


def _card(section: PageSection, title: str, sort_order: int, **kwargs) -> SectionItem:
    slug = kwargs.pop('slug', None) or _slug(f'{section.key}-{title}-{sort_order}')
    defaults = {
        'title': title,
        'subtitle': kwargs.pop('subtitle', ''),
        'body': kwargs.pop('body', ''),
        'href': kwargs.pop('href', ''),
        'image_url': kwargs.pop('image_url', ''),
        'bg_image': kwargs.pop('bg_image', ''),
        'badge': kwargs.pop('badge', ''),
        'is_visible': True,
        'sort_order': sort_order,
        'extra': kwargs.pop('extra', {}),
    }
    item, created = SectionItem.objects.get_or_create(
        section=section,
        slug=slug,
        defaults=defaults,
    )
    if not created:
        if is_cms_preserved(item.extra) and not seed_force_enabled():
            return item
        if not seed_force_enabled():
            if 'extra' in defaults:
                item.extra = merge_seed_extra(item.extra, defaults['extra'])
                item.save(update_fields=['extra', 'updated_at'])
            return item
        if 'extra' in defaults:
            defaults['extra'] = merge_extra(item.extra, defaults['extra'])
        for field, value in defaults.items():
            setattr(item, field, value)
        item.save()
    return item


def _page(page_type: str, slug: str, title: str, **defaults) -> SitePage:
    page = SitePage.objects.filter(page_type=page_type).first()
    payload = {'title': title, 'is_published': True, **defaults}
    extra = payload.pop('extra', None)
    if page is None:
        if extra is not None:
            payload['extra'] = extra
        return SitePage.objects.create(page_type=page_type, slug=slug, **payload)
    if is_cms_preserved(page.extra) and not seed_force_enabled():
        return page
    if not seed_force_enabled():
        if extra is not None:
            page.extra = merge_seed_extra(page.extra, extra)
            page.save(update_fields=['extra', 'updated_at'])
        return page
    if extra is not None:
        merged = dict(page.extra or {})
        merged.update(extra)
        payload['extra'] = merged
    for key, value in payload.items():
        setattr(page, key, value)
    page.save()
    return page


def _seed_more_tickets_columns(primary: NavMenu, more: NavItem) -> None:
    """Three-column mega menu (Browse by · Help · Marketplace) — CMS links, not catalog."""
    column_links = [
        (
            'more-browse-by',
            'Browse by',
            '/browse',
            10,
            [
                ('Venues', '/venues'),
                ('Cities', '/cities'),
                ('Countries', '/countries'),
            ],
        ),
        (
            'more-help',
            'Help',
            '/help',
            20,
            [
                ('Track Order', '/track-order'),
                ('FAQs', '/faqs'),
                ('Contact Us', '/contact'),
                ('WhatsApp Support', '/whatsapp-support'),
            ],
        ),
        (
            'more-marketplace',
            'Marketplace',
            '/marketplace',
            30,
            [
                ('Sell Tickets', '/sell-tickets'),
                ('Buyer Guarantee', '/buyer-guarantee'),
                ('About 1BoxOffice', '/about'),
                ('Blog', '/blog'),
            ],
        ),
    ]
    for slug, heading, view_all_href, sort_order, links in column_links:
        column = _item(
            primary,
            heading,
            view_all_href,
            sort_order,
            parent=more,
            slug=slug,
            extra={'nav_role': 'mega_column'},
        )
        for link_index, (label, href) in enumerate(links, start=1):
            _item(
                primary,
                label,
                href,
                link_index * 10,
                parent=column,
                slug=_slug(f'{slug}-{label}'),
            )


def _seed_footer_quick_links(page: SitePage) -> NavMenu:
    """Quick links mirror primary nav ticket hubs (href + mega config) and utility paths."""
    quick = _menu(page, 'quick-links', 'Quick links', 200)
    topbar = SitePage.objects.filter(page_type=SitePage.TYPE_TOPBAR).first()
    primary = NavMenu.objects.filter(page=topbar, key='primary').first() if topbar else None
    sort_order = 10
    for slug in PRIMARY_NAV_MEGA_DEFAULTS:
        if slug == 'more-tickets':
            continue
        src = (
            NavItem.objects.filter(menu=primary, slug=slug, parent__isnull=True).first()
            if primary
            else None
        )
        if src is not None:
            _item(
                quick,
                src.label,
                src.href,
                sort_order,
                slug=slug,
                extra=dict(src.extra or {}),
            )
        else:
            defaults = PRIMARY_NAV_MEGA_DEFAULTS[slug]
            label = slug.replace('-', ' ').title()
            if slug == 'music-show-tickets':
                label = 'Music & Show Tickets'
            _item(
                quick,
                label,
                (defaults.get('href_prefix') or f'/{slug}'),
                sort_order,
                slug=slug,
                extra=dict(defaults),
            )
        sort_order += 10
    for label, href, slug in (
        ('Terms & Conditions', '/terms-and-conditions', 'terms-and-conditions'),
        ('Legal & Privacy Policy', '/privacy-policy', 'privacy-policy'),
        ('Anti-Spam policy', '/anti-spam-policy', 'anti-spam-policy'),
        ('Sell Tickets', '/sell-tickets', 'sell-tickets'),
        ('Track Order', '/track-order', 'track-order'),
    ):
        _item(quick, label, href, sort_order, slug=slug)
        sort_order += 10
    repair_nav_mega_roots(quick)
    return quick


def seed_topbar() -> SitePage:
    page = _page(
        SitePage.TYPE_TOPBAR,
        'topbar',
        'Site topbar',
        seo_title='1BoxOffice',
        seo_description='Buy & Sell Tickets for Sports, Concerts & Live Events',
        extra={
            'brand_name': '1BoxOffice',
            'logo_href': '/',
            'logo_url': _asset('/assets/logo.svg'),
            'logo_dark_url': _asset('/assets/logo-dark.svg'),
            'locale_label': 'EN',
            'currency_label': 'GBP',
            'utility_tagline': (
                'The best marketplace for live event tickets since 2006. Every order is 150% guaranteed. '
                'Prices may differ from face value.'
            ),
            'search_endpoint': '/api/search/',
            'search_placeholder': 'Search team, artist, event or city…',
        },
    )

    utility = _menu(page, 'utility', 'Utility bar', 10)
    _item(utility, 'Reviews', '/reviews', 10, extra={'rating': '4.0', 'count': 330})
    _item(utility, 'Track Order', '/track-order', 20)
    _item(utility, 'Help', '/help', 30)
    _item(utility, 'English', '#', 40, slug='locale-en', extra={'role': 'language_option', 'code': 'EN'})
    _item(utility, 'العربية', '#', 45, slug='locale-ar', extra={'role': 'language_option', 'code': 'AR'})
    _item(utility, 'GBP', '#', 50, slug='currency-gbp', extra={'role': 'currency_option', 'code': 'GBP', 'symbol': '£'})
    _item(utility, 'EUR', '#', 55, slug='currency-eur', extra={'role': 'currency_option', 'code': 'EUR', 'symbol': '€'})
    _item(utility, 'USD', '#', 60, slug='currency-usd', extra={'role': 'currency_option', 'code': 'USD', 'symbol': '$'})

    primary = _menu(page, 'primary', 'Main navigation', 20)
    football = _item(
        primary,
        'Football Tickets',
        '/football-tickets',
        10,
        extra={
            'mega': 'tournament_cascade',
            'mega_columns': ['tournaments', 'teams', 'events'],
            'catalog_parent_category': 'Football',
            'href_prefix': '/football-tickets',
        },
    )
    music = _item(
        primary,
        'Music & Show Tickets',
        '/music-tickets',
        20,
        extra={
            'mega': 'music_category_cascade',
            'mega_columns': ['categories', 'performers', 'events'],
            'catalog_parent_category': 'Music',
            'href_prefix': '/music-tickets',
        },
    )
    concert = _item(
        primary,
        'Concert',
        '/concert-tickets',
        10,
        parent=music,
        slug='music-concert',
        extra={'nav_role': 'music_category', 'catalog_category': 'Concert'},
    )
    _item(
        primary,
        'Subcategory overview',
        '/concert-tickets',
        5,
        parent=concert,
        slug='music-concert-overview',
        extra={'nav_role': 'category_overview'},
    )
    sports = _item(
        primary,
        'Sports Tickets',
        '/sports-tickets',
        30,
        extra={
            'mega': 'tournament_cascade',
            'mega_columns': ['tournaments', 'teams', 'events'],
            'catalog_parent_category': 'Sports',
            'catalog_exclude_parent': 'Football',
            'href_prefix': '/sports-tickets',
        },
    )
    more = _item(
        primary,
        'More Tickets',
        '/categories/more',
        40,
        extra={
            'mega': 'column_mega',
            'mega_columns': ['browse_by', 'help', 'marketplace'],
            'href_prefix': '/categories/more',
        },
    )
    if seed_force_enabled():
        for root in (football, sports):
            NavItem.objects.filter(menu=primary, parent=root).delete()
        NavItem.objects.filter(menu=primary, parent=more).delete()
        _seed_more_tickets_columns(primary, more)
    repair_primary_nav_mega(primary)

    actions = _menu(page, 'actions', 'Header actions', 30)
    _item(actions, 'Sell Tickets', '/sell-tickets', 10)
    _item(actions, 'Request Ticket', '/request-ticket', 15)
    _item(actions, 'Login', '/login', 20)
    if seed_force_enabled():
        NavMenu.objects.filter(page=page, key__startswith='footer-').delete()
    return page


def seed_footer() -> SitePage:
    parallax = '/images/brand-parallax.jpg'
    page = _page(
        SitePage.TYPE_FOOTER,
        'footer',
        'Site footer',
        seo_title='1BoxOffice',
        seo_description='Buy & Sell Tickets for Sports, Concerts & Live Events',
        extra={
            'parallax_image_url': parallax,
            'copyright_name': '1BoxOffice',
            'locale_label': 'EN / AR',
            'currency_label': 'GBP £',
            'offices_line': 'Offices in the UK, UAE, US & EU — serving fans in 40+ countries.',
            'payment_assets': {
                'visa': _asset('/assets/footer/visa-logo.png'),
                'mastercard': _asset('/assets/footer/mastercard-logo.png'),
                'gpay': _asset('/assets/footer/gpay-logo.png'),
            },
        },
    )

    _section(
        page,
        'brand-strip',
        10,
        heading='20+ years, offices worldwide',
        subheading='The trusted marketplace since 2006',
        extra={
            'trustpilot_rating': '4.0',
            'whatsapp_label': 'WhatsApp Support',
            'whatsapp_href': '/help/whatsapp',
            'column_heading_tag': 'h4',
            'heading_tag': 'h3',
            'subheading_tag': 'h4',
        },
    )

    guarantees = _section(page, 'guarantees', 20)
    for index, (title, detail) in enumerate(
        [
            ('150% Money-back guarantee', 'Every order protected'),
            ('Verified marketplace', 'Every order checked'),
            ('Trusted since 2006', '20 years serving fans'),
            ('Secure checkout', 'Encrypted payments'),
        ],
        start=1,
    ):
        _card(guarantees, title, index * 10, body=detail)

    column_groups = [
        (
            'football-competitions',
            'Football Competitions',
            [
                'Premier League',
                'Champions League',
                'La Liga',
                'Serie A',
                'Europa League',
                'EFL Cup',
                'Bundesliga',
                'Ligue 1',
            ],
        ),
        (
            'top-football-clubs',
            'Top Football Clubs',
            [
                'Arsenal',
                'Chelsea',
                'Manchester City',
                'Liverpool',
                'Everton',
                'Barcelona',
                'West Ham United',
                'Manchester United',
            ],
        ),
        (
            'stadiums-seating',
            'Stadiums & Seating',
            [
                'Emirates Stadium',
                'Wembley Stadium',
                'Anfield',
                'Old Trafford',
                'Etihad Stadium',
                'Stamford Bridge',
                'Seating plans',
            ],
        ),
        (
            'concerts-comedy',
            'Concerts & Comedy',
            [
                'Ed Sheeran',
                'Kevin Hart',
                'Taylor Swift',
                'Andrea Bocelli',
                'Dave Chappelle',
                'Coldplay',
                'Beyonce',
                'Lady Gaga',
            ],
        ),
        (
            'other-events',
            'Other Events',
            ['Festivals', 'Boxing', 'Tennis', 'NFL', 'Rugby', 'Formula 1', 'Cricket', 'All sports'],
        ),
        ('browse-by', 'Browse by', ['Venues', 'Cities', 'Countries']),
        (
            'tickets-by-city',
            'Tickets by City',
            ['London', 'Liverpool', 'Manchester', 'Barcelona', 'Paris', 'Rome', 'Madrid', 'Munich'],
        ),
        (
            'company-help',
            'Company & Help',
            [
                'About Us',
                'FAQs',
                'Contact Us',
                'WhatsApp Support',
                'Track Order',
                'Sell Tickets',
                'Blog',
                'Careers',
            ],
        ),
    ]
    from cms.catalog.navigation import _label_lookup_keys, navigation_href_index

    # Lite index once — avoid rebuilding full mega trees per footer link during seed.
    footer_href_index = navigation_href_index(lite=True)

    def _footer_href(label: str) -> str:
        for key in _label_lookup_keys(label):
            hit = footer_href_index.get(key)
            if hit:
                return hit
        return f'/{_slug(label)}'

    for menu_index, (key, label, links) in enumerate(column_groups, start=1):
        menu = _menu(page, key, label, 30 + menu_index * 10)
        for link_index, name in enumerate(links, start=1):
            _item(menu, name, _footer_href(name), link_index * 10)

    quick = _seed_footer_quick_links(page)
    # Persisted href sync is slow on large catalogs; API resolves via public_nav_href.
    # Run manually: python manage.py repair_footer_nav_hrefs

    social = _menu(page, 'social', 'Social', 210)
    for index, (name, href) in enumerate(
        [
            ('Facebook', 'https://www.facebook.com/1boxofficeservices/'),
            ('Instagram', 'https://www.instagram.com/1boxoffice_tickets/'),
            ('TikTok', 'https://www.tiktok.com/@1boxoffice'),
            ('YouTube', 'https://www.youtube.com/@1BoxOffice'),
            ('X', 'https://x.com/1BoxOfficeHQ'),
        ],
        start=1,
    ):
        _item(social, name, href, index * 10, open_in_new_tab=True, extra={'network': name.lower()})

    return page


def seed_homepage() -> SitePage:
    page = _page(
        SitePage.TYPE_HOMEPAGE,
        '1boxoffice',
        '1BoxOffice homepage',
        seo_title='1BoxOffice — Buy & Sell Tickets for Sports, Concerts & Live Events',
        seo_description=(
            'Find verified tickets for football, Formula 1, concerts and live events worldwide. '
            'Every order is 150% guaranteed.'
        ),
        extra={'canonical_path': '/'},
    )

    hero_bg = '/images/hero-stadium.jpg'
    _section(
        page,
        'hero',
        10,
        heading='Buy Football, F1 & Concert Tickets',
        subheading='Find Verified Tickets For Football, Formula 1, Concerts And Live Events Worldwide.',
        background_image_url=hero_bg,
        extra={
            'search_placeholder': 'Search team, artist, event or city…',
            'search_endpoint': '/api/search/',
            'trust_line': 'The best marketplace for live event tickets since 2006. Every order is 150% guaranteed.',
            'background_image': hero_bg,
            'heading_tag': 'h1',
            'subheading_tag': 'h2',
            **HOMEPAGE_CATALOG_SECTION_EXTRA['hero'],
        },
    )

    _section(
        page,
        'featured-events',
        20,
        heading='Find Your Next Live Moment',
        subheading="What's Hot Right Now",
        cta_label='Browse all events',
        cta_href='/events',
        extra=dict(HOMEPAGE_CATALOG_SECTION_EXTRA['featured-events']),
    )

    _section(
        page,
        'popular-competitions',
        30,
        heading='Popular Competitions',
        subheading='The Biggest Stages',
        cta_label='See all',
        cta_href='/competitions',
        extra=dict(HOMEPAGE_CATALOG_SECTION_EXTRA['popular-competitions']),
    )

    _section(
        page,
        'teams',
        40,
        heading='Browse By Football Team',
        subheading='Follow Your Club',
        cta_label='View all clubs',
        cta_href='/teams',
        extra=dict(HOMEPAGE_CATALOG_SECTION_EXTRA['teams']),
    )

    reviews = _section(
        page,
        'reviews',
        50,
        heading='What Football Fans Say About Us',
        subheading='Verified Reviews',
        extra={'rating': '4.0', 'review_count': 330, 'source': 'Trustpilot', 'content_source': 'cms'},
    )
    for index, (title, body, author, country, date, stars) in enumerate(FOOTBALL_TICKETS_REVIEWS[:6], start=1):
        _card(
            reviews,
            title,
            index * 10,
            body=body,
            extra=review_item_extra(author, country, date, stars),
        )

    _section(
        page,
        'brand-story',
        60,
        heading='Tickets for the live events you care about.',
        subheading='Live is better in person',
        body='Sports, concerts and more. Verified tickets, real people on support, and every order guaranteed.',
        extra={
            'highlight_text': 'you care about.',
            'badges': ['150% guarantee', 'Trustpilot 4.6★'],
            'mosaic': {
                'football_field': '/images/football-field.jpg',
                'football_hero': '/images/football-hero.jpg',
                'concert': '/images/concert-crowd.jpg',
                'football_ball': '/images/football-ball.jpg',
                'mosaic_football': _asset('/assets/mosaic-football.jpg'),
                'mosaic_stadium': _asset('/assets/mosaic-stadium.jpg'),
            },
            'source': 'cms',
        },
    )

    why = _section(
        page,
        'why-us',
        70,
        heading='Confidence, Built In — On Every Order.',
        subheading='Why Fans Choose 1boxoffice',
    )
    for index, (title, body) in enumerate(
        [
            ('150% Ticket Guarantee', 'Every order backed by our industry-leading guarantee.'),
            ('Trusted Since 2006', '20+ years of getting fans into the seats they want.'),
            ('SSL Secure Checkout', 'Bank-grade encryption on every transaction.'),
            ('Fast, Verified Delivery', 'Verified tickets delivered on time, every time.'),
            ('Rated Great on Trustpilot', 'Thousands of five-star reviews from real fans.'),
            ('24/7 Fan Support', 'Real humans, on chat, email and WhatsApp — anytime.'),
        ],
        start=1,
    ):
        _card(why, title, index * 10, body=body)

    stats = _section(
        page,
        'stats',
        80,
        heading='The Marketplace Built Around Live Moments.',
        subheading='Proven At Global Scale',
        extra={'kicker': 'Trusted by fans since 2006', **HOMEPAGE_CATALOG_SECTION_EXTRA['stats']},
    )

    seo = _section(
        page,
        'seo-content',
        90,
        heading='A simpler way to buy live event tickets',
        subheading='About 1BoxOffice',
        body=(
            '1BoxOffice is a ticket marketplace for sports, concerts and live events. '
            'We have helped fans since 2006, with verified sellers and a 150% money-back guarantee.'
        ),
        cta_label='About us',
        cta_href='/about',
    )
    for index, (title, body) in enumerate(
        [('150%', 'Money Back Guarantee'), ('24/7', 'Customer support'), ('2006', 'Trusted since')],
        start=1,
    ):
        _card(seo, title, index * 10, body=body)

    _section(
        page,
        'marketplace',
        100,
        heading='Buy and sell tickets worldwide',
        subheading='Global resale marketplace',
        body='Sold out elsewhere? On 1BoxOffice you are still in the stadium — for football, Formula 1, concerts and live shows, checked out securely with a 150% Money Back Guarantee.',
        cta_label='Sell tickets',
        cta_href='/sell-tickets',
        extra={
            'images': {
                'football': _asset('/assets/mosaic-football.jpg'),
                'concert': _asset('/assets/mosaic-concert.jpg'),
                'f1': _asset('/assets/mosaic-f1.jpg'),
                'stadium': _asset('/assets/mosaic-stadium.jpg'),
            }
        },
    )

    guides = _section(
        page,
        'guides',
        110,
        heading='Events and Guides',
        subheading='Guides & News',
        cta_label='Read the blog',
        cta_href='/blog',
    )
    for index, (title, subtitle, body) in enumerate(
        [
            ('How to buy World Cup 2026 tickets safely', 'World Cup 2026 · Jun 4, 2026', 'Everything you need to know before the tournament kicks off.'),
            ('Champions League final: seating & pricing guide', 'Guide · May 28, 2026', 'Compare stands, sightlines and price bands before you commit.'),
            ('The summer 2026 stadium tour calendar', 'Concerts · May 20, 2026', 'From Coldplay to Taylor Swift — the tours worth planning a trip around.'),
        ],
        start=1,
    ):
        article_images = [
            _asset('/assets/mosaic-stadium.jpg'),
            _asset('/assets/mosaic-football.jpg'),
            _asset('/assets/mosaic-concert.jpg'),
        ]
        _card(
            guides,
            title,
            index * 10,
            subtitle=subtitle,
            body=body,
            href='/blog',
            image_url=article_images[index - 1],
        )

    _section(
        page,
        'newsletter',
        120,
        heading='Subscribe & score exclusive deals',
        body='Early access to World Cup, F1 and top concert releases. No spam, unsubscribe anytime.',
        cta_label='Subscribe',
        extra={
            'placeholder': 'Enter your email',
            'subscribe_endpoint': '/api/subscribe/',
        },
    )
    _section(page, 'big-events', 50, heading='Big Events Coming Up',
             subheading="Don't Miss", extra=dict(HOMEPAGE_CATALOG_SECTION_EXTRA['big-events']))
    repair_homepage_catalog_sections(page)
    return page


def seed_auth() -> SitePage:
    trust = 'Every order protected by our 150% money-back guarantee'
    page = _page(
        SitePage.TYPE_AUTH,
        'auth',
        'Login & signup modals',
        seo_title='1BoxOffice — Sign in',
        seo_description='Sign in or create an account to buy and sell event tickets.',
        extra={'trust_badge': trust},
    )
    _section(
        page,
        'login',
        10,
        heading='Login',
        subheading='Sign in to track orders and manage your account.',
        extra={
            'modal': 'login',
            'tab_login': 'Login',
            'tab_signup': 'Sign up',
            'email_label': 'Email address',
            'email_placeholder': 'you@example.com',
            'password_label': 'Password',
            'password_placeholder': 'Enter your password',
            'remember_me_label': 'Remember me',
            'forgot_password_label': 'Forgot password?',
            'submit_label': 'Sign in',
            'footer_prompt': "Don't have an account?",
            'footer_link_label': 'Sign up',
            'trust_badge': trust,
        },
    )
    _section(
        page,
        'signup',
        20,
        heading='Sign up',
        subheading='Create your account to buy and sell tickets with confidence.',
        extra={
            'modal': 'signup',
            'tab_login': 'Login',
            'tab_signup': 'Sign up',
            'full_name_label': 'Full name',
            'full_name_placeholder': 'Your full name',
            'email_label': 'Email address',
            'email_placeholder': 'you@example.com',
            'password_label': 'Password',
            'password_placeholder': 'Create a password',
            'confirm_password_label': 'Confirm password',
            'confirm_password_placeholder': 'Confirm your password',
            'terms_prefix': 'I agree to the',
            'terms_label': 'Terms & Conditions',
            'terms_href': '/terms-and-conditions',
            'privacy_label': 'Privacy Policy',
            'privacy_href': '/legal-privacy-policy',
            'submit_label': 'Create account',
            'footer_prompt': 'Already have an account?',
            'footer_link_label': 'Sign in',
            'trust_badge': trust,
        },
    )
    _section(
        page,
        'forgot-password',
        30,
        heading='Forgot password',
        subheading="Enter your email address and we'll send you a verification code to reset your password.",
        cta_label='Send verification code',
        extra={
            'modal': 'forgot_password',
            'email_label': 'Email address',
            'email_placeholder': 'you@example.com',
            'submit_label': 'Send verification code',
            'back_to_login_label': 'Back to sign in',
            'trust_badge': trust,
        },
    )
    _section(
        page,
        'reset-password',
        40,
        heading='Reset password',
        subheading='Enter the code we emailed you and choose a new password.',
        cta_label='Update password',
        extra={
            'modal': 'reset_password',
            'email_label': 'Email address',
            'email_placeholder': 'you@example.com',
            'otp_label': 'Verification code',
            'otp_placeholder': '6-digit code',
            'password_label': 'New password',
            'password_placeholder': 'Enter a new password',
            'confirm_password_label': 'Confirm new password',
            'confirm_password_placeholder': 'Confirm your new password',
            'submit_label': 'Update password',
            'back_to_login_label': 'Back to sign in',
            'success_title': 'Password updated',
            'success_message': 'Your password has been changed. You can continue with your new password.',
            'trust_badge': trust,
        },
    )
    return page


def seed_request_ticket() -> SitePage:
    trust = 'Every order protected by our 150% money-back guarantee'
    page = _page(
        SitePage.TYPE_REQUEST_TICKET,
        'request-ticket',
        'Request ticket',
        seo_title='Request Ticket | 1BoxOffice',
        seo_description=(
            'Request tickets for events not listed on 1BoxOffice. Our team will try to source '
            'verified listings for you.'
        ),
        extra={
            'trust_badge': trust,
            'submit_endpoint': '/api/request-ticket/',
            'help_email': 'help@1boxoffice.com',
            'breadcrumbs': [
                {'label': 'Home', 'href': '/'},
                {'label': 'Request Ticket', 'href': '/request-ticket'},
            ],
        },
    )
    _section(
        page,
        'hero',
        10,
        heading='Request Ticket',
        subheading='Cannot find the event or seats you need? Tell us what you are looking for.',
        body=(
            'Submit a ticket request and our team will search the marketplace for verified listings. '
            'A request fee may apply and is credited toward your order if you accept an offer.'
        ),
        extra={'heading_tag': 'h1'},
    )
    _section(
        page,
        'form',
        20,
        heading='Your request',
        subheading='Fill in as much detail as you can so we can match you faster.',
        cta_label='Submit request',
        extra={
            'submit_endpoint': '/api/request-ticket/',
            'full_name_label': 'Full name',
            'full_name_placeholder': 'Your full name',
            'email_label': 'Email address',
            'email_placeholder': 'you@example.com',
            'phone_label': 'Phone (optional)',
            'phone_placeholder': '+44 …',
            'event_name_label': 'Event or match',
            'event_name_placeholder': 'e.g. Arsenal vs Chelsea',
            'event_date_label': 'Preferred date',
            'event_date_placeholder': 'e.g. 15 March 2026',
            'venue_label': 'Venue or city (optional)',
            'venue_placeholder': 'e.g. Emirates Stadium, London',
            'quantity_label': 'Number of tickets',
            'quantity_placeholder': '2',
            'seating_label': 'Seating preference',
            'seating_placeholder': 'e.g. Longside lower tier, together',
            'budget_label': 'Budget per ticket (optional)',
            'budget_placeholder': 'e.g. £150',
            'message_label': 'Additional details',
            'message_placeholder': 'Membership requirements, away section, accessibility needs…',
            'fee_notice': (
                'A request fee may be charged when you submit. If we find tickets and you accept the offer, '
                'the fee is applied to your order. If you decline the offered price, the fee covers the '
                'sourcing service.'
            ),
            'privacy_notice': 'We use your details only to process this request and contact you about offers.',
            'submit_label': 'Submit request',
            'success_title': 'Request received',
            'success_message': (
                'Thank you — our team will review your request and email you if we can source tickets.'
            ),
            'trust_badge': trust,
            'fields': [
                'full_name',
                'email',
                'phone',
                'event_name',
                'event_date',
                'venue',
                'quantity',
                'seating',
                'budget',
                'message',
            ],
        },
    )
    faqs = _section(page, 'faqs', 30, heading='Request ticket FAQs')
    if not faqs.items.exists():
        rows = [
            (
                'When will I hear back?',
                'We aim to respond by email as soon as sourcing options are available — timing depends on the event.',
            ),
            (
                'Is there a fee?',
                'A request fee may apply on submission. It is credited if you purchase offered tickets, per our terms.',
            ),
            (
                'What if tickets are not found?',
                'We will let you know by email. Any applicable fee terms are explained before you pay.',
            ),
        ]
        for index, (title, body) in enumerate(rows, start=1):
            _card(faqs, title, index * 10, body=body)
    return page


TRUSTPILOT_REVIEW_URL = 'https://www.trustpilot.com/review/www.1boxoffice.com'

FOOTBALL_TICKETS_SECTION_KEYS = [
    'hero',
    'upcoming-fixtures',
    'featured-fixtures',
    'popular-competitions',
    'stats',
    'teams',
    'major-leagues',
    'tournaments',
    'reviews',
    'how-to-buy',
    'why-us',
    'ticket-prices',
    'hospitality',
    'no-membership',
    'season-calendar',
    'football-history',
    'match-types',
    'faqs',
]


def seed_football_tickets_page() -> SitePage:
    from cms.hub_slugs import reclaim_slug_for_hub

    reclaim_slug_for_hub('football-tickets')
    page, _ = SitePage.objects.update_or_create(
        slug='football-tickets',
        defaults={
            'title': 'Football Tickets',
            'page_type': SitePage.TYPE_CATEGORY_HUB,
            'is_published': True,
            'seo_title': 'Football Tickets Online {season} | Buy & Sell | 1BoxOffice',
            'seo_description': (
                'Buy verified football tickets for the Premier League, Champions League, La Liga, '
                'internationals and more. Every order is 150% guaranteed.'
            ),
            'extra': {
                'catalog_nav_slug': 'football-tickets',
                'breadcrumbs': [
                    {'label': 'Home', 'href': '/'},
                    {'label': 'Football', 'href': '/football-tickets'},
                ],
            },
        },
    )
    _section(
        page,
        'hero',
        10,
        heading='Football Tickets',
        subheading='Browse All Football Games',
        extra={
            'search_placeholder': 'Search team, competition or fixture…',
            'search_endpoint': '/api/search/',
            'heading_tag': 'h1',
            'subheading_tag': 'p',
        },
    )
    _section(
        page,
        'upcoming-fixtures',
        20,
        heading='Upcoming Across Football',
        subheading='Cross-League Calendar',
        cta_label='View all fixtures',
        cta_href='/events',
        extra={'source': 'catalog', 'limit': 8},
    )
    _section(
        page,
        'featured-fixtures',
        30,
        heading='Featured Football Fixtures',
        subheading="Don't Miss These",
        cta_label='See all events',
        cta_href='/events',
        extra={'source': 'catalog', 'limit': 7},
    )
    _section(
        page,
        'popular-competitions',
        40,
        heading='Popular Competitions',
        subheading='The Biggest Stages',
        cta_label='Explore leagues',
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
    _section(
        page,
        'teams',
        60,
        heading='Browse By Team',
        subheading='Shop By Club Or Nation',
        body="Jump straight to verified ticket listings for Europe's biggest clubs and national teams.",
        cta_label='View all clubs',
        cta_href='/teams',
        extra={'source': 'catalog', 'limit': 32},
    )
    _section(
        page,
        'major-leagues',
        70,
        heading='Major Football Leagues',
        subheading='League Explorer',
        body='From the Premier League to Ligue 1 — browse verified listings for every top-flight competition.',
        extra={'source': 'catalog', 'limit': 5},
    )
    _section(
        page,
        'tournaments',
        80,
        heading='Football Competitions',
        subheading='All Competitions',
        extra={
            'source': 'catalog',
            'layout': 'tournaments_accordion',
            'accordion_label': 'Tournaments',
        },
    )
    reviews = _section(
        page,
        'reviews',
        90,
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

    how = _section(
        page,
        'how-to-buy',
        100,
        heading='How To Buy Football Tickets On 1boxoffice',
        subheading='Simple Checkout',
    )
    for index, (title, body) in enumerate(
        [
            ('Choose your match', 'Search for the football match you want to attend and select it from the listings.'),
            ('Sign in or create your account', 'Sign in or create your account by entering your details.'),
            ('Compare listings', 'Compare available listings by stand, section, ticket quantity and price.'),
            (
                'Check seat & delivery details',
                'Check whether the seats are together and review the delivery method and any seller notes.',
            ),
            ('Complete secure checkout', 'Complete secure checkout.'),
            (
                'Follow delivery & entry instructions',
                'Follow the delivery and entry instructions attached to your order. You can track your order using '
                'your order ID, surname and email.',
            ),
        ],
        start=1,
    ):
        _card(how, title, index * 10, body=body, extra={'step': index})

    why = _section(
        page,
        'why-us',
        110,
        heading='Why Fans Choose 1boxoffice For Football Tickets',
        subheading='Our Benefits',
    )
    for index, (title, body) in enumerate(
        [
            ('20+ Years Online', 'We have been online helping fans for more than 20+ years.'),
            ('SSL Secure Checkout', 'High levels of data encryption — we do not share your data with third parties.'),
            ('Fast Secure Delivery', 'All tickets are guaranteed to be delivered on time.'),
            ('150% Ticket Guarantee', 'Your tickets are guaranteed no matter what.'),
            ('Trusted and Verified Tickets', 'Providing your audience with a secure and reliable experience.'),
            ('Top-rated Support and Transparency', 'Ensuring clear communication and collaboration.'),
        ],
        start=1,
    ):
        _card(why, title, index * 10, body=body)

    _section(
        page,
        'ticket-prices',
        112,
        heading='Football Ticket Prices On The Resale Market',
        subheading='What to expect',
        body=(
            'Prices vary by competition, teams, stadium and seat location. High-profile derbies, knockout ties and '
            'finals sit at the top of the range, while lower-profile league fixtures tend to be more accessible. '
            'The ranges below are indicative — live listings may sit above or below them depending on availability '
            'and how close the match is to kick-off.'
        ),
        extra={
            'footnote': (
                'Prices shown in GBP and indicative only. Matches involving clubs with large travelling fanbases '
                'tend to carry higher pricing than fixtures with more localised demand.'
            ),
            'pricing_table': {
                'columns': ['Competition', 'Standard seats', 'Premium / central', 'Hospitality'],
                'rows': [
                    ['Premier League', '£40–£200', '£150–£450', '£400–£1,500'],
                    ['La Liga', '£35–£250', '£120–£500', '£350–£2,000'],
                    ['Serie A', '£25–£180', '£100–£400', '£300–£1,200'],
                    ['Bundesliga', '£20–£150', '£80–£350', '£250–£1,000'],
                    ['UCL', '£100–£350', '£250–£600', '£700–£3,000+'],
                    ['Europa League', '£40–£175', '£100–£350', '£300–£1,200'],
                    ['World Cup (group stage)', '£80–£300', '£200–£600', '£800–£3,500+'],
                    ['FA Cup (final)', '£100–£350', '£250–£600', '£600–£2,500'],
                ],
            },
        },
    )

    hospitality = _section(
        page,
        'hospitality',
        113,
        heading='Football Hospitality Tickets',
        subheading='Elevated matchday',
        body=(
            'Hospitality tickets offer an upgraded matchday experience beyond standard admission — typically premium '
            'seating, private lounges, dedicated entrances and, at some venues, concierge services. Demand is highest '
            'for knockout matches, cup finals and marquee league fixtures.'
        ),
        extra={'kicker': 'VIP & lounge access'},
    )
    for index, (title, body) in enumerate(
        [
            (
                'Club-level / premium seating',
                'Upgraded central seats with access to an exclusive concourse or club lounge — lighter than full '
                'corporate hospitality but above standard admission.',
            ),
            (
                'Lounge hospitality',
                'Premium padded seating with access to a shared hospitality lounge, usually with pre-match food and '
                'selected drinks.',
            ),
            (
                'Restaurant hospitality',
                'Premium seating combined with a hosted dining experience before the match, sometimes with a formal '
                'food service.',
            ),
            (
                'Private boxes / executive suites',
                'Enclosed or semi-private suites for groups, often including premium catering, drinks and dedicated '
                'service.',
            ),
            (
                'VIP hospitality',
                'Top-tier access that may include the best seating areas, fine dining, exclusive lounges and enhanced '
                'guest services.',
            ),
        ],
        start=1,
    ):
        _card(hospitality, title, index * 10, body=body)

    _section(
        page,
        'no-membership',
        114,
        heading='Buy Football Tickets Without A Club Membership',
        subheading='No membership needed',
        body=(
            'Most major clubs sell tickets through priority windows that favour members and season-ticket holders, '
            'making it difficult for international fans, occasional match-goers and families to access tickets through '
            'official channels. A marketplace like 1BoxOffice gives you an alternative route: compare listings for any '
            'fixture, review seating and delivery options, and complete your purchase securely online — particularly '
            'useful when official allocations sell out within minutes.'
        ),
    )

    season = _section(
        page,
        'season-calendar',
        115,
        heading='How The Football Season Works',
        subheading='Plan ahead',
        body=(
            'The European football calendar follows a broadly consistent rhythm each year — useful to know when '
            'planning which matches to target and when to book.'
        ),
    )
    for index, (period, summary, ticket_impact) in enumerate(
        [
            (
                'Jul – Aug',
                'Pre-season friendlies; domestic leagues begin; UCL & UEL qualifying rounds',
                'League fixtures go on sale; early European ties available',
            ),
            (
                'Sep – Dec',
                'Leagues in full swing; UCL/UEL league phases; international windows; domestic cup early rounds',
                'Peak fixture volume; widest choice of matches and prices',
            ),
            (
                'Jan – Feb',
                'Mid-season transfer window; domestic cups reach later rounds; UCL knockout playoffs begin',
                'Cup ties and European knockouts drive demand',
            ),
            (
                'Mar – May',
                'Title races intensify; UCL quarter-finals to final; domestic cup semis and finals',
                'Highest-demand period; prices peak for finals',
            ),
            (
                'Jun (tournament years)',
                'World Cup or European Championship, alternating every two years',
                'Tickets release in phases; demand far exceeds supply for knockouts',
            ),
        ],
        start=1,
    ):
        _card(
            season,
            period,
            index * 10,
            body=summary,
            extra={'ticket_impact': ticket_impact},
        )

    history = _section(
        page,
        'football-history',
        116,
        heading='A Brief History Of Football',
        subheading='Where it all began',
        body=(
            "The earliest recognised kicking games date back over two thousand years, but the modern game was "
            "codified in England in the second half of the nineteenth century — and grew into the world's most "
            'popular sport, watched by billions and filling stadiums of 80,000 or more.'
        ),
    )
    for index, (year, title, body) in enumerate(
        [
            ('1863', 'The FA founded in London', "The world's first football governing body; published the Laws of the Game"),
            ('1871', 'FA Cup established', "The world's oldest national football competition"),
            ('1872', 'First official international', 'Scotland 0–0 England — the first recognised international match'),
            ('1888', 'The Football League founded', "The world's first professional league, with 12 clubs"),
            ('1904', 'FIFA founded in Paris', "Football's international governing body, now with 211 members"),
            ('1930', 'First World Cup, Uruguay', 'Uruguay beat Argentina 4–2 in the inaugural final'),
            ('1955', 'First European Cup', 'Now the Champions League — Real Madrid won the first five editions'),
            ('1992', 'Premier League & Champions League launch', 'Transformed football commercially'),
        ],
        start=1,
    ):
        _card(history, title, index * 10, body=body, extra={'year': year})

    match_types = _section(
        page,
        'match-types',
        117,
        heading='Types Of Football Matches',
        subheading='Two calendars, one sport',
    )
    _card(
        match_types,
        'Club Football',
        10,
        body=(
            'Domestic leagues run from August or September through to May or June, with teams playing home and away '
            'fixtures almost every week. Beyond the league, clubs compete in domestic cups and continental tournaments '
            'like the Champions League, Europa League and Conference League — where knockout stakes and away-heavy '
            'crowds add intensity.'
        ),
        extra={'variant': 'club'},
    )
    _card(
        match_types,
        'International Football',
        20,
        body=(
            'National teams compete in tournaments and qualifiers such as the World Cup, the European Championship '
            'and the Nations League. Fixtures are played in set windows — typically September, October, November, '
            'March and June — overlapping with, but not competing against, the club calendar.'
        ),
        extra={'variant': 'international'},
    )

    faqs = _section(
        page,
        'faqs',
        120,
        heading='Faqs About Football Tickets',
        subheading='Good to know',
        body=(
            'Answers to the questions fans ask most often about buying, pricing, delivery and entry for football '
            'matches on 1BoxOffice.'
        ),
    )
    faq_rows = [
        (
            'How much do football tickets cost?',
            'Prices depend on the competition, the fixture and the seat location. Standard seats for a domestic league '
            'game can start around £20–£40, while knockout ties, finals and hospitality packages run considerably higher '
            '— see the price table above for typical ranges.',
        ),
        (
            'Can I buy football tickets without a membership or season ticket?',
            'Yes. Official club channels often prioritise members and season-ticket holders, but a marketplace like '
            '1BoxOffice lets you compare listings for any fixture without needing a membership.',
        ),
        (
            'When do football tickets go on sale?',
            'It varies by club and competition. League fixtures typically go on sale weeks or months ahead; cup and '
            'tournament tickets are often released in phases closer to the draw.',
        ),
        (
            'How are football tickets delivered?',
            'Delivery methods vary by seller and can include mobile transfer, e-ticket, or courier delivery — the '
            'checkout page shows the exact method before you buy.',
        ),
        (
            'What is the difference between club football and international football tickets?',
            'Club tickets are for domestic league, cup and continental fixtures played almost weekly. International '
            'tickets are for national-team matches, played in set windows throughout the year.',
        ),
        (
            'Are football hospitality tickets available on 1BoxOffice?',
            'Yes — hospitality packages are listed for most major league fixtures, European ties and international '
            'tournaments, ranging from club-level seating to full VIP experiences.',
        ),
        (
            'Can I buy football tickets from another country?',
            'Yes. 1BoxOffice supports international buyers with multicurrency checkout, so you can purchase tickets '
            'for matches around the world.',
        ),
        (
            'What should I check before buying resale football tickets?',
            'Check the seat location and section, whether seats are together, the delivery method, and any seller '
            'notes before completing checkout.',
        ),
        (
            'Can I attend a football match as a neutral fan?',
            'In most cases, yes — though some derbies and rivalry fixtures restrict away or neutral areas for safety '
            'reasons.',
        ),
        (
            'How far in advance should I book football tickets?',
            'Booking as early as possible gives the widest choice of sections and prices, especially for high-demand '
            'fixtures that sell out quickly.',
        ),
        (
            'Are resale football tickets safe to buy?',
            'Every ticket purchased through 1BoxOffice is covered by a 150% money-back guarantee, with secure SSL '
            'checkout.',
        ),
        (
            'What happens if a football match is postponed or cancelled?',
            "You'll be notified with updated instructions for your order — refund and exchange options depend on the "
            'specific circumstances of the postponement or cancellation.',
        ),
        (
            'Can I buy football tickets for two or more people seated together?',
            'Yes — listings show ticket quantity, so you can filter for seats that are together before you buy.',
        ),
        (
            'What is the difference between standard and hospitality football tickets?',
            'Standard tickets are general admission seating. Hospitality adds premium seating plus extras such as '
            'lounge access, dining and dedicated entrances.',
        ),
        (
            'Do I need an ID to enter a football stadium?',
            'Many stadiums and ticket types require ID matching the name on the order, particularly for mobile transfer '
            'tickets — check your order\'s entry instructions.',
        ),
        (
            'Can I buy away tickets for football matches on 1BoxOffice?',
            'Yes, subject to availability — away allocations are often more limited than home tickets.',
        ),
        (
            'Which seats offer the best view at a football stadium?',
            'Central seats at a mid-tier height, roughly level with the halfway line, generally offer the best overall '
            'view of the pitch.',
        ),
        (
            'Why are some football tickets more expensive than others?',
            'Pricing reflects supply and demand — high-profile derbies, knockout ties, finals and clubs with large '
            'travelling fanbases sit at the top of the range.',
        ),
        (
            'Can I buy World Cup tickets on 1BoxOffice?',
            'Yes — World Cup listings are available across group-stage, knockout and final tickets as they become '
            'available.',
        ),
        (
            'What is the 1BoxOffice 150% money-back guarantee?',
            'Every football ticket bought through 1BoxOffice is protected — if something goes wrong with your order, '
            "you're covered for 150% of your purchase price.",
        ),
    ]
    for index, (title, body) in enumerate(faq_rows, start=1):
        _card(faqs, title, index * 10, body=body)

    return page


