"""Admin sidebar: More Tickets mega-menu (Pages & UI)."""
from __future__ import annotations

from django.urls import reverse

from cms.pages.kinds import DIRECTORY_CITIES, DIRECTORY_COUNTRIES, DIRECTORY_VENUES

# Company/help CMS pages shown under More Tickets (storefront mega-menu + careers).
MORE_TICKETS_COMPANY_SLUGS: frozenset[str] = frozenset(
    {
        'about-us',
        'faqs',
        'contact-us',
        'whatsapp-support',
        'track-order',
        'sell-tickets',
        'blog',
        'careers',
    }
)

MORE_TICKETS_COMPANY_NAV: tuple[tuple[str, str, str], ...] = (
    ('track-order', 'Track order', 'ticket'),
    ('faqs', 'FAQs', 'page'),
    ('contact-us', 'Contact us', 'page'),
    ('whatsapp-support', 'WhatsApp support', 'page'),
    ('sell-tickets', 'Sell tickets', 'ticket'),
    ('about-us', 'About 1BoxOffice', 'building'),
    ('blog', 'Blog', 'page'),
    ('careers', 'Careers', 'users'),
)

MORE_TICKETS_HUB_ACTIVE = 'more-tickets-hub'

# Matches storefront `VenuesExperience` / `venues-directory-content.ts` (preview only).
VENUES_HERO_INTRO_FALLBACK = (
    'Looking for official football team tickets? 1BoxOffice connects you to the biggest matches '
    'across Europe and beyond from international football matches such as the 2026 World Cup to '
    'top club competitions like the Champions League & Premier League. Whether you are planning '
    'ahead or buying last minute, secure your seats safely with instant booking, trusted sellers, '
    'and guaranteed delivery.'
)
VENUES_FEATURE_KEYS = (
    'premier-league-grounds',
    'european-grounds',
    'world-cup-stadiums',
    'arenas',
)


def venues_directory_preview_context() -> dict:
    return {
        'venues_directory_preview': True,
        'venues_hero_intro_fallback': VENUES_HERO_INTRO_FALLBACK,
        'venues_feature_keys': VENUES_FEATURE_KEYS,
    }


# Matches storefront `CitiesExperience` / `cities-directory-content.ts` (preview only).
CITIES_FEATURE_KEYS = (
    'middle-east-gulf',
    'united-kingdom-cities',
    'germany-cities',
    'france-spain-italy-cities',
    'europe-capitals',
)
CITIES_FEATURE_DARK_KEYS = frozenset({'united-kingdom-cities', 'france-spain-italy-cities'})


def cities_directory_preview_context() -> dict:
    return {
        'cities_directory_preview': True,
        'cities_feature_keys': CITIES_FEATURE_KEYS,
        'cities_feature_dark_keys': CITIES_FEATURE_DARK_KEYS,
    }


# Matches storefront `CountriesExperience` / `countries-directory-content.ts` (preview only).
COUNTRIES_FEATURE_KEYS = (
    'browse-europe',
    'browse-middle-east',
)
COUNTRIES_FEATURE_DARK_KEYS = frozenset({'browse-middle-east'})


def countries_directory_preview_context() -> dict:
    return {
        'countries_directory_preview': True,
        'countries_feature_keys': COUNTRIES_FEATURE_KEYS,
        'countries_feature_dark_keys': COUNTRIES_FEATURE_DARK_KEYS,
    }


# Matches storefront `FaqsExperience` / `faqs-content.ts` (preview only).
def faqs_page_preview_context() -> dict:
    return {'faqs_page_preview': True}


# Matches storefront `ContactExperience` / `contact-content.ts` (preview only).
def contact_us_page_preview_context() -> dict:
    return {'contact_us_page_preview': True}


# Matches storefront `AboutExperience` / `about-content.ts` (preview only).
ABOUT_DEDICATED_SECTION_KEYS = frozenset(
    {
        'hero',
        'trust-safety',
        'premier-league',
        'la-liga',
        'contact',
        'why-us',
        'reviews',
        'stats',
        'newsletter',
    }
)
ABOUT_SECTION_LAYOUTS: dict[str, str] = {
    'foundation-and-evolution': 'split',
    'our-presence-across-the-globe': 'regions',
    'global-presence-and-strategic-connections': 'split',
    'seamless-services-across-borders': 'services',
    'customer-centric-approach': 'split-dark',
    'our-values': 'values',
    'partnerships': 'split',
}


def about_us_page_preview_context() -> dict:
    return {
        'about_us_page_preview': True,
        'about_dedicated_section_keys': ABOUT_DEDICATED_SECTION_KEYS,
        'about_section_layouts': ABOUT_SECTION_LAYOUTS,
    }


def sell_tickets_page_preview_context() -> dict:
    return {'sell_tickets_page_preview': True}


def _blog_preview_card(post) -> dict:
    from cms.blog_posts import _format_published

    return {
        'title': post.title,
        'excerpt': post.excerpt,
        'href': post.href or f'/blog/{post.slug}',
        'image_url': post.image_url or '',
        'badge': post.category_label or '',
        'topic_label': post.topic_label or '',
        'date': _format_published(post.published_at),
    }


def blog_page_preview_context() -> dict:
    """Live BlogPost cards + compact pager so the workspace preview matches /blog."""
    from cms.blog_posts import blog_grid_per_page, blog_pagination_items, featured_blog_post
    from cms.models import BlogPost, PageSection

    featured = featured_blog_post()
    qs = BlogPost.objects.filter(is_published=True).order_by(
        '-published_at',
        'sort_order',
        'id',
    )
    if featured:
        qs = qs.exclude(pk=featured.pk)
    total = qs.count()
    per_page = blog_grid_per_page()
    total_pages = (total + per_page - 1) // per_page if per_page else 0
    posts = [_blog_preview_card(row) for row in qs[:per_page]]
    hero_extra = (
        PageSection.objects.filter(page__slug='blog', key='hero').values_list('extra', flat=True).first()
        or {}
    )
    show_search = True if not isinstance(hero_extra, dict) else hero_extra.get('show_search', True) is not False
    return {
        'blog_page_preview': True,
        'blog_featured': _blog_preview_card(featured) if featured else None,
        'blog_posts': posts,
        'blog_pagination_items': blog_pagination_items(1, total_pages),
        'blog_total_pages': total_pages,
        'blog_has_next': total_pages > 1,
        'blog_show_search': show_search,
        **blog_posts_admin_panel(limit=8),
    }


def blog_posts_admin_panel(*, limit: int = 8) -> dict:
    """Compact BlogPost list for the More Tickets blog workspace."""
    from cms.models import BlogPost

    qs = BlogPost.objects.order_by('-is_featured', '-published_at', 'sort_order', 'id')
    return {
        'blog_posts_panel': True,
        'blog_posts_panel_rows': list(qs[:limit]),
        'blog_posts_total': qs.count(),
        'blog_posts_published': qs.filter(is_published=True).count(),
    }


# Storefront paths that differ from CMS slugs (e.g. /en/contact).
MORE_TICKETS_COMPANY_STOREFRONT_PATH: dict[str, str] = {
    'about-us': 'about',
    'contact-us': 'contact',
}


def more_tickets_company_storefront_path(slug: str) -> str:
    return MORE_TICKETS_COMPANY_STOREFRONT_PATH.get(slug, slug)


def more_tickets_directory_slugs() -> frozenset[str]:
    return frozenset({DIRECTORY_VENUES, DIRECTORY_CITIES, DIRECTORY_COUNTRIES})


def more_tickets_hub_active() -> str:
    return MORE_TICKETS_HUB_ACTIVE


def more_tickets_nav_active(directory_slug: str) -> str:
    return f'more-tickets-{directory_slug}'


def company_page_nav_active(slug: str) -> str:
    if slug == 'blog':
        return 'blog-layout'
    if slug in MORE_TICKETS_COMPANY_SLUGS:
        return f'more-tickets-{slug}'
    return 'company-pages'


def more_tickets_sidebar_children(active: str) -> list[dict]:
    def route_child(route: str, title: str, icon: str = 'page') -> dict:
        return {
            'href': reverse(f'dashboard:{route}'),
            'title': title,
            'icon': icon,
            'tone': '',
            'active': active == route,
            'children': [],
            'expanded': False,
        }

    def company_child(slug: str, title: str, icon: str) -> dict:
        key = company_page_nav_active(slug)
        return {
            'href': reverse('dashboard:more-tickets-page-editor', args=[slug]),
            'title': title,
            'icon': icon,
            'tone': '',
            'active': active == key,
            'children': [],
            'expanded': False,
        }

    return [
        route_child('more-tickets-hub', 'Hub page', 'grid'),
        route_child('more-tickets-venues', 'Venues', 'pin'),
        route_child('more-tickets-cities', 'Cities', 'building'),
        route_child('more-tickets-countries', 'Countries', 'globe'),
        *[company_child(slug, title, icon) for slug, title, icon in MORE_TICKETS_COMPANY_NAV if slug != 'blog'],
    ]


def more_tickets_sidebar_expanded(active: str, children: list[dict]) -> bool:
    if active == MORE_TICKETS_HUB_ACTIVE or active.startswith('more-tickets-'):
        return True
    return any(child['active'] for child in children)
