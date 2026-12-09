from __future__ import annotations

from django.urls import reverse

from cms.models import SitePage


def _trim(label: str, max_len: int = 48) -> str:
    text = (label or '').strip() or '—'
    if len(text) <= max_len:
        return text
    return f'{text[: max_len - 1]}…'


def _crumb(label: str, url_name: str | None = None, **url_kwargs) -> dict:
    url = reverse(f'dashboard:{url_name}', kwargs=url_kwargs) if url_name else None
    return {'label': _trim(label), 'url': url}


def build_breadcrumbs(request, context: dict) -> list[dict]:
    match = request.resolver_match
    if not match or match.url_name in (None, 'login', 'logout'):
        return []

    url_name = match.url_name
    crumbs: list[dict] = [_crumb('Dashboard', 'home')]

    if url_name.startswith(('blog-', 'more-tickets-blog-post')) or (
        url_name in ('more-tickets-page-editor', 'more-tickets-page-settings',
                     'company-page-editor', 'company-page-settings') and match.kwargs.get('slug') == 'blog'
    ):
        crumbs.append(_crumb('Blog & News', 'blog-posts'))
        if url_name.endswith('settings'):
            crumbs.append(_crumb('Page settings & SEO'))
        elif url_name in ('blog-layout', 'more-tickets-page-editor', 'company-page-editor'):
            crumbs.append(_crumb('Blog page layout'))
        elif url_name.endswith('-add'):
            crumbs.append(_crumb('Write a post'))
        elif url_name.endswith('-edit'):
            crumbs.append(_crumb(context.get('title') or 'Edit post'))
        elif url_name.endswith('-delete'):
            crumbs.append(_crumb('Delete post'))
        elif request.GET.get('status') == 'draft':
            crumbs.append(_crumb('Drafts'))
        return crumbs

    if url_name == 'meta-bulk':
        return [*crumbs, _crumb('Search & SEO', 'seo-manager'), _crumb('Meta bulk import')]

    if url_name == 'seo-overview':
        return [*crumbs, _crumb('Content & SEO')]

    if url_name == 'seo-files':
        return [*crumbs, _crumb('Search & SEO', 'seo-manager'), _crumb('SEO files')]

    if url_name == 'not-found-urls':
        return [*crumbs, _crumb('404 URLs')]
    if url_name == 'breadcrumb-manager':
        return [*crumbs, _crumb('Content & SEO', 'seo-overview'), _crumb('Breadcrumbs')]
    if url_name == 'breadcrumb-edit':
        return [*crumbs, _crumb('Content & SEO', 'seo-overview'), _crumb('Breadcrumbs', 'breadcrumb-manager'),
                _crumb('Edit trail')]
    if url_name == 'url-redirects':
        return [*crumbs, _crumb('Content & SEO', 'seo-overview'), _crumb('URL redirects')]
    if url_name in ('url-redirect-add', 'url-redirect-edit'):
        return [*crumbs, _crumb('Content & SEO', 'seo-overview'), _crumb('URL redirects', 'url-redirects'),
                _crumb('Add' if url_name == 'url-redirect-add' else 'Edit')]
    if url_name in ('cms-media', 'cms-media-edit'):
        return [*crumbs, _crumb('Media library', 'cms-media' if url_name == 'cms-media-edit' else None),
                *([_crumb('Image details')] if url_name == 'cms-media-edit' else [])]

    if url_name in ('music-category-pages', 'music-tournament-pages'):
        crumbs.append(_crumb('Music category pages' if url_name == 'music-category-pages' else 'Music tournament pages'))
        return crumbs

    if url_name == 'storefront-homepage':
        return [*crumbs, _crumb('Storefront editor')]
    if url_name == 'storefront-settings':
        return [*crumbs, _crumb('Storefront editor', 'storefront-homepage'), _crumb('Brand & site settings')]
    if url_name == 'catalog-config':
        return [*crumbs, _crumb('API & sync')]

    if url_name in ('audit-logs', 'audit-log-detail'):
        return [*crumbs, _crumb('Audit logs', 'audit-logs')] + ([_crumb('Record details')] if url_name == 'audit-log-detail' else [])

    if url_name == 'cms-bilingual':
        return [*crumbs, _crumb('English & Arabic')]

    if url_name in ('event-lifecycle', 'competition-editions'):
        return [*crumbs, _crumb('Events', 'events'), _crumb('Event lifecycle' if url_name == 'event-lifecycle' else 'Seasons & editions')]

    if url_name == 'league-standings':
        return [*crumbs, _crumb('League standings')]

    if url_name == 'translation-settings':
        return [*crumbs, _crumb('Translation settings')]

    if url_name == 'trust-content':
        return [*crumbs, _crumb('People & trust content')]

    if url_name == 'release-readiness':
        return [*crumbs, _crumb('Release readiness')]

    if url_name == 'publishing-jobs':
        return [*crumbs, _crumb('Drafts & publishing', 'editorial-workspace'), _crumb('Publishing jobs')]

    if url_name == 'editorial-workspace':
        return [*crumbs, _crumb('Search & SEO', 'seo-manager'), _crumb('Drafts & publishing')]

    if url_name == 'home':
        crumbs[-1] = _crumb('Dashboard')
        return crumbs

    if url_name in (
        'more-tickets-page-editor',
        'more-tickets-page-settings',
        'company-pages',
        'company-page-editor',
        'company-page-settings',
        'company-page-add',
    ):
        page = context.get('cms_page')
        if url_name in ('more-tickets-page-editor', 'more-tickets-page-settings'):
            crumbs.append(_crumb('More Tickets', 'more-tickets-hub'))
            if page:
                crumbs.append(_crumb(page.title, 'more-tickets-page-editor', slug=page.slug))
            if url_name == 'more-tickets-page-settings':
                crumbs.append(_crumb('Page settings & SEO'))
            return crumbs
        crumbs.append(_crumb('Company & Help Pages', 'company-pages'))
        if page:
            crumbs.append(_crumb(page.title, 'company-page-editor', slug=page.slug))
        if url_name == 'company-page-settings':
            crumbs.append(_crumb('Page settings & SEO'))
        return crumbs

    if url_name in ('common-sections', 'section-library-picker', 'save-common-section'):
        crumbs.append(_crumb('Common Sections', 'common-sections'))
        if url_name == 'section-library-picker':
            crumbs.append(_crumb('Add sections'))
        return crumbs

    if url_name == 'tournament-pages':
        return [*crumbs, _crumb('Entity Pages', 'entity-pages'), _crumb('Tournament pages (CMS)')]

    if url_name == 'popular-teams':
        return [*crumbs, _crumb('Homepage Manager', 'homepage'), _crumb('Popular teams')]

    if url_name in ('listings', 'listing-detail', 'listing-options', 'listing-option-add', 'listing-option-edit'):
        crumbs.append(_crumb('Customer listings', 'listings'))
        if url_name == 'listing-detail':
            crumbs.append(_crumb('Listing details'))
        elif url_name != 'listings':
            crumbs.append(_crumb('Settings & form options', 'listing-options'))
            if url_name != 'listing-options':
                crumbs.append(_crumb('Edit option' if url_name == 'listing-option-edit' else 'Add option'))
        return crumbs

    if url_name in ('emails', 'emails-failed', 'email-detail', 'emails-overview', 'email-templates', 'email-template',
                    'email-template-preview'):
        crumbs.append(_crumb('Emails', 'emails-overview'))
        if url_name in ('email-templates', 'email-template', 'email-template-preview'):
            crumbs.append(_crumb('Templates', 'email-templates'))
        extra = {'emails': 'All emails', 'emails-failed': 'Failed emails', 'email-detail': 'Email details',
                 'email-template': context.get('title', 'Template'),
                 'email-template-preview': context.get('title', 'Preview')}.get(url_name)
        return crumbs + ([_crumb(extra)] if extra else [])

    if url_name in ('seller-applications', 'seller-application-detail'):
        crumbs.append(_crumb('Seller applications', 'seller-applications'))
        if url_name == 'seller-application-detail':
            crumbs.append(_crumb('Application details'))
        return crumbs

    section_lists = {
        'orders': ('Orders', 'orders'),
        'categories': ('Categories', 'categories'),
        'tournaments': ('Tournaments', 'tournaments'),
        'events': ('Events', 'events'),
        'venues': ('Venues', 'venues'),
        'cities': ('Cities', 'cities'),
        'city-add': ('Cities', 'cities'),
        'countries': ('Countries', 'countries'),
        'country-add': ('Countries', 'countries'),
        'venues-page': ('Venues page', 'venues-page'),
        'cities-page': ('Cities page', 'cities-page'),
        'countries-page': ('Countries page', 'countries-page'),
        'performers': ('Performers', 'performers'),
        'users': ('Storefront users', 'users'),
        'backend-users': ('Backend users', 'backend-users'),
        'backend-user-add': ('Backend users', 'backend-users'),
        'topbar': ('Topbar', 'topbar'),
        'footer': ('Footer', 'footer'),
        'homepage': ('Homepage Manager', 'homepage'),
        'auth': ('Login & signup', 'auth'),
        'football-tickets': ('Football tickets', 'football-tickets'),
        'music-show-tickets': ('Music & show tickets', 'music-show-tickets'),
        'sports-tickets': ('Sports tickets', 'sports-tickets'),
        'more-tickets': ('More tickets', 'more-tickets'),
        'football-tickets-settings': ('Football tickets', 'football-tickets'),
        'music-show-tickets-settings': ('Music & show tickets', 'music-show-tickets'),
        'sports-tickets-settings': ('Sports tickets', 'sports-tickets'),
        'more-tickets-settings': ('More tickets', 'more-tickets'),
        'event-pages': ('Event pages', 'event-pages'),
        'event-add': ('Events', 'events'),
    }

    category = context.get('category')
    tournament = context.get('tournament')
    event = context.get('event')
    venue = context.get('venue')
    performer = context.get('performer')
    managed_user = context.get('managed_user')
    cms_page = context.get('cms_page')
    nav_menu = context.get('nav_menu')
    nav_item = context.get('nav_item')
    page_section = context.get('page_section')
    section_item = context.get('section_item')

    if url_name in section_lists:
        label, dest = section_lists[url_name]
        if url_name.endswith('-settings'):
            crumbs.append(_crumb(label, dest))
            crumbs.append(_crumb('Page & SEO'))
        elif url_name == 'event-add':
            crumbs.append(_crumb(label, dest))
            crumbs.append(_crumb('Add event'))
        else:
            crumbs.append(_crumb(label))
        return crumbs

    if url_name == 'category-detail' and category:
        crumbs.append(_crumb('Categories', 'categories'))
        if category.parent_id:
            crumbs.append(
                _crumb(category.parent.name, 'category-detail', pk=category.parent_id)
            )
        crumbs.append(_crumb(category.name))
        return crumbs

    if url_name == 'category-edit' and category:
        crumbs.append(_crumb('Categories', 'categories'))
        if category.parent_id:
            crumbs.append(
                _crumb(category.parent.name, 'category-detail', pk=category.parent_id)
            )
        crumbs.append(_crumb(category.name, 'category-detail', pk=category.pk))
        crumbs.append(_crumb('Edit'))
        return crumbs

    if url_name == 'tournament-detail' and tournament:
        crumbs.append(_crumb('Tournaments', 'tournaments'))
        crumbs.append(_crumb(tournament.tournament_name or tournament.pk))
        return crumbs

    if url_name == 'tournament-edit' and tournament:
        crumbs.append(_crumb('Tournaments', 'tournaments'))
        crumbs.append(_crumb(tournament.tournament_name or tournament.pk, 'tournament-detail', pk=tournament.pk))
        crumbs.append(_crumb('Edit'))
        return crumbs

    if url_name == 'event-cms-page' and event:
        crumbs.append(_crumb('Events', 'events'))
        crumbs.append(_crumb(event.match_name or event.event_id, 'event-detail', pk=event.pk))
        crumbs.append(_crumb('CMS page'))
        return crumbs

    if url_name == 'entity-page-editor' and cms_page:
        extra = cms_page.extra or {}
        if extra.get('entity_kind') == 'music_show_category':
            crumbs.append(_crumb('Music category pages', 'music-category-pages'))
            crumbs.append(_crumb(cms_page.title or cms_page.slug))
            return crumbs
        if extra.get('entity_kind') == 'event':
            crumbs.append(_crumb('Event pages', 'event-pages'))
            crumbs.append(_crumb(cms_page.title or cms_page.slug))
            return crumbs
        if extra.get('entity_kind') == 'tournament':
            crumbs.append(_crumb('Tournament pages', 'tournament-pages'))
            crumbs.append(_crumb(cms_page.title or cms_page.slug))
            return crumbs
        if extra.get('entity_kind') == 'team':
            crumbs.append(_crumb('Team pages', 'team-pages'))
            crumbs.append(_crumb(cms_page.title or cms_page.slug))
            return crumbs
        if extra.get('entity_kind') in ('city', 'country'):
            crumbs.append(_crumb('City pages' if extra['entity_kind'] == 'city' else 'Country pages', f'{extra["entity_kind"]}-pages'))
            crumbs.append(_crumb(cms_page.title or cms_page.slug))
            return crumbs

    if url_name == 'popular-tournaments':
        crumbs.append(_crumb('Homepage Manager', 'homepage'))
        crumbs.append(_crumb('Popular tournaments'))
        return crumbs

    if url_name == 'popular-teams':
        crumbs.append(_crumb('Homepage Manager', 'homepage'))
        crumbs.append(_crumb('Popular teams'))
        return crumbs

    if url_name == 'entity-detail-page-settings' and cms_page:
        extra = cms_page.extra or {}
        hub = {
            'tournament': 'tournament-pages',
            'team': 'team-pages',
            'event': 'event-pages',
            'city': 'city-pages',
            'country': 'country-pages',
        }.get(extra.get('entity_kind'))
        if hub:
            crumbs.append(_crumb({
                'tournament-pages': 'Tournament pages', 'team-pages': 'Team pages', 'event-pages': 'Event pages',
                'city-pages': 'City pages', 'country-pages': 'Country pages',
            }[hub], hub))
        crumbs.append(
            _crumb(cms_page.title or cms_page.slug, 'entity-page-editor', slug=cms_page.slug)
        )
        crumbs.append(_crumb('Page & SEO'))
        return crumbs

    if url_name == 'event-detail' and event:
        crumbs.append(_crumb('Events', 'events'))
        if event.tournament_id:
            crumbs.append(
                _crumb(
                    event.tournament_name or event.tournament_id,
                    'tournament-detail',
                    pk=event.tournament_id,
                )
            )
        crumbs.append(_crumb(event.match_name or event.event_id))
        return crumbs

    if url_name == 'venue-edit' and venue:
        crumbs.append(_crumb('Venues', 'venues'))
        crumbs.append(_crumb(venue.name or venue.pk))
        crumbs.append(_crumb('Edit'))
        return crumbs

    if url_name == 'performer-edit' and performer:
        crumbs.append(_crumb('Performers', 'performers'))
        crumbs.append(_crumb(performer.name or performer.pk))
        crumbs.append(_crumb('Edit'))
        return crumbs

    if url_name == 'user-edit' and managed_user:
        crumbs.append(_crumb('Storefront users', 'users'))
        crumbs.append(_crumb(managed_user.email))
        crumbs.append(_crumb('Edit'))
        return crumbs

    if url_name == 'user-delete' and managed_user:
        crumbs.append(_crumb('Storefront users', 'users'))
        crumbs.append(_crumb(managed_user.email))
        crumbs.append(_crumb('Delete'))
        return crumbs

    if url_name == 'backend-user-add':
        crumbs.append(_crumb('Backend users', 'backend-users'))
        crumbs.append(_crumb('Add'))
        return crumbs

    if url_name == 'backend-user-edit' and managed_user:
        crumbs.append(_crumb('Backend users', 'backend-users'))
        crumbs.append(_crumb(managed_user.email))
        crumbs.append(_crumb('Edit'))
        return crumbs

    if url_name == 'backend-user-delete' and managed_user:
        crumbs.append(_crumb('Backend users', 'backend-users'))
        crumbs.append(_crumb(managed_user.email))
        crumbs.append(_crumb('Delete'))
        return crumbs

    if url_name == 'cms-page-settings' and cms_page:
        hub_labels = {
            'topbar': ('Topbar', 'topbar'),
            'footer': ('Footer', 'footer'),
            'homepage': ('Homepage Manager', 'homepage'),
            'auth': ('Login & signup', 'auth'),
        }
        category_hub_labels = {
            'football-tickets': ('Football tickets', 'football-tickets'),
            'music-show-tickets': ('Music & show tickets', 'music-show-tickets'),
            'sports-tickets': ('Sports tickets', 'sports-tickets'),
            'more-tickets': ('More tickets', 'more-tickets'),
        }
        if cms_page.page_type == SitePage.TYPE_CATEGORY_HUB and cms_page.slug in category_hub_labels:
            label, dest = category_hub_labels[cms_page.slug]
            crumbs.append(_crumb(label, dest))
            crumbs.append(_crumb('Settings'))
            return crumbs
        label, dest = hub_labels.get(cms_page.page_type, ('Homepage', 'homepage'))
        crumbs.append(_crumb(label, dest))
        crumbs.append(_crumb('Settings'))
        return crumbs

    footer_nav_urls = {
        'cms-footer-menu-add',
        'cms-footer-menu-edit',
        'cms-footer-menu-delete',
        'cms-footer-nav-item-add',
        'cms-footer-nav-item-edit',
        'cms-footer-nav-item-delete',
    }
    if url_name in {'cms-menu-add', 'cms-menu-edit', 'cms-menu-delete'} and cms_page:
        crumbs.append(_crumb('Topbar', 'topbar'))
        crumbs.append(_crumb(nav_menu.label if nav_menu else 'Menu'))
        return crumbs

    if url_name in footer_nav_urls:
        crumbs.append(_crumb('Footer', 'footer'))
        if nav_menu:
            crumbs.append(_crumb(nav_menu.label, 'footer'))
        crumbs.append(_crumb(nav_item.label if nav_item else ('Menu' if 'menu' in url_name else 'Nav item')))
        return crumbs

    if url_name in {'cms-nav-item-add', 'cms-nav-item-edit', 'cms-nav-item-delete'}:
        crumbs.append(_crumb('Topbar', 'topbar'))
        if nav_menu:
            crumbs.append(_crumb(nav_menu.label, 'topbar'))
        crumbs.append(_crumb(nav_item.label if nav_item else 'Nav item'))
        return crumbs

    if url_name in {
        'cms-footer-section-edit',
        'cms-footer-section-item-add',
        'cms-footer-section-item-edit',
        'cms-footer-section-item-delete',
    }:
        crumbs.append(_crumb('Footer', 'footer'))
        if page_section:
            crumbs.append(_crumb(page_section.heading or page_section.key, 'footer'))
        crumbs.append(_crumb(section_item.title if section_item else 'Item'))
        return crumbs

    if url_name == 'cms-auth-section-edit' and page_section:
        crumbs.append(_crumb('Login & signup', 'auth'))
        crumbs.append(_crumb(page_section.heading or page_section.key))
        return crumbs

    if url_name in {'cms-section-add', 'cms-section-edit', 'cms-section-delete'}:
        parent_page = (page_section.page if page_section else None) or cms_page
        if parent_page and parent_page.page_type == SitePage.TYPE_ENTITY_DETAIL:
            extra = parent_page.extra or {}
            hub = {
                'music_show_category': ('Music category pages', 'music-category-pages'),
                'team': ('Team pages', 'team-pages'),
                'tournament': ('Tournament pages', 'tournament-pages'),
            }.get(extra.get('entity_kind'))
            if hub:
                crumbs.append(_crumb(hub[0], hub[1]))
            crumbs.append(
                _crumb(parent_page.title or parent_page.slug, 'entity-page-editor', slug=parent_page.slug)
            )
        elif parent_page and parent_page.page_type == SitePage.TYPE_CATEGORY_HUB:
            hub = {
                'football-tickets': 'football-tickets',
                'music-show-tickets': 'music-show-tickets',
                'sports-tickets': 'sports-tickets',
                'more-tickets': 'more-tickets',
            }.get(parent_page.slug, 'homepage')
            crumbs.append(_crumb(parent_page.title or parent_page.slug, hub))
        elif parent_page and parent_page.page_type == SitePage.TYPE_DIRECTORY:
            directory = {
                'football-teams': 'football-teams',
                'football-tournaments': 'football-tournaments',
                'artists': 'artists-directory',
                'venues': 'venues-page',
                'cities': 'cities-page',
                'countries': 'countries-page',
            }.get(parent_page.slug, 'homepage')
            crumbs.append(_crumb(parent_page.title or parent_page.slug, directory))
        else:
            crumbs.append(_crumb('Homepage Manager', 'homepage'))
        crumbs.append(_crumb((page_section.heading or page_section.key) if page_section else 'Section'))
        return crumbs

    if url_name in {'cms-section-item-add', 'cms-section-item-edit', 'cms-section-item-delete'}:
        parent_page = (page_section.page if page_section else None) or cms_page
        if parent_page and parent_page.page_type == SitePage.TYPE_ENTITY_DETAIL:
            crumbs.append(
                _crumb(
                    parent_page.title or parent_page.slug,
                    'entity-page-editor',
                    slug=parent_page.slug,
                )
            )
        elif parent_page and parent_page.page_type == SitePage.TYPE_CATEGORY_HUB:
            hub = {
                'football-tickets': 'football-tickets',
                'music-show-tickets': 'music-show-tickets',
                'sports-tickets': 'sports-tickets',
                'more-tickets': 'more-tickets',
            }.get(parent_page.slug, 'homepage')
            crumbs.append(_crumb(parent_page.title or parent_page.slug, hub))
        else:
            crumbs.append(_crumb('Homepage Manager', 'homepage'))
        if page_section:
            crumbs.append(
                _crumb(
                    page_section.heading or page_section.key,
                    'cms-section-edit',
                    pk=page_section.pk,
                )
            )
        crumbs.append(_crumb(section_item.title if section_item else 'Item'))
        return crumbs

    crumbs.append(_crumb(url_name.replace('-', ' ').title()))
    return crumbs
