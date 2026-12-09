"""Shared admin navigation; each destination retains its existing permissions."""
from django.urls import reverse

from dashboard.more_tickets_nav import (
    MORE_TICKETS_HUB_ACTIVE,
    more_tickets_sidebar_children,
    more_tickets_sidebar_expanded,
)


def admin_navigation(active, is_admin, is_support=False):
    def link(route, title, icon='page', tone='', children=()):
        rows = list(children)
        return {'href': reverse('dashboard:' + route), 'title': title, 'icon': icon, 'tone': tone,
                'active': active == route, 'children': rows,
                'expanded': active == route or any(row['active'] or row['expanded'] for row in rows)}

    if is_support:
        return {'groups': [], 'advanced': [],
                'dashboard': link('home', 'Dashboard', 'grid') | {'active': active == 'dashboard'},
                'orders': link('orders', 'Orders & Reservations', 'orders'),
                'customers': link('customers', 'Customers', 'users')}

    more_tickets_children = more_tickets_sidebar_children(active)
    more_tickets = {
        'href': reverse('dashboard:more-tickets-hub'),
        'title': 'More Tickets',
        'icon': 'ticket',
        'tone': '',
        'active': active == MORE_TICKETS_HUB_ACTIVE,
        'children': more_tickets_children,
        'expanded': more_tickets_sidebar_expanded(active, more_tickets_children),
    }
    all_events_page = {'href': reverse('dashboard:company-page-editor', args=['events']), 'title': 'All events',
                       'icon': 'calendar', 'tone': '', 'active': active == 'events-cms', 'children': [], 'expanded': False}
    page_sections = [
        {'title': 'Homepage', 'items': [*([link('storefront-homepage', 'Storefront editor', 'home'), link('storefront-settings', 'Brand & site settings', 'settings')] if is_admin else []), link('homepage', 'Legacy homepage templates', 'home')]},
        {'title': 'Site layout', 'items': [link('storefront-homepage', 'Header navigation', 'topbar') | {'href': reverse('dashboard:storefront-homepage') + '?section=header', 'active': False}, link('storefront-homepage', 'Footer links', 'footer') | {'href': reverse('dashboard:storefront-homepage') + '?section=footer_support', 'active': False},
                                           link('common-sections', 'Common Sections', 'layers')]},
        {'title': 'Hubs & landing pages', 'items': [more_tickets,
                                                    link('sports-category-pages', 'Sports category pages', 'globe'),
                                                    link('music-category-pages', 'Music & show category pages', 'music'),
                                                    all_events_page,
                                                    link('company-pages', 'Company & Help Pages', 'box')]},
        {'title': 'Page templates', 'items': [link('football-teams', 'Football teams page', 'users'),
                                              link('tournament-pages', 'Tournament pages', 'trophy'),
                                              *([link('league-standings', 'League standings', 'trophy')] if is_admin else []),
                                              link('team-pages', 'Team pages', 'users'),
                                              link('venue-pages', 'Venue pages', 'pin'),
                                              link('city-pages', 'City pages', 'building'),
                                              link('country-pages', 'Country pages', 'globe'),
                                              link('music-tournament-pages', 'Music tournament pages', 'music')]},
        {'title': 'Search', 'items': [link('seo-manager', 'Search & AI SEO', 'search'), *([link('seo-files', 'SEO files', 'page')] if is_admin else []), link('publishing-jobs', 'Publishing jobs', 'page'), link('trust-content', 'People & trust content', 'users'), link('translation-settings', 'Translation settings', 'globe')]},
    ]
    tournaments = [link('tournaments', 'All tournaments', 'trophy'), link('football-tickets', 'Football tickets', 'ticket'),
                   link('music-show-tickets', 'Music & show tickets', 'music'), link('sports-tickets', 'Sports tickets', 'globe'),
                   link('more-tickets', 'More tickets', 'grid'), link('football-tournaments', 'Football directory', 'trophy')]
    catalog_tools = [link('venues', 'Venues', 'pin'), link('cities', 'Cities', 'building'), link('countries', 'Countries', 'globe'),
                     link('performers', 'Teams & performers', 'users'),
                     link('artists-directory', 'Artists directory', 'music'),
                     link('venues-page', 'Venues page', 'page'), link('cities-page', 'Cities page', 'page'),
                     link('countries-page', 'Countries page', 'page'), link('entity-pages', 'Artist pages', 'page')]
    catalog_tools[-1].update(href=reverse('dashboard:entity-pages') + '?kind=artist', active=active == 'artist-pages')
    catalog_tools.append(link('entity-pages', 'Sports team pages', 'users') | {'href': reverse('dashboard:entity-pages') + '?kind=team', 'active': active == 'sports-team-pages'})
    users = [link('users', 'Storefront Users', 'user'), link('backend-users', 'Backend Users', 'users'),
             link('settings-api-key', 'API Keys', 'key')] if is_admin else []
    audits = link('audit-logs', 'Audit logs', 'page') | {'active': active in ('audit-logs', 'audit-log-detail')} if is_admin else None
    sellers = link('seller-applications', 'Seller applications', 'users') if is_admin else None
    listings = link('listings', 'Customer listings', 'ticket', '', [
        link('listings', 'All listings', 'ticket'), link('listing-options', 'Listing settings', 'settings'),
    ]) if is_admin else None
    emails = link('emails', 'Emails', 'mail', '', [
        link('emails-overview', 'Overview', 'grid'), link('emails', 'All emails', 'mail'),
        link('emails-failed', 'Failed emails', 'mail'), link('email-templates', 'Templates', 'page'),
    ]) if is_admin else None
    publishing = link('editorial-workspace', 'Drafts & publishing', 'page') | {
        'search_terms': 'approve approval review revisions scheduled translations arabic seo'}
    page_sections.pop()
    pages = [item for section in page_sections for item in section['items']]
    # Record hierarchies belong in their directories, not in global navigation.
    catalog = [link('menu-order', 'Menu order', 'layers'),
               link('events', 'Events', 'calendar'),
               link('event-default-images', 'Default event images', 'calendar'),
               link('event-pages', 'Event pages', 'page'),
               link('competition-editions', 'Seasons & editions', 'calendar'),
               link('categories', 'Categories', 'box'), *tournaments, *catalog_tools,
               link('request-ticket', 'Ticket request page', 'ticket')]
    settings = [*users, link('site-locales', 'Languages & locales', 'globe'), link('auth', 'Login & signup pages', 'key')]
    if is_admin:
        settings.extend([link('catalog-config', 'API & sync', 'settings'),
                         link('settings-currencies', 'Currencies', 'globe'),
                         link('cms-api-map', 'API reference', 'grid'), audits])
    groups = [
        {'key': 'pages', 'title': 'Website', 'icon': 'layout', 'items': pages, 'sections': page_sections},
        {'key': 'blog', 'title': 'Blog & News', 'icon': 'page', 'items': [
            link('blog-posts', 'All posts', 'page'),
            link('blog-posts', 'Drafts', 'page') | {
                'href': reverse('dashboard:blog-posts') + '?status=draft',
                'active': active == 'blog-drafts', 'expanded': active == 'blog-drafts'},
            link('blog-post-add', 'Write a post', 'page'),
            link('blog-layout', 'Blog page layout', 'layout'),
            link('blog-settings', 'Blog SEO settings', 'search'),
        ]},
        {'key': 'catalog', 'title': 'Catalogue', 'icon': 'box', 'items': catalog},
    ]
    if is_admin:
        groups.append({'key': 'sales', 'title': 'Sales', 'icon': 'orders', 'items': [
            link('orders', 'Orders', 'orders'), link('customers', 'Customers', 'users'), listings, sellers]})
    seo_sections = [
        {'title': 'Overview', 'items': [link('seo-overview', 'SEO overview', 'grid'),
            link('editorial-workspace', 'Issues', 'search') | {'href': reverse('dashboard:editorial-workspace') + '?view=issues#open-issues', 'active': active == 'editorial-issues', 'expanded': active == 'editorial-issues'},
            link('editorial-workspace', 'Pending review', 'page') | {'href': reverse('dashboard:editorial-workspace') + '?view=review#revisions', 'active': active == 'editorial-review', 'expanded': active == 'editorial-review'}]},
        {'title': 'Content', 'items': [link('seo-manager', 'Pages & search appearance', 'page'),
            link('breadcrumb-manager', 'Breadcrumbs', 'link'),
            link('cms-media', 'Image SEO & media', 'image'), link('trust-content', 'Authors & reusable blocks', 'users'),
            link('live-content', 'Dynamic content', 'layers'), link('event-lifecycle', 'Past events', 'calendar')]},
        {'title': 'Publishing', 'items': [link('editorial-workspace', 'Drafts', 'page'),
            link('meta-bulk', 'Meta bulk import', 'layers'), link('bulk-content', 'Bulk editor', 'layers'), link('publishing-jobs', 'Publishing jobs', 'page')]},
        {'title': 'Technical', 'items': [link('sitemap-workspace', 'Sitemaps', 'globe'),
            link('url-redirects', 'URL redirects', 'link'),
            *([link('seo-files', 'Robots.txt & .htaccess', 'page')] if is_admin else []),
            link('cms-bilingual', 'Translations', 'globe'), link('translation-settings', 'Glossary & translation settings', 'globe')]},
        {'title': 'Site health', 'items': [*([link('analytics-settings', 'Google Analytics', 'chart')] if is_admin else []), link('search-console', 'Search performance', 'search'),
            link('seo-reports', 'Keywords, backlinks & health', 'search'), link('indexnow', 'IndexNow', 'globe'), link('seo-integrations', 'SEO integrations', 'settings'),
            link('internal-links', 'Internal links', 'link'), link('not-found-urls', '404 monitor', 'search')]},
    ]
    groups.extend([
        {'key': 'publishing', 'title': 'Content & SEO', 'icon': 'page',
         'items': [item for section in seo_sections for item in section['items']], 'sections': seo_sections},
        *([{'key': 'emails', 'title': 'Emails', 'icon': 'mail', 'items': emails['children']}] if emails else []),
        {'key': 'settings', 'title': 'Settings', 'icon': 'settings', 'items': settings},
    ])
    for group in groups:
        group['expanded'] = any(item['active'] or item['expanded'] for item in group['items'])
    return {'groups': groups, 'advanced': [],
            'audits': audits, 'sellers': sellers, 'listings': listings, 'emails': emails, 'publishing': publishing,
            'dashboard': link('home', 'Dashboard', 'grid') | {'active': active == 'dashboard'},
            'orders': link('orders', 'Orders', 'orders'), 'customers': link('customers', 'Customers', 'users')}
