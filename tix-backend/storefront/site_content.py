"""Public storefront settings, stored on the existing homepage CMS record."""
from cms.models import SitePage
from .homepage import PAGE_SLUG

DEFAULTS = {
    'brand_name': 'TixTransfer', 'logo': '/tixtransfer.png',
    'tagline': 'Football, concerts and live events.',
    'seo_title': 'TixTransfer | Football, concerts and live events',
    'seo_description': 'Explore football fixtures, concert tours, competitions, cities and venues with TixTransfer.',
    'help_label': 'Help', 'help_url': 'https://www.tixtransfer.com/en/faq',
    'cta_label': 'Find tickets', 'cta_url': '/en/events',
    'hero_kicker': 'Football · Concerts · Live events',
    'hero_intro': 'Search by team, artist or city to find a date that fits your plans.',
    'search_placeholder': 'Search events, teams or artists',
    'catalog_note': 'Explore upcoming events on TixTransfer.',
    'football_image': '/images/optimized-stadium-3-640.webp',
    'music_image': '/images/artists-oasis.webp',
    'sport_image': '/images/optimized-stadium-3-640.webp',
}
LINK_DEFAULTS = {
 'header': [('Competitions','/en/competitions'),('Football clubs','/en/clubs'),('Artists','/en/artists'),('Sports','/en/sports'),('Cities','/en/cities'),('Venues','/en/venues')],
 'footer_explore': [('Competitions','/en/competitions'),('Football clubs','/en/clubs'),('Artists','/en/artists'),('Sports','/en/sports'),('Cities','/en/cities'),('Venues','/en/venues')],
 'footer_support': [('Help centre','https://www.tixtransfer.com/en/faq'),('Contact us','https://www.tixtransfer.com/en/contact-us'),('About TixTransfer','https://www.tixtransfer.com/en/about-us')],
 'footer_legal': [('Terms and conditions','https://www.tixtransfer.com/en/terms-and-conditions'),('Privacy policy','https://www.tixtransfer.com/en/legal-privacy-policy')],
}

def site_content():
    page = SitePage.objects.filter(slug=PAGE_SLUG).first()
    saved = page.extra.get('storefront', {}) if page else {}
    result = {**DEFAULTS, **{key:value for key,value in saved.items() if key in DEFAULTS}}
    saved_sections = {section.key:section for section in page.sections.prefetch_related('items')} if page else {}
    menus = {}
    for key, defaults in LINK_DEFAULTS.items():
        section = saved_sections.get('tt-'+key)
        rows = [{'title':title,'href':href} for title,href in defaults]
        if section and section.extra.get('mode') == 'manual':
            rows = [{'title':item.title,'href':item.href} for item in section.items.all() if item.is_visible]
        menus[key] = {'heading':section.heading if section else {'header':'Navigation','footer_explore':'Explore','footer_support':'Support','footer_legal':'Legal'}[key],
            'visible':section.is_visible if section else True, 'items':rows}
    return {**result, 'menus':menus}
