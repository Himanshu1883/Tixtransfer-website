from __future__ import annotations

import json

from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from cms.models import NavItem, NavMenu, PageSection, SectionItem, SiteLocale, SitePage
from cms.pages.catalogs.homepage import section_uses_catalog
from cms.pages.catalogs.category_hub import section_uses_music_categories_accordion, section_uses_tournaments_accordion
from cms.pages.catalogs.entity import section_uses_directory_catalog, section_uses_entity_detail_catalog
from cms.pages.catalogs.football import section_uses_football_catalog
from cms.pages.catalogs.more_tickets import section_uses_more_tickets_catalog
from cms.pages.catalogs.music import section_uses_music_catalog
from cms.pages.catalogs.sports import section_uses_sports_catalog
from cms.pages.kinds import (
    DIRECTORY_ARTISTS,
    DIRECTORY_CITIES,
    DIRECTORY_COUNTRIES,
    DIRECTORY_FOOTBALL_TEAMS,
    DIRECTORY_FOOTBALL_TOURNAMENTS,
    DIRECTORY_VENUES,
)
from cms.ordering import apply_sort_order, move_ordered, next_sort_order
from cms.catalog.tournament_order import (
    SORT_CHOICES,
    apply_sort_mode,
    catalog_order_panel,
    category_filter_from_extra,
    discover_tournaments,
    ensure_tournament_visible,
    invalidate_catalog_order_panel_cache,
    move_tournament,
    reorder_tournaments,
    reset_tournament_order,
    toggle_tournament_hidden,
)
from cms.catalog.navigation import (
    _category_filter_from_extra,
    _music_category_event_filter,
    catalog_performers_for_music_category,
    discover_music_category_labels,
    effective_nav_extra,
    football_catalog_stats,
)
from cms.slugs import unique_slug
from cms.catalog.admin import (
    catalog_item_from_entity,
    catalog_section_admin_panel,
    section_item_is_catalog_override,
    upsert_catalog_override_section_item,
)
from cms.catalog.picker import (
    catalog_picker_kinds,
    catalog_row_for_entity,
    attach_picker_bg,
    nav_catalog_picker_kinds,
    search_catalog_picker,
    search_nav_catalog,
)
from cms.catalog.curation import (
    catalog_entity_key,
    catalog_slot_key,
    catalog_hidden_slot_keys,
    toggle_catalog_hidden,
    toggle_catalog_hidden_slot,
)
from cms.services import primary_navigation_items, serialize_page
from dashboard.auth import admin_only_required, admin_required
from dashboard.cms.forms import (
    section_is_hero_role,
    FooterSitePageForm,
    CategoryHubSitePageForm,
    EntityDetailSitePageForm,
    NavItemForm,
    TopbarUtilityForm,
    UtilityNavItemForm,
    NavMenuForm,
    PageSectionForm,
    RequestTicketSitePageForm,
    SectionItemForm,
    SiteLocaleForm,
    SitePageForm,
    SIDE_PHOTO_FIELD_NAMES,
    sidecard_form_field_names,
)
from dashboard.cms.form_binding import bind_cms_form
from dashboard.cms.manager import (
    attach_homepage_section_rows,
    grouped_homepage_sections,
    section_display_title,
)
from dashboard.query import paginate, querystring
from dashboard.views import _base_context


def _music_performer_column_panel(category: NavItem, nav_root: NavItem) -> dict:
    root_extra = effective_nav_extra(nav_root)
    base_filter = _category_filter_from_extra(root_extra)
    cat_extra = dict(category.extra or {})
    scoped = _music_category_event_filter(base_filter, category.label, cat_extra)
    catalog_rows = catalog_performers_for_music_category(scoped)
    assigned = {
        ((child.extra or {}).get('catalog_performer_id') or '').strip()
        for child in category.children.all()
    }
    missing = [name for performer_id, name, _slug in catalog_rows if performer_id not in assigned]
    rows = []
    for child in category.children.order_by('sort_order', 'id'):
        role = (child.extra or {}).get('nav_role', 'music_performer')
        rows.append(
            {
                'id': child.pk,
                'label': child.label,
                'href': child.href,
                'role': role,
                'sort_order': child.sort_order,
                'is_visible': child.is_visible,
                'catalog_performer_id': (child.extra or {}).get('catalog_performer_id', ''),
                'event_rows': [
                    {
                        'id': event.pk,
                        'label': event.label,
                        'href': event.href,
                        'sort_order': event.sort_order,
                    }
                    for event in child.children.order_by('sort_order', 'id')
                ],
            }
        )
    prefix = (root_extra.get('href_prefix') or nav_root.href or '/music-tickets').rstrip('/')
    cat_slug = category.slug or 'category'
    return {
        'category_id': category.pk,
        'menu_id': category.menu_id,
        'rows': rows,
        'missing_performers': missing,
        'add_performer_url': (
            f'/admin/cms/nav-items/add/?menu={category.menu_id}&parent={category.pk}'
        ),
    }


def _music_category_admin_panel(nav_root: NavItem) -> dict:
    extra = effective_nav_extra(nav_root)
    base_filter = _category_filter_from_extra(extra)
    discovered = [label for _, label in discover_music_category_labels(base_filter)]
    assigned = {
        ((child.extra or {}).get('catalog_category') or child.label).strip().lower()
        for child in nav_root.children.all()
    }
    missing = [label for label in discovered if label.lower() not in assigned]
    rows = [
        {
            'id': child.pk,
            'label': child.label,
            'slug': child.slug,
            'href': child.href,
            'catalog_category': (child.extra or {}).get('catalog_category') or child.label,
            'is_visible': child.is_visible,
            'sort_order': child.sort_order,
        }
        for child in nav_root.children.order_by('sort_order', 'id')
    ]
    return {
        'nav_item_id': nav_root.pk,
        'menu_id': nav_root.menu_id,
        'rows': rows,
        'discovered_labels': missing,
        'picker_kinds': [],
    }


FOOTBALL_HUB_SLUG = 'football-tickets'
MUSIC_HUB_SLUG = 'music-show-tickets'
SPORTS_HUB_SLUG = 'sports-tickets'
MORE_HUB_SLUG = 'more-tickets'

SECTION_MANAGED_PAGE_TYPES = frozenset(
    {
        SitePage.TYPE_SECTION_LIBRARY,
        SitePage.TYPE_CONTENT,
        SitePage.TYPE_HOMEPAGE,
        SitePage.TYPE_CATEGORY_HUB,
        SitePage.TYPE_DIRECTORY,
        SitePage.TYPE_ENTITY_DETAIL,
        SitePage.TYPE_REQUEST_TICKET,
    }
)

CATEGORY_HUB_ROUTES: dict[str, dict[str, str]] = {
    FOOTBALL_HUB_SLUG: {
        'active': 'football-tickets',
        'editor': 'dashboard:football-tickets',
        'settings': 'dashboard:football-tickets-settings',
        'admin_path': '/admin/football-tickets/',
        'api_path': '/api/cms/football-tickets/',
        'nav_slug': FOOTBALL_HUB_SLUG,
    },
    MUSIC_HUB_SLUG: {
        'active': 'music-show-tickets',
        'editor': 'dashboard:music-show-tickets',
        'settings': 'dashboard:music-show-tickets-settings',
        'admin_path': '/admin/music-show-tickets/',
        'api_path': '/api/cms/music-show-tickets/',
        'nav_slug': MUSIC_HUB_SLUG,
    },
    SPORTS_HUB_SLUG: {
        'active': 'sports-tickets',
        'editor': 'dashboard:sports-tickets',
        'settings': 'dashboard:sports-tickets-settings',
        'admin_path': '/admin/sports-tickets/',
        'api_path': '/api/cms/sports-tickets/',
        'nav_slug': SPORTS_HUB_SLUG,
    },
    MORE_HUB_SLUG: {
        'active': 'more-tickets',
        'editor': 'dashboard:more-tickets',
        'settings': 'dashboard:more-tickets-settings',
        'admin_path': '/admin/more-tickets/',
        'api_path': '/api/cms/more-tickets/',
        'nav_slug': MORE_HUB_SLUG,
    },
}

DIRECTORY_HUB_ROUTES: dict[str, dict[str, str]] = {
    DIRECTORY_FOOTBALL_TEAMS: {
        'active': 'football-teams',
        'editor': 'dashboard:football-teams',
        'settings': 'dashboard:football-teams-settings',
        'admin_path': '/admin/football-teams/',
        'api_path': '/api/cms/teams/',
    },
    DIRECTORY_FOOTBALL_TOURNAMENTS: {
        'active': 'football-tournaments',
        'editor': 'dashboard:football-tournaments',
        'settings': 'dashboard:football-tournaments-settings',
        'admin_path': '/admin/football-tournaments/',
        'api_path': '/api/cms/tournaments/',
    },
    DIRECTORY_ARTISTS: {
        'active': 'artists-directory',
        'editor': 'dashboard:artists-directory',
        'settings': 'dashboard:artists-directory-settings',
        'admin_path': '/admin/artists-directory/',
        'api_path': '/api/cms/artists/',
    },
    DIRECTORY_VENUES: {
        'active': 'venues-page',
        'editor': 'dashboard:venues-page',
        'settings': 'dashboard:venues-page-settings',
        'admin_path': '/admin/venues-page/',
        'api_path': '/api/cms/venues/',
    },
    DIRECTORY_CITIES: {
        'active': 'cities-page',
        'editor': 'dashboard:cities-page',
        'settings': 'dashboard:cities-page-settings',
        'admin_path': '/admin/cities-page/',
        'api_path': '/api/cms/cities/',
    },
    DIRECTORY_COUNTRIES: {
        'active': 'countries-page',
        'editor': 'dashboard:countries-page',
        'settings': 'dashboard:countries-page-settings',
        'admin_path': '/admin/countries-page/',
        'api_path': '/api/cms/countries/',
    },
}

EDITOR_HUB_ROUTES: dict[str, dict[str, str]] = {**CATEGORY_HUB_ROUTES, **DIRECTORY_HUB_ROUTES}

_CORE_PAGES_ENSURED_CACHE_KEY = 'cms:core_pages_ensured:v1'


def _ensure_pages() -> None:
    if cache.get(_CORE_PAGES_ENSURED_CACHE_KEY):
        return
    from cms.core_pages import ensure_singleton_pages

    ensure_singleton_pages()
    cache.set(_CORE_PAGES_ENSURED_CACHE_KEY, True, 3600)
    # Additional content is managed through the CMS.


def _cms_hub(page_type: str) -> dict[str, str]:
    if page_type == SitePage.TYPE_FOOTER:
        return {
            'redirect': 'dashboard:footer',
            'url': '/admin/footer/',
            'active': 'footer',
            'scope': 'footer',
        }
    if page_type == SitePage.TYPE_HOMEPAGE:
        return {
            'redirect': 'dashboard:homepage',
            'url': '/admin/1boxoffice/',
            'active': 'homepage',
            'scope': 'homepage',
        }
    if page_type == SitePage.TYPE_AUTH:
        return {
            'redirect': 'dashboard:auth',
            'url': '/admin/auth/',
            'active': 'auth',
            'scope': 'auth',
        }
    if page_type == SitePage.TYPE_REQUEST_TICKET:
        return {
            'redirect': 'dashboard:request-ticket',
            'url': '/admin/request-ticket/',
            'active': 'request-ticket',
            'scope': 'request-ticket',
        }
    return {
        'redirect': 'dashboard:topbar',
        'url': '/admin/topbar/',
        'active': 'topbar',
        'scope': 'topbar',
    }


def _menu_tree(page: SitePage) -> list[dict]:
    menus = page.menus.prefetch_related('items').order_by('sort_order', 'id')
    tree = []
    for menu in menus:
        roots = [item for item in menu.items.all() if item.parent_id is None]
        roots.sort(key=lambda item: (item.sort_order, item.pk))
        children: dict[int, list[NavItem]] = {}
        for item in menu.items.all():
            if item.parent_id:
                children.setdefault(item.parent_id, []).append(item)
        for group in children.values():
            group.sort(key=lambda item: (item.sort_order, item.pk))
        tree.append(
            {
                'menu': menu,
                'rows': [
                    {'item': root, 'children': children.get(root.pk, [])}
                    for root in roots
                ],
            }
        )
    return tree


def _page(page_type: str) -> SitePage:
    _ensure_pages()
    from cms.core_pages import SINGLETON_PAGE_TYPES, canonical_singleton_page

    if page_type in SINGLETON_PAGE_TYPES:
        page = canonical_singleton_page(page_type)
    else:
        page = SitePage.objects.filter(page_type=page_type).order_by('pk').first()
    if page is None:
        raise Http404('Site page not found.')
    qs = SitePage.objects.filter(pk=page.pk)
    if page_type in SECTION_MANAGED_PAGE_TYPES:
        qs = qs.prefetch_related('sections__items')
    else:
        qs = qs.prefetch_related('menus__items__children', 'sections__items')
    return qs.get()


def _ordered_page_sections(page: SitePage) -> list[PageSection]:
    """Use prefetched sections; ordering in Python avoids an extra ORDER BY query."""
    sections = list(page.sections.all())
    sections.sort(key=lambda row: (row.sort_order, row.pk))
    return sections


def _category_hub_page(slug: str = FOOTBALL_HUB_SLUG) -> SitePage:
    _ensure_pages()
    return get_object_or_404(
        SitePage.objects.prefetch_related('sections__items'),
        slug=slug,
        page_type=SitePage.TYPE_CATEGORY_HUB,
    )


def _category_hub_route(page: SitePage) -> dict[str, str] | None:
    return _editor_hub_route(page)


def _editor_hub_route(page: SitePage) -> dict[str, str] | None:
    if page.page_type == SitePage.TYPE_CATEGORY_HUB:
        return CATEGORY_HUB_ROUTES.get(page.slug)
    if page.page_type == SitePage.TYPE_DIRECTORY:
        return DIRECTORY_HUB_ROUTES.get(page.slug)
    return None


def _directory_hub_page(slug: str) -> SitePage:
    _ensure_pages()
    return get_object_or_404(
        SitePage.objects.prefetch_related('sections__items'),
        slug=slug,
        page_type=SitePage.TYPE_DIRECTORY,
    )


def _entity_detail_page(slug: str) -> SitePage:
    _ensure_pages()
    return get_object_or_404(
        SitePage.objects.prefetch_related('sections__items'),
        slug=slug,
        page_type=SitePage.TYPE_ENTITY_DETAIL,
    )


def _section_manager_admin_path(page: SitePage, request=None) -> str:
    if request is not None:
        from dashboard.cms.more_tickets_workspace import workspace_editor_url

        workspace_url = workspace_editor_url(request, page)
        if workspace_url:
            return workspace_url
    if page.page_type == SitePage.TYPE_CONTENT:
        return reverse('dashboard:company-page-editor', args=[page.slug])
    if page.page_type == SitePage.TYPE_SECTION_LIBRARY:
        return reverse('dashboard:common-sections')
    route = _editor_hub_route(page)
    if route:
        return route['admin_path']
    if page.page_type == SitePage.TYPE_ENTITY_DETAIL:
        return reverse('dashboard:entity-page-editor', kwargs={'slug': page.slug})
    if page.page_type == SitePage.TYPE_REQUEST_TICKET:
        return reverse('dashboard:request-ticket')
    return '/admin/1boxoffice/'


def _section_admin_url(page: SitePage, section: PageSection | None = None, request=None) -> str:
    if page.page_type in SECTION_MANAGED_PAGE_TYPES:
        return _section_manager_admin_path(page, request)
    route = _editor_hub_route(page)
    if route:
        return route['admin_path']
    return '/admin/1boxoffice/'


_SECTION_EDIT_TABS = frozenset({'content', 'display', 'data', 'seo'})


def _normalize_section_edit_tab(tab: str | None, *, default: str = 'content') -> str:
    needle = (tab or '').strip().lower()
    return needle if needle in _SECTION_EDIT_TABS else default


def _redirect_section_edit(section: PageSection, edit_tab: str = 'content'):
    tab = _normalize_section_edit_tab(edit_tab, default='content')
    url = reverse('dashboard:cms-section-edit', kwargs={'pk': section.pk})
    return redirect(f'{url}?edit_tab={tab}')


def _section_admin_redirect(
    page: SitePage,
    section: PageSection | None = None,
    *,
    edit_tab: str = 'data',
    request=None,
):
    if page.page_type == SitePage.TYPE_CONTENT:
        if request is not None:
            from dashboard.cms.more_tickets_workspace import workspace_editor_url

            workspace_url = workspace_editor_url(request, page)
            if workspace_url:
                return redirect(workspace_url + (f'?section={section.pk}' if section else ''))
        url = reverse('dashboard:company-page-editor', args=[page.slug])
        return redirect(url + ('?section=' + str(section.pk) if section else ''))
    if page.page_type == SitePage.TYPE_SECTION_LIBRARY:
        return redirect('dashboard:common-sections')
    if page.page_type in SECTION_MANAGED_PAGE_TYPES and section:
        return _redirect_section_edit(section, edit_tab)
    if request is not None:
        from dashboard.cms.more_tickets_workspace import workspace_editor_url

        workspace_url = workspace_editor_url(request, page)
        if workspace_url:
            return redirect(workspace_url)
    route = _editor_hub_route(page)
    if route:
        return redirect(route['editor'])
    if page.page_type == SitePage.TYPE_ENTITY_DETAIL:
        return redirect('dashboard:entity-page-editor', slug=page.slug)
    return redirect('dashboard:homepage')


def _page_settings_href(page: SitePage, request=None) -> str | None:
    if request is not None:
        from dashboard.cms.more_tickets_workspace import workspace_settings_url

        workspace_url = workspace_settings_url(request, page)
        if workspace_url:
            return workspace_url
    if page.page_type == SitePage.TYPE_CONTENT:
        return reverse('dashboard:company-page-settings', args=[page.slug])
    route = _editor_hub_route(page)
    if route:
        return reverse(route['settings'])
    if page.page_type == SitePage.TYPE_HOMEPAGE:
        return reverse('dashboard:cms-page-settings', kwargs={'page_type': 'homepage'})
    if page.page_type == SitePage.TYPE_REQUEST_TICKET:
        return reverse('dashboard:request-ticket-settings')
    if page.page_type == SitePage.TYPE_ENTITY_DETAIL:
        extra = page.extra or {}
        if extra.get('entity_kind') in ('team', 'tournament', 'artist', 'event'):
            return reverse('dashboard:entity-detail-page-settings', kwargs={'slug': page.slug})
        return reverse('dashboard:page-seo-settings', args=[page.pk])
    from dashboard.cms.seo_manager import PUBLIC_TYPES
    if page.page_type in PUBLIC_TYPES:
        return reverse('dashboard:page-seo-settings', args=[page.pk])
    return None


def _catalog_section_ids_for_page(page: SitePage, sections) -> set[int]:
    return {section.pk for section in sections if _section_items_from_catalog(section, page)}


def _section_manager_last_saved(page: SitePage, sections):
    last_saved = page.updated_at
    for section in sections:
        if section.updated_at and section.updated_at > last_saved:
            last_saved = section.updated_at
    return last_saved


def _build_section_page_manager_context(
    page: SitePage,
    sections: list[PageSection],
    request=None,
    **extra,
) -> dict:
    if page.page_type == SitePage.TYPE_HOMEPAGE:
        from cms.homepage_layout import ordered_sections
        sections = ordered_sections(page, sections)
    catalog_section_ids = _catalog_section_ids_for_page(page, sections)
    section_rows = attach_homepage_section_rows(sections, catalog_section_ids)
    if page.page_type == SitePage.TYPE_HOMEPAGE:
        for row in section_rows:
            if row.section.key == 'trending-teams':
                row.description = 'League cards inside Browse by Football Team. Edit the tournaments, teams and card images here.'
            elif row.section.key == 'marketplace':
                row.description = 'Side panel beside the SEO content section. Edit its text, benefits and button here.'
    preview_bundle = _homepage_preview_bundle(page)
    return {
        'cms_page': page,
        'sections': sections,
        'section_rows': section_rows,
        'manager_stats': {
            'total': len(sections),
            'published': sum(section.is_visible for section in sections),
            'hidden': sum(not section.is_visible for section in sections),
            'items': sum(row.item_count for row in section_rows),
        },
        'section_groups': grouped_homepage_sections(section_rows),
        'catalog_section_ids': catalog_section_ids,
        'payload': preview_bundle['preview'],
        'preview': preview_bundle['preview'],
        'homepage_logo_url': preview_bundle['homepage_logo_url'],
        'manager_last_saved': _section_manager_last_saved(page, sections),
        'sections_reorder_url': reverse(
            'dashboard:cms-page-sections-reorder',
            kwargs={'page_pk': page.pk},
        ),
        'page_settings_href': _page_settings_href(page, request),
        'section_manager_url': _section_manager_admin_path(page, request),
        'frontend_url': getattr(settings, 'FRONTEND_URL', ''),
        **extra,
    }


def _render_section_page_manager(
    request,
    page: SitePage,
    *,
    manager_title: str,
    manager_subtitle: str,
    active: str,
    manager_api_note: str = '',
    section_add_hub: str | None = None,
    **extra,
):
    from django.db.models import prefetch_related_objects

    prefetch_related_objects([page], 'sections__items')
    sections = _ordered_page_sections(page)
    if section_add_hub is None:
        section_add_hub = page.slug if page.page_type != SitePage.TYPE_HOMEPAGE else ''
    ctx = _build_section_page_manager_context(
        page,
        sections,
        request=request,
        manager_title=manager_title,
        manager_subtitle=manager_subtitle,
        manager_api_note=manager_api_note,
        section_add_hub=section_add_hub,
        **extra,
    )
    return render(
        request,
        'dashboard/cms/entity_page_manager.html' if ctx.get('entity_visual_manager') else 'dashboard/cms/request_ticket_manager.html' if ctx.get('request_ticket_manager') else 'dashboard/cms/homepage_manager.html',
        _base_context(request, active=active, **ctx),
    )


def _homepage_style_section_edit_context(
    page: SitePage,
    section: PageSection | None,
    form,
    request=None,
) -> dict:
    from django.conf import settings

    content_f, display_f, data_f = _split_homepage_section_form_fields(form)
    extra_context: dict = {
        'workspace': True,
        'frontend_url': getattr(settings, 'FRONTEND_URL', ''),
        'dashboard_today': timezone.localdate(),
        'search_action': reverse('dashboard:seo-manager'),
        'hp_form_content_fields': content_f,
        'hp_form_display_fields': display_f,
        'hp_form_data_fields': data_f,
        'section_manager_url': _section_manager_admin_path(page, request),
        'page_settings_href': _page_settings_href(page, request),
    }
    if section:
        catalog_section_ids = (
            {section.pk} if _section_items_from_catalog(section, page) else set()
        )
        _attach_catalog_section_admin_panels(page, [section], catalog_section_ids)
        extra_context['catalog_section_ids'] = catalog_section_ids
        extra_context['section_display_title'] = section_display_title(section)
        from cms.section_tabs import section_destination_tabs

        extra_context['homepage_tab_labels'] = section_destination_tabs(section)
    else:
        extra_context['catalog_section_ids'] = set()
        extra_context['section_display_title'] = 'Add section'
        extra_context['homepage_tab_labels'] = []
    section_keys = None
    if section and page.page_type == SitePage.TYPE_HOMEPAGE:
        section_keys = _HOMEPAGE_PAIRED_PREVIEW_KEYS if section.key in _HOMEPAGE_PAIRED_PREVIEW_KEYS else frozenset({section.key})
    preview_bundle = _homepage_preview_bundle(page, section_keys=section_keys)
    if section and page.page_type == SitePage.TYPE_HOMEPAGE:
        focused_preview = _section_edit_preview_payload(page, section, preview_bundle['preview'])
        preview_bundle = {
            **preview_bundle,
            'preview': focused_preview,
            'section_edit_single_preview': True,
            'homepage_composite_preview': section.key in _HOMEPAGE_PAIRED_PREVIEW_KEYS
            and _HOMEPAGE_PAIRED_PREVIEW_KEYS.issubset({
                row.get('key') for row in (focused_preview.get('sections') or []) if isinstance(row, dict)
            }),
        }
    extra_context.update(preview_bundle)
    if request is not None:
        from dashboard.cms.more_tickets_workspace import in_more_tickets_workspace
        from dashboard.more_tickets_nav import (
            cities_directory_preview_context,
            countries_directory_preview_context,
            venues_directory_preview_context,
        )

        if in_more_tickets_workspace(request):
            if page.slug == DIRECTORY_VENUES:
                extra_context.update(venues_directory_preview_context())
            elif page.slug == DIRECTORY_CITIES:
                extra_context.update(cities_directory_preview_context())
            elif page.slug == DIRECTORY_COUNTRIES:
                extra_context.update(countries_directory_preview_context())
            elif page.slug == 'faqs':
                from dashboard.more_tickets_nav import faqs_page_preview_context

                extra_context.update(faqs_page_preview_context())
            elif page.slug == 'contact-us':
                from dashboard.more_tickets_nav import contact_us_page_preview_context

                extra_context.update(contact_us_page_preview_context())
            elif page.slug == 'about-us':
                from dashboard.more_tickets_nav import about_us_page_preview_context

                extra_context.update(about_us_page_preview_context())
            elif page.slug == 'sell-tickets':
                from dashboard.more_tickets_nav import sell_tickets_page_preview_context

                extra_context.update(sell_tickets_page_preview_context())
            elif page.slug == 'blog':
                from dashboard.more_tickets_nav import blog_page_preview_context

                extra_context.update(blog_page_preview_context())
    return extra_context


def _section_admin_active(page: SitePage, request=None) -> str:
    if page.page_type == SitePage.TYPE_CONTENT and page.slug == 'blog':
        return 'blog-layout'
    if request is not None:
        from dashboard.cms.more_tickets_workspace import in_more_tickets_workspace
        from dashboard.more_tickets_nav import (
            MORE_TICKETS_COMPANY_SLUGS,
            company_page_nav_active,
            more_tickets_directory_slugs,
            more_tickets_hub_active,
            more_tickets_nav_active,
        )

        if in_more_tickets_workspace(request):
            slug = page.slug
            if slug == MORE_HUB_SLUG and page.page_type == SitePage.TYPE_CATEGORY_HUB:
                return more_tickets_hub_active()
            if slug in more_tickets_directory_slugs():
                return more_tickets_nav_active(slug)
            if page.page_type == SitePage.TYPE_CONTENT and slug in MORE_TICKETS_COMPANY_SLUGS:
                return company_page_nav_active(slug)
    if page.page_type == SitePage.TYPE_CONTENT:
        return 'company-pages'
    if page.page_type == SitePage.TYPE_SECTION_LIBRARY:
        return 'common-sections'
    from cms.pages.kinds import ENTITY_EVENT, ENTITY_TOURNAMENT

    route = _editor_hub_route(page)
    if route:
        return route['active']
    if page.page_type == SitePage.TYPE_ENTITY_DETAIL:
        from cms.pages.kinds import ENTITY_EVENT, ENTITY_TEAM, ENTITY_TOURNAMENT

        extra = page.extra or {}
        if extra.get('entity_kind') == 'music_show_category':
            return 'music-category-pages'
        if extra.get('entity_kind') == ENTITY_EVENT:
            return 'event-pages'
        if extra.get('entity_kind') == ENTITY_TOURNAMENT:
            return 'tournament-pages'
        if extra.get('entity_kind') == ENTITY_TEAM:
            return 'team-pages'
        return 'entity-pages'
    if page.page_type == SitePage.TYPE_REQUEST_TICKET:
        return 'request-ticket'
    return 'homepage'


def _section_items_from_catalog(section: PageSection, page: SitePage) -> bool:
    if section_uses_tournaments_accordion(section, page) or section_uses_music_categories_accordion(
        section,
        page,
    ):
        return True
    if page.page_type == SitePage.TYPE_CATEGORY_HUB:
        return (
            section_uses_football_catalog(section, page)
            or section_uses_music_catalog(section, page)
            or section_uses_sports_catalog(section, page)
            or section_uses_more_tickets_catalog(section, page)
        )
    if page.page_type == SitePage.TYPE_DIRECTORY:
        if section_uses_tournaments_accordion(section, page) or section_uses_music_categories_accordion(
            section,
            page,
        ):
            return True
        return section_uses_directory_catalog(section, page)
    if page.page_type == SitePage.TYPE_ENTITY_DETAIL:
        return section_uses_entity_detail_catalog(section, page)
    return section_uses_catalog(section.key, section.extra or {})


def _catalog_section_blocks_item_crud(section: PageSection, page: SitePage, item: SectionItem | None = None) -> bool:
    """Catalog sections use live lists; allow CRUD only for manual or override SectionItem rows."""
    if not _section_items_from_catalog(section, page):
        return False
    if item is None:
        return True
    if section_item_is_catalog_override(item):
        return False
    extra = item.extra or {}
    if not (extra.get('entity_type') or extra.get('override_entity_type')):
        return False
    return True


_HOMEPAGE_EDIT_DISPLAY_FIELDS = frozenset(
    {
        'heading_tag', 'subheading_tag', 'is_visible', 'background_image_url', 'sort_order',
        'blog_show_search',
        # Side photo beside the text (sports category page sections).
        *SIDE_PHOTO_FIELD_NAMES,
    }
)
_HOMEPAGE_EDIT_DATA_FIELDS = frozenset(
    {
        'content_format',
        'section_tabs', 'tournament_filter_ids', 'hero_tournament_ids', 'hero_badge_ids', 'hero_badge_order', 'reference_category_ids',
        'items_data_source',
        'catalog_limit',
        'catalog_limit_per_tab',
        'accordion_label',
        'blog_categories',
        'blog_per_page',
        'brand_badges',
        'mosaic_image_football_field',
        'mosaic_image_football_hero',
        'mosaic_image_concert',
        'mosaic_image_football_ball',
        'marketplace_image_football',
        'marketplace_image_concert',
        'marketplace_image_f1',
        'marketplace_image_stadium',
        # Promo and quick-facts side cards ("Buy … tickets with confidence" sections).
        *sidecard_form_field_names(),
    }
)


def _upload_field_for(form, base_name: str):
    upload_name = f'{base_name}_upload'
    if upload_name in form.fields:
        return form[upload_name]
    return None


def _split_homepage_section_form_fields(form) -> tuple[list, list, list]:
    content_fields: list = []
    display_fields: list = []
    data_fields: list = []
    for field in form:
        if field.name in ('extra', 'content_blocks') or field.name.endswith('_upload'):
            continue
        bucket = content_fields
        if field.name in _HOMEPAGE_EDIT_DISPLAY_FIELDS:
            bucket = display_fields
        elif field.name in _HOMEPAGE_EDIT_DATA_FIELDS:
            bucket = data_fields
        bucket.append(field)
        upload_field = _upload_field_for(form, field.name)
        if upload_field is not None:
            bucket.append(upload_field)
    return content_fields, display_fields, data_fields


_TOPBAR_LOGO_CACHE_KEY = 'dashboard:topbar_logo_url:v1'


def _homepage_topbar_logo_url() -> str:
    cached = cache.get(_TOPBAR_LOGO_CACHE_KEY)
    if cached is not None:
        return cached
    topbar = SitePage.topbar()
    topbar_extra = (topbar.extra or {}) if topbar else {}
    logo_url = topbar_extra.get('logo_dark_url') or topbar_extra.get('logo_url') or ''
    cache.set(_TOPBAR_LOGO_CACHE_KEY, logo_url, 300)
    return logo_url


def _homepage_preview_bundle(page: SitePage, *, section_keys: frozenset[str] | None = None) -> dict:
    from dashboard.cms.company_pages import storefront_page_url
    from cms.public_cache import PAGE_PAYLOAD_VERSION, cache_version
    # Never reuse or publish previews from an uncommitted edit transaction.
    use_cache = not transaction.get_connection().in_atomic_block
    from hashlib import sha256
    selection = sha256('\0'.join(sorted(section_keys)).encode()).hexdigest()[:16] if section_keys is not None else 'all'
    key = f'cms:admin:preview:{PAGE_PAYLOAD_VERSION}:{page.pk}:{cache_version()}:{selection}'
    preview = cache.get(key) if use_cache else None
    if preview is None:
        preview = serialize_page(page, include_hidden=True, admin_preview=True, preview_section_keys=section_keys)
        if use_cache:
            cache.set(key, preview, 30)
    storefront_slug = '' if page.page_type == SitePage.TYPE_HOMEPAGE else page.slug
    return {
        'published_storefront_preview_url': storefront_page_url(storefront_slug) if page.is_published else '',
        'preview': preview,
        'homepage_logo_url': _homepage_topbar_logo_url(),
    }


_HOMEPAGE_PAIRED_PREVIEW_KEYS = frozenset({'seo-content', 'marketplace'})


def _section_edit_preview_payload(
    page: SitePage,
    section: PageSection | None,
    full_preview: dict,
) -> dict:
    """Focused preview while editing — one section, or a paired row (SEO + marketplace)."""
    if not section or page.page_type != SitePage.TYPE_HOMEPAGE:
        return full_preview
    sections = full_preview.get('sections')
    if not isinstance(sections, list):
        return full_preview
    if section.key in _HOMEPAGE_PAIRED_PREVIEW_KEYS:
        paired = [row for row in sections if isinstance(row, dict) and row.get('key') in _HOMEPAGE_PAIRED_PREVIEW_KEYS]
        if paired:
            payload = dict(full_preview)
            payload['sections'] = paired
            return payload
    match = None
    for row in sections:
        if not isinstance(row, dict):
            continue
        if row.get('key') != section.key:
            continue
        row_id = row.get('id')
        if row_id is not None and section.pk and int(row_id) == int(section.pk):
            match = row
            break
        if match is None:
            match = row
    if not match:
        return full_preview
    payload = dict(full_preview)
    payload['sections'] = [match]
    return payload


def _attach_catalog_section_admin_panels(page: SitePage, sections, catalog_section_ids: set[int]) -> None:
    for section in sections:
        if section.pk in catalog_section_ids:
            section.catalog_admin_panel = catalog_section_admin_panel(section, page)
            section.catalog_picker_kinds = catalog_picker_kinds(section, page)
            from cms.section_tabs import section_destination_tabs

            section.catalog_picker_tabs = section_destination_tabs(section)
        else:
            section.catalog_admin_panel = None
            section.catalog_picker_kinds = []


def _move(request, instance, success_url: str):
    direction = request.POST.get('direction')
    if move_ordered(instance, direction):
        messages.success(request, 'Order updated.')
    else:
        messages.error(request, 'Could not move that item.')
    return redirect(success_url)


def _visible_only_cms_payload(value):
    if isinstance(value, list):
        return [
            _visible_only_cms_payload(row)
            for row in value
            if not isinstance(row, dict) or row.get('is_visible', True)
        ]
    if isinstance(value, dict):
        return {key: _visible_only_cms_payload(child) for key, child in value.items()}
    return value


def _topbar_editor_payload(page):
    # Cache data only, never an authenticated response or its CSRF/user context.
    from cms.public_cache import cache_version, PAGE_PAYLOAD_VERSION
    key = f'cms:admin:topbar:{PAGE_PAYLOAD_VERSION}:{page.pk}:{cache_version()}'
    payload = cache.get(key)
    if payload is None:
        payload = serialize_page(page, include_hidden=True, admin_preview=True)
        # The navigation editor has no seating-category control. Do not repeat
        # these venue arrays in every embedded editor/preview fixture.
        def compact(value):
            if isinstance(value, dict):
                value.pop('seat_categories', None)
                for child in value.values():
                    compact(child)
            elif isinstance(value, list):
                for child in value:
                    compact(child)
        compact(payload)
        cache.set(key, payload, 15)
    return payload


def _topbar_live_preview_context(page: SitePage, editor_payload=None) -> dict:
    extra = page.extra or {}
    logo_url = extra.get('logo_dark_url') or extra.get('logo_url') or ''
    if editor_payload is None:
        editor_payload = _topbar_editor_payload(page)
    preview_payload = _visible_only_cms_payload(editor_payload)
    visible_nav = primary_navigation_items(preview_payload)
    football_tree = next(
        (item.get('children') or [] for item in visible_nav if item.get('slug') == 'football-tickets'),
        [],
    )
    sports_tree = next(
        (item.get('children') or [] for item in visible_nav if item.get('slug') == 'sports-tickets'),
        [],
    )
    music_tree = next(
        (item.get('children') or [] for item in visible_nav if item.get('slug') == 'music-show-tickets'),
        [],
    )
    mega_nav_roots = [
        item for item in visible_nav if (item.get('extra') or {}).get('mega')
    ]
    return {
        'preview': preview_payload,
        'topbar_logo_url': logo_url,
        'topbar_logo_href': extra.get('logo_href') or '/',
        'topbar_preview_inline_logo': True,
        'football_nav_json': football_tree,
        'sports_nav_json': sports_tree,
        'music_nav_json': music_tree,
        'cascade_nav_json': {
            item.get('slug'): item.get('children') or []
            for item in mega_nav_roots
            if item.get('slug') and (item.get('extra') or {}).get('mega') in (
                'football_cascade', 'tournament_cascade', 'category_tournament_cascade', 'performer_cascade')
        },
        'mega_nav_roots': mega_nav_roots,
    }


def _utility_preview(payload):
    menu = next((menu for menu in payload.get('menus', [])
                 if menu.get('key') == 'utility' and menu.get('is_visible', True)), None)
    result = {'visible': bool(menu), 'links': [], 'ratings': [], 'dropdowns': []}
    for item in (menu or {}).get('items', []):
        if not item.get('is_visible', True):
            continue
        if (item.get('extra') or {}).get('rating') is not None:
            result['ratings'].append(item)
        elif item.get('children'):
            result['dropdowns'].append({**item, 'options': [child for child in item['children'] if child.get('is_visible', True)]})
        else:
            result['links'].append(item)
    return result


@admin_required
def topbar_editor(request):
    page = _page(SitePage.TYPE_TOPBAR)
    utility_form = TopbarUtilityForm(request.POST if request.method == 'POST' else None, page=page)
    if request.method == 'POST' and utility_form.is_valid():
        utility_form.save()
        messages.success(request, 'Utility bar saved.')
        return redirect('dashboard:topbar')
    # Build the full editable tree once; the preview uses the same visible nodes.
    editor_payload = _topbar_editor_payload(page)
    primary_nav = primary_navigation_items(editor_payload)

    preview_bundle = _topbar_live_preview_context(page, editor_payload)
    football_tree = preview_bundle['football_nav_json']
    sports_tree = preview_bundle['sports_nav_json']
    trees = _menu_tree(page)
    chrome_menu_tree = [node for node in trees if node['menu'].key != 'primary']
    primary_menu = page.menus.filter(key='primary').first()
    catalog_order_panels: dict[int, dict] = {}
    if primary_menu:
        for nav_root in NavItem.objects.filter(menu=primary_menu, parent__isnull=True):
            mega = effective_nav_extra(nav_root).get('mega')
            if mega in ('tournament_cascade', 'football_cascade'):
                catalog_order_panels[nav_root.pk] = catalog_order_panel(nav_root)
    for item in primary_nav:
        item['editor_tree_id'] = f"sports-editor-tree-{item['id']}"
        panel = catalog_order_panels.get(item.get('id') or 0)
        if panel:
            item['catalog_order_panel'] = panel
            item['nav_picker_kinds'] = ['tournament']
    music_tree = preview_bundle['music_nav_json']
    if primary_menu:
        for nav_root in NavItem.objects.filter(menu=primary_menu, parent__isnull=True):
            if effective_nav_extra(nav_root).get('mega') == 'music_category_cascade':
                panel = _music_category_admin_panel(nav_root)
                for item in primary_nav:
                    if item.get('id') == nav_root.pk:
                        item['music_category_panel'] = panel
                        for cat_node in item.get('children') or []:
                            cat_extra = cat_node.get('extra') or {}
                            if cat_extra.get('source') != 'cms':
                                continue
                            cat_id = cat_node.get('id')
                            if not cat_id:
                                continue
                            category_item = NavItem.objects.filter(pk=cat_id).first()
                            if category_item:
                                cat_node['music_performer_panel'] = _music_performer_column_panel(
                                    category_item,
                                    nav_root,
                                )
    return render(
        request,
        'dashboard/cms/topbar.html',
        _base_context(
            request,
            cms_page=page,
            menu_tree=chrome_menu_tree,
            utility_form=utility_form,
            utility_preview=_utility_preview(editor_payload),
            primary_nav=primary_nav,
            primary_menu=primary_menu,
            catalog_order_panels=catalog_order_panels,
            catalog_stats=football_catalog_stats(len(football_tree)),
            column_mega_picker_kinds=['tournament', 'event', 'team', 'performer'],
            music_category_picker_kinds=['performer', 'event'],
            active='topbar',
            **preview_bundle,
        ),
    )


MENU_ORDER_MEGAS = ('category_tournament_cascade', 'football_cascade', 'tournament_cascade',
                    'music_category_cascade', 'performer_cascade')
MENU_ORDER_HINTS = {
    'category_tournament_cascade': 'Categories with tournaments are listed first, then A to Z.',
    'football_cascade': 'Tournaments follow the order set here.',
    'tournament_cascade': 'Tournaments follow the order set here.',
    'music_category_cascade': 'Categories, performers and events follow the order set here.',
    'performer_cascade': 'Performers and events follow the order set here.',
}


@admin_required
def menu_order(request):
    """Menu order workspace: arrange every mega menu link, with a live header preview beside it."""
    page = _page(SitePage.TYPE_TOPBAR)
    editor_payload = _topbar_editor_payload(page)
    preview_bundle = _topbar_live_preview_context(page, editor_payload)
    menus = []
    for item in primary_navigation_items(editor_payload):
        extra = item.get('extra') or {}
        if extra.get('mega') not in MENU_ORDER_MEGAS or not item.get('id'):
            continue
        orders = (extra.get('sports_navigation') or {}).get('orders') or {}
        children = item.get('children') or []
        menus.append({
            **item,
            'editor_tree_id': f"menu-order-tree-{item['id']}",
            'order_hint': MENU_ORDER_HINTS.get(extra.get('mega'), ''),
            'custom_order': bool(orders.get('')),
            'visible_count': sum(1 for child in children if child.get('is_visible', True)),
            'with_children': sum(1 for child in children if child.get('is_visible', True)
                                 and any(kid.get('is_visible', True) for kid in child.get('children') or [])),
        })
    requested = request.GET.get('menu', '')
    selected = next((menu for menu in menus if menu['slug'] == requested), menus[0] if menus else None)
    return render(
        request,
        'dashboard/cms/menu_order.html',
        _base_context(
            request,
            cms_page=page,
            menu_items=menus,
            selected_menu=selected,
            utility_preview=_utility_preview(editor_payload),
            highlight_nav_slug=selected['slug'] if selected else '',
            active='menu-order',
            **preview_bundle,
        ),
    )


@admin_required
def footer_editor(request):
    page = _page(SitePage.TYPE_FOOTER)
    sections = page.sections.prefetch_related('items').order_by('sort_order', 'id')
    brand_section = page.sections.filter(key='brand-strip').first()
    guarantees_section = page.sections.filter(key='guarantees').first()
    column_tree = []
    utility_tree = []
    utility_keys = {'quick-links', 'social'}
    for node in _menu_tree(page):
        if node['menu'].key in utility_keys:
            utility_tree.append(node)
        else:
            column_tree.append(node)
    topbar = SitePage.topbar()
    topbar_extra = (topbar.extra or {}) if topbar else {}
    footer_logo_url = topbar_extra.get('logo_dark_url') or topbar_extra.get('logo_url') or ''
    brand_extra = (brand_section.extra or {}) if brand_section else {}
    column_heading_tag = brand_extra.get('column_heading_tag') or 'h4'
    return render(
        request,
        'dashboard/cms/footer.html',
        _base_context(
            request,
            cms_page=page,
            menu_tree=column_tree,
            utility_menu_tree=utility_tree,
            sections=sections,
            brand_section=brand_section,
            guarantees_section=guarantees_section,
            preview=serialize_page(page, include_hidden=False, admin_preview=True),
            footer_logo_url=footer_logo_url,
            column_heading_tag=column_heading_tag,
            active='footer',
        ),
    )


@admin_required
def auth_editor(request):
    import json

    page = _page(SitePage.TYPE_AUTH)
    sections = page.sections.order_by('sort_order', 'id')
    preview = serialize_page(page, include_hidden=False)
    return render(
        request,
        'dashboard/cms/auth.html',
        _base_context(
            request,
            cms_page=page,
            sections=sections,
            payload=serialize_page(page, include_hidden=True),
            preview_json=json.dumps(preview, indent=2),
            active='auth',
        ),
    )


@admin_required
def auth_section_edit(request, pk):
    page = _page(SitePage.TYPE_AUTH)
    section = get_object_or_404(PageSection, pk=pk, page=page)
    if (page.extra or {}).get('entity_kind') == 'tournament' and request.method == 'GET' and request.GET.get('advanced') != '1':
        return redirect(reverse('dashboard:entity-page-editor', args=[page.slug]) + '?section=' + (str(section.pk) if section else 'new') + ('&blank=1' if request.GET.get('blank') == '1' else ''))
    if page.page_type == SitePage.TYPE_CONTENT and request.method == 'GET' and request.GET.get('advanced') != '1' and request.GET.get('edit_tab') != 'data':
        return redirect(reverse('dashboard:company-page-editor', args=[page.slug]) + '?section=' + (str(section.pk) if section else 'new') + '&blank=1')
    form = bind_cms_form(request, PageSectionForm, instance=section, page=page)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Auth modal copy saved.')
        return redirect('dashboard:auth')
    return render(
        request,
        'dashboard/cms/section_form.html',
        _base_context(
            request,
            form=form,
            cms_page=page,
            page_section=section,
            title=f'Edit {section.heading or section.key} modal',
            cancel_url='/admin/auth/',
            active='auth',
        ),
    )


@admin_required
def request_ticket_editor(request):
    page = _page(SitePage.TYPE_REQUEST_TICKET)
    return _render_section_page_manager(
        request,
        page,
        manager_title='Request ticket page',
        manager_subtitle='Create a clear, welcoming ticket request experience. Manage content, form copy and visibility in one place.',
        active='request-ticket',
        request_ticket_manager=True,
        preview_kicker='Ticket request preview',
        live_page_url=(getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/') + '/request-ticket',
        section_add_hub=page.slug,
    )


@admin_required
def request_ticket_page_settings(request):
    page = _page(SitePage.TYPE_REQUEST_TICKET)
    form = bind_cms_form(request, RequestTicketSitePageForm, instance=page)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Request ticket page settings saved.')
        return redirect('dashboard:request-ticket')
    return render(
        request,
        'dashboard/form.html',
        _base_context(
            request,
            form=form,
            cms_page=page,
            title='Request ticket — page & SEO',
            cancel_url='/admin/request-ticket/',
            active='request-ticket',
        ),
    )


@admin_required
def homepage_editor(request):
    page = _page(SitePage.TYPE_HOMEPAGE)
    return _render_section_page_manager(
        request,
        page,
        manager_title='Homepage Manager',
        manager_subtitle='Manage homepage sections — drag to reorder, toggle visibility, and edit each block.',
        active='homepage',
        manager_api_note='Public API: /api/cms/homepage/',
        preview_kicker='Live Homepage Preview',
        homepage_composite_preview=True,
    )


def _bump_cms_public_cache() -> None:
    from cms.public_cache import bump_public_cache

    bump_public_cache()


@admin_required
@require_POST
def cms_page_sections_reorder(request, page_pk: int):
    page = get_object_or_404(SitePage, pk=page_pk)
    if page.page_type not in SECTION_MANAGED_PAGE_TYPES:
        return JsonResponse({'error': 'Page does not support section reorder'}, status=404)
    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    order = payload.get('order')
    if not isinstance(order, list) or not order:
        return JsonResponse({'error': 'order must be a non-empty list'}, status=400)
    try:
        ordered_pks = [int(pk) for pk in order]
    except (TypeError, ValueError):
        return JsonResponse({'error': 'order must contain integer ids'}, status=400)

    qs = page.sections.all()
    if len(ordered_pks) != len(set(ordered_pks)) or not apply_sort_order(qs, ordered_pks):
        return JsonResponse({'error': 'order must include every section once'}, status=400)

    visibility = payload.get('visibility')
    if isinstance(visibility, list):
        by_id = {row.pk: row for row in qs}
        for row in visibility:
            if not isinstance(row, dict):
                continue
            try:
                section_id = int(row.get('id'))
            except (TypeError, ValueError):
                continue
            section = by_id.get(section_id)
            if section is None:
                continue
            is_visible = bool(row.get('is_visible'))
            if section.is_visible != is_visible:
                section.is_visible = is_visible
                section.save(update_fields=['is_visible', 'updated_at'])

    if page.page_type == SitePage.TYPE_HOMEPAGE:
        page.extra = {**(page.extra or {}), 'storefront_section_order': list(qs.order_by('sort_order', 'id').values_list('key', flat=True))}
        page.save(update_fields=['extra', 'updated_at'])
    else:
        page.save(update_fields=['updated_at'])
    _bump_cms_public_cache()
    return JsonResponse(
        {
            'data': {
                'detail': 'Section changes saved.',
                'saved_at': timezone.now().isoformat(),
            }
        }
    )


@admin_required
@require_POST
def homepage_sections_reorder(request):
    page = _page(SitePage.TYPE_HOMEPAGE)
    return cms_page_sections_reorder(request, page_pk=page.pk)


@admin_required
@require_POST
def cms_section_toggle_visibility(request, pk: int):
    section = get_object_or_404(PageSection.objects.select_related('page'), pk=pk)
    if section.page.page_type not in SECTION_MANAGED_PAGE_TYPES:
        return JsonResponse({'error': 'Section does not support visibility toggle'}, status=404)
    section.is_visible = not section.is_visible
    section.save(update_fields=['is_visible', 'updated_at'])
    return JsonResponse({'data': {'is_visible': section.is_visible}})


@admin_required
@require_POST
def homepage_section_toggle_visibility(request, pk):
    return cms_section_toggle_visibility(request, pk)


def _category_hub_nav_extras(slug: str) -> dict:
    route = CATEGORY_HUB_ROUTES[slug]
    primary_nav = NavItem.objects.filter(
        menu__key='primary',
        slug=route['nav_slug'],
        parent__isnull=True,
    ).first()
    tournament_order_panel = (
        catalog_order_panel(primary_nav)
        if primary_nav and slug in (FOOTBALL_HUB_SLUG, SPORTS_HUB_SLUG)
        else None
    )
    music_category_panel = (
        _music_category_admin_panel(primary_nav) if primary_nav and slug == MUSIC_HUB_SLUG else None
    )
    return {
        'primary_nav': primary_nav,
        'music_category_panel': music_category_panel,
        'order_panel_sport': {'catalog_order_panel': tournament_order_panel} if tournament_order_panel else None,
        'show_tournament_order': slug in (FOOTBALL_HUB_SLUG, SPORTS_HUB_SLUG),
        'show_music_category_panel': slug == MUSIC_HUB_SLUG and music_category_panel is not None,
    }


@admin_required
def football_tickets_editor(request):
    from dashboard.cms.company_pages import storefront_page_url
    route = CATEGORY_HUB_ROUTES[FOOTBALL_HUB_SLUG]
    page = _category_hub_page(FOOTBALL_HUB_SLUG)
    return _render_section_page_manager(
        request,
        page,
        manager_title='Football Tickets Manager',
        football_manager=True,
        live_page_url=storefront_page_url(FOOTBALL_HUB_SLUG),
        preview_kicker='Live Football Preview',
        manager_subtitle='Manage your football page — arrange sections, update content, and control what visitors see.',
        active=route['active'],
        manager_api_note=f'Public API: {route["api_path"]} · /api/cms/pages/{page.slug}/',
        section_add_hub=FOOTBALL_HUB_SLUG,
        **_category_hub_nav_extras(FOOTBALL_HUB_SLUG),
    )


@admin_required
def music_show_tickets_editor(request):
    route = CATEGORY_HUB_ROUTES[MUSIC_HUB_SLUG]
    page = _category_hub_page(MUSIC_HUB_SLUG)
    return _render_section_page_manager(
        request,
        page,
        manager_title='Music & show tickets page',
        manager_subtitle='Concerts, comedy, theatre and festivals — same CMS model as football tickets',
        active=route['active'],
        manager_api_note=f'Public API: {route["api_path"]} · /api/cms/pages/{page.slug}/',
        section_add_hub=MUSIC_HUB_SLUG,
        **_category_hub_nav_extras(MUSIC_HUB_SLUG),
    )


@admin_required
def sports_tickets_editor(request):
    route = CATEGORY_HUB_ROUTES[SPORTS_HUB_SLUG]
    page = _category_hub_page(SPORTS_HUB_SLUG)
    return _render_section_page_manager(
        request,
        page,
        manager_title='Sports tickets page',
        manager_subtitle='Formula 1, tennis, NFL and more — catalog lists sync from sports events',
        active=route['active'],
        manager_api_note=f'Public API: {route["api_path"]} · /api/cms/pages/{page.slug}/',
        section_add_hub=SPORTS_HUB_SLUG,
        **_category_hub_nav_extras(SPORTS_HUB_SLUG),
    )


@admin_required
def more_tickets_editor(request):
    from dashboard.cms.more_tickets_workspace import leave_admin_workspace

    leave_admin_workspace(request)
    route = CATEGORY_HUB_ROUTES[MORE_HUB_SLUG]
    page = _category_hub_page(MORE_HUB_SLUG)
    return _render_section_page_manager(
        request,
        page,
        manager_title='More tickets page',
        manager_subtitle='Cross-category hub — venues, cities, countries and help routes',
        active=route['active'],
        manager_api_note=f'Public API: {route["api_path"]} · /api/cms/pages/{page.slug}/',
        section_add_hub=MORE_HUB_SLUG,
        **_category_hub_nav_extras(MORE_HUB_SLUG),
    )


def _category_hub_page_settings(
    request,
    slug: str,
    label: str,
    editor_route: str,
    *,
    nav_active: str | None = None,
):
    route = CATEGORY_HUB_ROUTES[slug]
    page = _category_hub_page(slug)
    editor_url = reverse(editor_route)
    active = nav_active or route['active']
    if request.GET.get('advanced') != '1' and (request.method != 'POST' or 'page-title' in request.POST):
        from dashboard.cms.seo_views import homepage_seo_settings
        return homepage_seo_settings(request, page, editor_url=editor_url, advanced_url=request.path + '?advanced=1')
    form = bind_cms_form(request, CategoryHubSitePageForm, instance=page)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'{label} page settings saved.')
        return redirect(editor_route)
    return render(
        request,
        'dashboard/form.html',
        _base_context(
            request,
            form=form,
            cms_page=page,
            title=f'{label} — page & SEO',
            cancel_url=editor_url,
            active=active,
        ),
    )


@admin_required
def football_tickets_page_settings(request):
    return _category_hub_page_settings(
        request,
        FOOTBALL_HUB_SLUG,
        'Football tickets',
        'dashboard:football-tickets',
    )


@admin_required
def music_show_tickets_page_settings(request):
    return _category_hub_page_settings(
        request,
        MUSIC_HUB_SLUG,
        'Music & show tickets',
        'dashboard:music-show-tickets',
    )


@admin_required
def sports_tickets_page_settings(request):
    return _category_hub_page_settings(
        request,
        SPORTS_HUB_SLUG,
        'Sports tickets',
        'dashboard:sports-tickets',
    )


@admin_required
def more_tickets_page_settings(request):
    return _category_hub_page_settings(
        request,
        MORE_HUB_SLUG,
        'More tickets',
        'dashboard:more-tickets',
    )


@admin_required
def football_teams_editor(request):
    route = DIRECTORY_HUB_ROUTES[DIRECTORY_FOOTBALL_TEAMS]
    page = _directory_hub_page(DIRECTORY_FOOTBALL_TEAMS)
    return _render_section_page_manager(
        request,
        page,
        manager_title='Football teams page',
        manager_subtitle=(
            'Storefront /en/football-teams — edit hero, images, SEO, section content, visibility and order; '
            'team cards sync from the catalog (Performers for card backgrounds).'
        ),
        active=route['active'],
        manager_api_note=(
            f'Public API: {route["api_path"]} (alias /api/cms/football-teams/) · '
            f'/api/cms/pages/teams/ · /api/cms/pages/{page.slug}/'
        ),
        section_add_hub=DIRECTORY_FOOTBALL_TEAMS,
        football_manager=True,
    )


@admin_required
def football_tournaments_directory_editor(request):
    route = DIRECTORY_HUB_ROUTES[DIRECTORY_FOOTBALL_TOURNAMENTS]
    page = _directory_hub_page(DIRECTORY_FOOTBALL_TOURNAMENTS)
    return _render_section_page_manager(
        request,
        page,
        manager_title='Football tournaments',
        manager_subtitle=(
            'Storefront /football-tournaments — edit hero, guides, FAQs and hub sections; '
            'competition cards sync from the catalog (Tournaments for card backgrounds).'
        ),
        active=route['active'],
        manager_api_note=(
            f'Public API: {route["api_path"]} (alias /api/cms/football-tournaments/) · '
            f'/api/cms/pages/football-tournaments/'
        ),
        section_add_hub=DIRECTORY_FOOTBALL_TOURNAMENTS,
    )


@admin_required
def artists_directory_editor(request):
    route = DIRECTORY_HUB_ROUTES[DIRECTORY_ARTISTS]
    page = _directory_hub_page(DIRECTORY_ARTISTS)
    return _render_section_page_manager(
        request,
        page,
        manager_title='Artists directory',
        manager_subtitle='Concerts and live acts — performers sync from events',
        active=route['active'],
        manager_api_note=f'Public API: {route["api_path"]} · /api/cms/pages/{page.slug}/',
        section_add_hub=DIRECTORY_ARTISTS,
    )


def _directory_hub_page_settings(
    request,
    slug: str,
    label: str,
    editor_route: str,
    *,
    nav_active: str | None = None,
):
    route = DIRECTORY_HUB_ROUTES[slug]
    page = _directory_hub_page(slug)
    editor_url = reverse(editor_route)
    active = nav_active or route['active']
    if request.GET.get('advanced') != '1' and (request.method != 'POST' or 'page-title' in request.POST):
        from dashboard.cms.seo_views import homepage_seo_settings
        return homepage_seo_settings(request, page, editor_url=editor_url, advanced_url=request.path + '?advanced=1')
    form = bind_cms_form(request, CategoryHubSitePageForm, instance=page)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'{label} page settings saved.')
        return redirect(editor_route)
    return render(
        request,
        'dashboard/form.html',
        _base_context(
            request,
            form=form,
            cms_page=page,
            title=f'{label} — page & SEO',
            cancel_url=editor_url,
            active=active,
        ),
    )


@admin_required
def football_teams_page_settings(request):
    return _directory_hub_page_settings(
        request,
        DIRECTORY_FOOTBALL_TEAMS,
        'Football teams',
        'dashboard:football-teams',
    )


@admin_required
def football_tournaments_directory_settings(request):
    return _directory_hub_page_settings(
        request,
        DIRECTORY_FOOTBALL_TOURNAMENTS,
        'Football tournaments',
        'dashboard:football-tournaments',
    )


@admin_required
def artists_directory_settings(request):
    return _directory_hub_page_settings(
        request,
        DIRECTORY_ARTISTS,
        'Artists',
        'dashboard:artists-directory',
    )


@admin_required
def venues_directory_editor(request):
    from dashboard.cms.more_tickets_workspace import leave_admin_workspace

    leave_admin_workspace(request)
    route = DIRECTORY_HUB_ROUTES[DIRECTORY_VENUES]
    page = _directory_hub_page(DIRECTORY_VENUES)
    return _render_section_page_manager(
        request,
        page,
        manager_title='Venues page',
        manager_subtitle='Stadium directory — the grid syncs from catalog venues. Upload photo and card bg_image on each venue record.',
        active=route['active'],
        manager_api_note=f'Public API: {route["api_path"]} · /api/cms/pages/{page.slug}/',
        section_add_hub=DIRECTORY_VENUES,
    )


@admin_required
def cities_directory_editor(request):
    from dashboard.cms.more_tickets_workspace import leave_admin_workspace

    leave_admin_workspace(request)
    route = DIRECTORY_HUB_ROUTES[DIRECTORY_CITIES]
    page = _directory_hub_page(DIRECTORY_CITIES)
    return _render_section_page_manager(
        request,
        page,
        manager_title='Cities page',
        manager_subtitle='City directory — destination cards sync from Cities. Upload images on each city.',
        active=route['active'],
        manager_api_note=f'Public API: {route["api_path"]} · /api/cms/pages/{page.slug}/',
        section_add_hub=DIRECTORY_CITIES,
    )


@admin_required
def countries_directory_editor(request):
    from dashboard.cms.more_tickets_workspace import leave_admin_workspace

    leave_admin_workspace(request)
    route = DIRECTORY_HUB_ROUTES[DIRECTORY_COUNTRIES]
    page = _directory_hub_page(DIRECTORY_COUNTRIES)
    return _render_section_page_manager(
        request,
        page,
        manager_title='Countries page',
        manager_subtitle='Country directory — cards sync from Countries. Upload images on each country.',
        active=route['active'],
        manager_api_note=f'Public API: {route["api_path"]} · /api/cms/pages/{page.slug}/',
        section_add_hub=DIRECTORY_COUNTRIES,
    )


@admin_required
def venues_directory_settings(request):
    return _directory_hub_page_settings(
        request,
        DIRECTORY_VENUES,
        'Venues',
        'dashboard:venues-page',
    )


@admin_required
def cities_directory_settings(request):
    return _directory_hub_page_settings(
        request,
        DIRECTORY_CITIES,
        'Cities',
        'dashboard:cities-page',
    )


@admin_required
def countries_directory_settings(request):
    return _directory_hub_page_settings(
        request,
        DIRECTORY_COUNTRIES,
        'Countries',
        'dashboard:countries-page',
    )


@admin_required
@require_POST
def sync_artist_cms_pages(request):
    from cms.pages.factory import sync_all_artist_entity_pages

    count = sync_all_artist_entity_pages()
    messages.success(request, f'Synced {count} artist CMS page(s) from the catalog.')
    return redirect('dashboard:entity-pages')


@admin_required
def entity_pages(request):
    from dashboard.cms.participant_directory import participant_directory_context

    kind = (request.GET.get('kind') or 'tournament').strip()
    if kind == 'tournament':
        return tournament_cms_pages(request)
    if kind not in ('team', 'artist'):
        raise Http404('Unknown entity type')
    return render(request, 'dashboard/cms/entity_pages.html', _base_context(
        request, **participant_directory_context(request, kind),
    ))


@admin_required
def sports_category_pages(request, music=False):
    """Sports category pages (/sports-tickets/<slug>): one row per page, plus Sports categories
    that don't have a page yet."""
    from cms.pages.kinds import ENTITY_SPORTS_CATEGORY
    from cms.pages.sports_category_pages import page_slug_for_category, sports_categories

    if music:
        ENTITY_SPORTS_CATEGORY = 'music_show_category'
        from cms.pages.music_category_pages import categories as sports_categories
        page_slug_for_category = lambda category: category.slug + '-tickets'
    fe_base = str(getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/')
    pages = {
        page.slug: page
        for page in SitePage.objects.filter(
            page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind=ENTITY_SPORTS_CATEGORY
        ).prefetch_related('sections')
    }
    rows = []
    for page in sorted(pages.values(), key=lambda row: row.title.lower()):
        extra = page.extra or {}
        rows.append({
            'title': str(extra.get('title') or page.title),
            'slug': page.slug,
            'page': page,
            'sections': page.sections.count(),
            'imported': any((section.extra or {}).get('content_source') == 'storefront' for section in page.sections.all()),
            'live_url': f'{fe_base}/en/{extra.get("category_slug") or page.slug}' if fe_base else '',
        })
    search = request.GET.get('q', '').strip()
    rows = [row for row in rows if not search or search.casefold() in (row['title'] + ' ' + row['slug']).casefold()]
    existing_slugs = {(page.extra or {}).get('category_slug') or page.slug for page in pages.values()}
    missing = [
        {'title': category.name, 'slug': page_slug_for_category(category)}
        for category in sports_categories()
        if page_slug_for_category(category) not in existing_slugs
    ]
    return render(request, 'dashboard/cms/sports_category_pages.html', _base_context(
        request,
        rows=rows,
        missing=missing,
        active='music-category-pages' if music else 'sports-category-pages',
        title='Music & show category pages' if music else 'Sports category pages',
        music_categories=music, search=search,
        category_sync_route='dashboard:sync-music-category-pages' if music else 'dashboard:sync-sports-category-pages',
    ))


@admin_required
def music_category_pages(request):
    return sports_category_pages(request, music=True)


@admin_required
@require_POST
def sync_music_category_pages(request):
    from cms.pages.music_category_pages import ensure_pages
    from cms.cache_invalidation import invalidate_public_cms_cache
    pages = ensure_pages({})
    invalidate_public_cms_cache()
    messages.success(request, f'{len(pages)} music category pages ready. Existing edits were kept.')
    return redirect('dashboard:music-category-pages')


@admin_required
@require_POST
def sync_sports_category_pages(request):
    """Create pages for Sports categories that don't have one (existing pages are untouched)."""
    from cms.cache_invalidation import invalidate_public_cms_cache
    from cms.pages.sports_category_pages import ensure_page_for_category, sports_categories

    pages = [ensure_page_for_category(category) for category in sports_categories()]
    invalidate_public_cms_cache()
    messages.success(request, f'{len(pages)} sports category page(s) ready. Existing section edits were kept.')
    return redirect('dashboard:sports-category-pages')


@admin_required
def entity_page_editor(request, slug: str):
    from cms.pages.kinds import ENTITY_ARTIST, ENTITY_EVENT, ENTITY_TEAM, ENTITY_TOURNAMENT

    page = get_object_or_404(SitePage, slug=slug, page_type=SitePage.TYPE_ENTITY_DETAIL)
    if request.method == 'POST':
        return _tournament_content_workspace(request, page)
    if request.GET.get('section', '').isdigit():
        section = get_object_or_404(PageSection, page=page, pk=request.GET['section'])
        return redirect('dashboard:cms-section-edit', pk=section.pk)
    if request.GET.get('section') == 'new':
        return redirect('dashboard:section-library-picker', page_pk=page.pk)
    extra = page.extra or {}
    performer_edit_url = ''
    performer_edit_label = ''
    is_event = extra.get('entity_kind') == ENTITY_EVENT
    is_tournament = extra.get('entity_kind') == ENTITY_TOURNAMENT
    is_team = extra.get('entity_kind') == ENTITY_TEAM
    is_artist = extra.get('entity_kind') == ENTITY_ARTIST
    frontend_url = ''
    entity_reload_copy_url = ''
    entity_reset_sections_url = ''
    reset_sections_confirm = ''
    if is_tournament:
        api_note = (
            f'Public API: /api/cms/football-tournaments/{page.slug}/ · '
            f'/api/cms/tournaments/{page.slug}/ · '
            f'/api/tournaments/{extra.get("catalog_id") or extra.get("entity_id")}/'
        )
        subtitle = (
            'Competition landing page — upcoming fixtures and browse-teams use the catalog; '
            'set section source to CMS to override headings, tables, and cards'
        )
        active = 'tournament-pages'
        entity_reload_copy_url = reverse('dashboard:entity-page-reload-copy', kwargs={'slug': page.slug})
        entity_reset_sections_url = reverse('dashboard:entity-page-reset-sections', kwargs={'slug': page.slug})
        from cms.pages.performer_pages import is_music_page
        if is_music_page(page):
            api_note = f'Public API: /api/cms/performers/{page.slug}/'
        from api.models import Tournament
        from cms.pages.tournament_slug import tournament_public_href

        tid = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
        tournament = Tournament.objects.filter(tournament_id=tid).first() if tid else None
        fe_base = (getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/')
        if fe_base and tournament:
            try:
                frontend_url = f'{fe_base}{tournament_public_href(tournament, page.slug)}'
            except RecursionError:
                frontend_url = ''
    elif is_event:
        api_note = (
            f'Public API: /api/cms/events/{page.slug}/ · /api/cms/pages/{page.slug}/ · '
            f'/api/events/{extra.get("event_id") or extra.get("catalog_id")}/'
        )
        subtitle = (
            'Fixture page — match cards, team fixtures, competitions and other fixtures are live catalog lists '
            '(rename, hide, reorder or limit them); every other section is editable copy, filled automatically '
            "from the fixture's page on 1boxoffice.com after each catalog sync. Edited sections are never overwritten."
        )
        active = 'event-pages'
        entity_reset_sections_url = reverse('dashboard:entity-page-reset-sections', kwargs={'slug': page.slug})
        reset_sections_confirm = (
            'Reset this event page? Every section, including your edits and imported copy, is deleted and the '
            'default sections come back. The copy from 1boxoffice.com is imported again on the next catalog sync.'
        )
        storefront_slug = str(extra.get('storefront_slug') or '')
        fe_base = (getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/')
        if fe_base and storefront_slug.endswith('-tickets'):
            frontend_url = f'{fe_base}/en/{storefront_slug}'
    elif is_team:
        from api.models import Performer

        team_catalog_id = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
        performer = (
            Performer.objects.filter(performer_id=team_catalog_id).only('pk', 'name', 'image', 'bg_image', 'storefront_href').first()
            if team_catalog_id
            else None
        )
        api_note = (
            f'Public API: /api/cms/football-teams/{page.slug}/ · '
            f'/api/cms/teams/{page.slug}/ · /api/cms/pages/{page.slug}/'
        )
        subtitle = (
            'Single team page — listings and browse-other-teams use the catalog; '
            'set section source to CMS to override headings, copy, and cards'
        )
        active = 'team-pages'
        entity_reset_sections_url = reverse('dashboard:entity-page-reset-sections', kwargs={'slug': page.slug})
        if performer:
            performer_edit_url = reverse('dashboard:performer-edit', args=[performer.pk])
            performer_edit_label = performer.name
        from cms.pages.entity_storefront_href import normalize_storefront_href
        public_path = normalize_storefront_href((performer.storefront_href if performer else '') or extra.get('storefront_href') or '/teams/' + page.slug)
        frontend_url = public_path if public_path.startswith(('http://', 'https://')) else str(getattr(settings, 'FRONTEND_URL', '')).rstrip('/') + public_path
    elif extra.get('entity_kind') == 'music_show_category':
        active = 'music-category-pages'
        public_slug = extra.get('category_slug') or page.slug
        api_note = f'Public API: /api/cms/music-show-categories/{public_slug}/'
        subtitle = 'Music & show category — manage sections, images, text, visibility and ordering'
        frontend_url = str(getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/') + '/en/' + public_slug
    elif extra.get('entity_kind') == 'sports_category':
        api_note = f'Public API: /api/cms/sports-categories/{page.slug}/'
        subtitle = (
            'Sports category page (/' + page.slug + ') — upcoming events, popular '
            'competitions, browse tiles and stats come from the catalog; every other section is yours to edit'
        )
        active = 'sports-category-pages'
        fe_base = str(getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/')
        if fe_base:
            frontend_url = f'{fe_base}/en/{page.slug}'
    elif extra.get('entity_kind') in ('city', 'country'):
        kind = extra['entity_kind']
        plural = 'cities' if kind == 'city' else 'countries'
        active = 'city-pages' if kind == 'city' else 'country-pages'
        public_slug = extra.get(kind + '_slug') or page.slug
        api_note = f'Public API: /api/cms/{plural}/{public_slug}/'
        subtitle = 'Destination page — manage content, images, upcoming events and page settings'
        frontend_url = str(getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/') + '/en/' + plural + '/' + public_slug
    elif extra.get('entity_kind') == 'venue':
        active = 'venue-pages'
        api_note = f'Public API: /api/cms/venues/{extra.get("venue_slug")}/' + ('seating-plan/' if extra.get('venue_view') == 'seating-plan' else '')
        subtitle = 'Venue guide and seating plan — edit sections, images, text, visibility and ordering'
        frontend_url = (getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/') + '/en' + extra.get('public_href', '')
    elif is_artist:
        api_note = (
            f'Public API: /api/cms/performers/{page.slug}/'
        )
        subtitle = 'Artist detail page — events sync from catalog when section source is catalog'
        active = 'entity-pages'
    else:
        api_note = f'Public API: /api/cms/pages/{page.slug}/'
        subtitle = 'Entity detail page — fixtures sync from catalog when section source is catalog'
        active = 'entity-pages'
    return _render_section_page_manager(
        request,
        page,
        manager_title=page.title,
        manager_subtitle=subtitle,
        active=active,
        manager_api_note=api_note,
        section_add_hub=page.slug,
        frontend_url=frontend_url,
        performer_edit_url=performer_edit_url,
        performer_edit_label=performer_edit_label,
        entity_visual_manager=is_team,
        entity_logo=(performer.image if performer else '') if is_team else '',
        preview_kicker='Team page preview' if is_team else 'Live page preview',
        entity_reload_copy_url=entity_reload_copy_url,
        entity_reset_sections_url=entity_reset_sections_url,
        entity_reset_sections_confirm=reset_sections_confirm,
    )


@admin_required
def entity_detail_page_settings(request, slug: str):
    # Settings need only the page record, not every section/item or CMS setup.
    page = SitePage.objects.filter(slug=slug, page_type=SitePage.TYPE_ENTITY_DETAIL).first()
    if page is None:
        from cms.pages.resolve import page_by_storefront_alias
        canonical = page_by_storefront_alias(SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL), '/' + slug)
        if canonical is not None:
            return redirect('dashboard:entity-detail-page-settings', slug=canonical.slug)
        raise Http404('Page not found')
    if request.GET.get('advanced') != '1' and (request.method != 'POST' or 'page-title' in request.POST):
        from dashboard.cms.seo_views import homepage_seo_settings
        return homepage_seo_settings(request, page, editor_url=reverse('dashboard:entity-page-editor', args=[page.slug]), advanced_url=request.path + '?advanced=1')
    form = bind_cms_form(request, EntityDetailSitePageForm, instance=page)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Page settings saved. Public API reflects your changes.')
        return redirect('dashboard:entity-page-editor', slug=page.slug)
    extra = page.extra or {}
    kind = extra.get('entity_kind') or 'entity'
    kind_label = {
        'tournament': 'Tournament page',
        'team': 'Team page',
        'event': 'Event page',
        'artist': 'Artist page',
    }.get(kind, 'Entity page')
    return render(
        request,
        'dashboard/form.html',
        _base_context(
            request,
            form=form,
            cms_page=page,
            title=f'{kind_label} — page & SEO',
            cancel_url=reverse('dashboard:entity-page-editor', kwargs={'slug': page.slug}),
            active=_section_admin_active(page, request),
        ),
    )


@admin_required
@require_POST
def entity_page_reload_copy(request, slug: str):
    from cms.pages.kinds import ENTITY_TOURNAMENT
    from cms.public_cache import bump_public_cache
    from cms.content.force import seed_force_context
    from cms.content.tournament_entity_page import apply_tournament_entity_copy

    page = _entity_detail_page(slug)
    extra = page.extra or {}
    if extra.get('entity_kind') != ENTITY_TOURNAMENT:
        messages.error(request, 'Reload copy is only available for tournament pages.')
        return redirect('dashboard:entity-page-editor', slug=page.slug)
    with seed_force_context(True):
        apply_tournament_entity_copy(page, force=True)
    bump_public_cache()
    messages.success(
        request,
        'Section copy was reloaded from the tournament template pack.',
    )
    return redirect('dashboard:entity-page-editor', slug=page.slug)


@admin_required
@require_POST
def entity_page_reset_sections(request, slug: str):
    from cms.pages.kinds import ENTITY_TEAM, ENTITY_TOURNAMENT
    from cms.content.team_entity_page import seed_team_entity_page_sections
    from cms.content.tournament_entity_page import seed_tournament_entity_page_sections

    page = _entity_detail_page(slug)
    extra = page.extra or {}
    kind = extra.get('entity_kind')
    if kind == ENTITY_TEAM:
        seed_team_entity_page_sections(page, replace=True)
        label = 'team'
    elif kind == ENTITY_TOURNAMENT:
        seed_tournament_entity_page_sections(page, replace=True)
        label = 'tournament'
    elif kind == 'event':
        from cms.pages.catalogs.event_fixture import page_event
        from cms.pages.factory import reset_event_entity_page_sections
        from cms.public_cache import bump_public_cache

        event = page_event(page)
        if event is None:
            messages.error(request, 'This event is no longer in the catalog, so its sections cannot be rebuilt.')
            return redirect('dashboard:entity-page-editor', slug=page.slug)
        reset_event_entity_page_sections(page, event)
        bump_public_cache()
        label = 'event'
    else:
        messages.error(request, 'Section reset is only available for team, tournament and event pages.')
        return redirect('dashboard:entity-page-editor', slug=page.slug)
    messages.warning(
        request,
        f'Reset the {label} section structure from the default template. Custom sections may have been replaced.',
    )
    return redirect('dashboard:entity-page-editor', slug=page.slug)


@admin_required
def tournament_cms_pages(request, music=False):
    from dashboard.cms.tournament_directory import tournament_directory_context
    return render(request, 'dashboard/cms/tournament_pages.html', _base_context(
        request, **tournament_directory_context(request, music=music)))


@admin_required
def music_tournament_pages(request):
    return tournament_cms_pages(request, music=True)


@admin_required
@require_POST
def sync_tournament_cms_pages(request):
    from cms.pages.factory import sync_all_tournament_entity_pages
    from cms.pages.kinds import ENTITY_TOURNAMENT
    from cms.content.tournament_entity_page import seed_tournament_entity_page_sections

    count = sync_all_tournament_entity_pages()
    if request.POST.get('repair_structure') == '1':
        repaired = 0
        for page in SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL):
            if (page.extra or {}).get('entity_kind') != ENTITY_TOURNAMENT:
                continue
            seed_tournament_entity_page_sections(page, replace=True)
            repaired += 1
        messages.warning(
            request,
            f'Synced {count} tournament page(s) and reset section structure on {repaired} page(s). '
            'Custom section edits were replaced with the default template.',
        )
    else:
        messages.success(
            request,
            f'Synced {count} tournament CMS page(s) from the catalog (existing section edits were kept).',
        )
    return redirect('dashboard:tournament-pages')


@admin_required
def tournament_cms_page(request, pk: str):
    from api.models import Tournament
    from cms.pages.factory import ensure_tournament_entity_page_for_model

    tournament = get_object_or_404(Tournament, pk=pk)
    from cms.pages.tournament_slug import tournament_page_slug
    from cms.slugs import unique_slug
    page = SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind='tournament', extra__catalog_id=tournament.pk).first()
    if page is None:
        slug = tournament_page_slug(tournament)
        if SitePage.objects.filter(slug=slug).exists():
            slug = unique_slug(SitePage.objects.all(), slug[:55] + '-tournament')
        page = ensure_tournament_entity_page_for_model(tournament, slug=slug)
        page.is_published = False
        page.save(update_fields=['is_published', 'updated_at'])
        messages.success(request, 'Draft page created. Add your content, then publish from Page settings.')
    return redirect('dashboard:entity-page-editor', slug=page.slug)


@admin_required
def team_cms_pages(request):
    from dashboard.cms.team_directory import team_directory_context

    return render(request, 'dashboard/cms/team_pages.html', _base_context(
        request, **team_directory_context(request),
    ))


@admin_required
@require_POST
def sync_team_cms_pages(request):
    from cms.pages.factory import sync_all_team_entity_pages
    from cms.models import SitePage
    from cms.pages.kinds import ENTITY_TEAM
    from cms.content.team_entity_page import seed_team_entity_page_sections

    count = sync_all_team_entity_pages()
    if request.POST.get('repair_structure') == '1':
        repaired = 0
        for page in SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL):
            if (page.extra or {}).get('entity_kind') != ENTITY_TEAM:
                continue
            seed_team_entity_page_sections(page, replace=True)
            repaired += 1
        messages.warning(
            request,
            f'Synced {count} team page(s) and reset section structure on {repaired} page(s). '
            'Custom section edits were replaced with the default template.',
        )
    else:
        messages.success(
            request,
            f'Synced {count} team CMS page(s) from the catalog (existing section edits were kept).',
        )
    return redirect('dashboard:team-pages')


@admin_required
def team_cms_page(request, pk: str):
    from cms.pages.entity_catalog import find_team_catalog_row
    from cms.pages.factory import ensure_team_entity_page

    row = find_team_catalog_row(pk)
    if row is None:
        raise Http404('Team not found in catalog')
    page = ensure_team_entity_page(
        row['id'],
        row['title'],
        slug=row.get('cms_page_slug') or row.get('slug'),
        image_url=row.get('image_url') or '',
        subtitle=row.get('subtitle') or '',
    )
    return redirect('dashboard:entity-page-editor', slug=page.slug)


@admin_required
def popular_teams_manager(request):
    from cms.catalog.popular_teams_api import popular_teams_filter_summary
    from cms.catalog.popular_teams_sync import homepage_teams_section
    from dashboard.cms.popular_teams import team_cards, update_team_cards

    section = homepage_teams_section()
    if section is None:
        messages.error(request, 'Teams section is missing on the homepage. Open Homepage manager to set it up.')
        return redirect('dashboard:homepage')
    cards = team_cards(section)
    if request.method == 'POST':
        return update_team_cards(request, section, cards)
    return render(request, 'dashboard/cms/popular_teams.html', _base_context(
        request, cms_page=section.page, page_section=section, live_cards=cards,
        filter_summary=popular_teams_filter_summary(section.extra or {}),
        api_item_count=sum(card['status'] == 'published' for card in cards),
        countries=sorted({card['country'] for card in cards if card['country']}),
        tournaments=sorted({card['tournament'] for card in cards if card['tournament']}),
        dashboard_today=timezone.localdate(), timezone_label=timezone.get_current_timezone_name(), active='popular-teams', title='Popular teams',
    ))


@admin_required
def popular_tournaments_manager(request):
    from cms.catalog.popular_competitions_order import (
        cms_override_id_for_card,
        popular_competitions_position_key,
    )
    from cms.catalog.popular_competitions_sync import homepage_popular_competitions_section
    from cms.catalog.popular_tournaments_api import build_popular_tournaments_payload
    from cms.section_tabs import section_tab_labels
    from django.urls import reverse

    section = homepage_popular_competitions_section()
    if section is None:
        messages.error(
            request,
            'Popular competitions section is missing on the homepage. Run CMS seed or open Homepage manager.',
        )
        return redirect('dashboard:homepage')
    page = section.page
    payload = build_popular_tournaments_payload(include_hidden=False)
    tabs = payload.get('tabs') or section_tab_labels(section.extra or {}) or ['Trending', 'Sports', 'Concerts']
    grouped = payload.get('items_by_tab')
    if not isinstance(grouped, dict) or not grouped:
        grouped = {}
        for row in payload.get('items') or []:
            tab = str((row.get('extra') or {}).get('tab') or 'Trending')
            grouped.setdefault(tab, []).append(row)

    tab_groups: list[dict] = []
    for tab in tabs:
        cards: list[dict] = []
        for item in grouped.get(tab) or []:
            extra = item.get('extra') or {}
            cards.append(
                {
                    'position_key': popular_competitions_position_key(item),
                    'title': item.get('title') or '',
                    'subtitle': item.get('subtitle') or '',
                    'body': item.get('body') or extra.get('detail') or '',
                    'href': item.get('href') or '',
                    'badge': item.get('badge') or '',
                    'bg_image': (
                        item.get('bg_image')
                        or extra.get('bg_image')
                        or item.get('background_image_url')
                        or ''
                    ),
                    'image_url': item.get('image_url') or '',
                    'entity_type': extra.get('entity_type') or '',
                    'entity_id': extra.get('entity_id') or '',
                    'event_count': item.get('event_count') or extra.get('event_count'),
                    'cms_item_id': cms_override_id_for_card(section, item),
                    'is_hidden': item.get('is_visible') is False,
                }
            )
        tab_groups.append({'tab': tab, 'cards': cards})

    initial_position_keys = [card['position_key'] for group in tab_groups for card in group['cards']]

    section_block = payload.get('section') or {}
    section_extra = section_block.get('extra') or dict(section.extra or {})
    section_style = {
        'heading': section_block.get('heading') or section.heading,
        'subheading': section_block.get('subheading') or section.subheading,
        'body': section_block.get('body') or section.body,
        'bg_image': section_block.get('bg_image') or section_extra.get('bg_image') or '',
        'background_image_url': (
            section_block.get('background_image_url') or section.background_image_url or ''
        ),
        'background_color': (
            str(section_extra.get('background_color') or section_extra.get('section_background') or '')
        ),
        'theme_color': str(section_extra.get('theme_color') or section_extra.get('color') or ''),
    }
    return render(
        request,
        'dashboard/cms/popular_tournaments.html',
        _base_context(
            request,
            cms_page=page,
            page_section=section,
            tab_groups=tab_groups,
            tabs=tabs,
            section_style=section_style,
            save_url=reverse('dashboard:popular-tournaments-save'),
            remove_url=reverse('dashboard:popular-tournaments-remove'),
            add_url=reverse('dashboard:popular-tournaments-add'),
            catalog_picker_kinds=['tournament'],
            initial_position_keys_json=json.dumps(initial_position_keys, separators=(',', ':')),
            active='popular-tournaments',
            title='Popular tournaments',
            dashboard_today=timezone.localdate(),
            card_count=len(initial_position_keys),
            initial_position_keys=initial_position_keys,
        ),
    )


@admin_required
@require_POST
def popular_tournaments_save(request):
    from cms.catalog.popular_competitions_admin import (
        parse_position_key,
        remove_popular_competition_card,
    )
    from cms.catalog.popular_competitions_order import ORDER_EXTRA_KEY
    from cms.catalog.popular_competitions_sync import homepage_popular_competitions_section

    section = homepage_popular_competitions_section()
    if section is None:
        return JsonResponse({'error': 'Popular competitions section not found'}, status=404)
    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    removed = payload.get('removed')
    if isinstance(removed, list):
        for raw_key in removed:
            position_key = str(raw_key).strip()
            if not position_key:
                continue
            try:
                parse_position_key(position_key)
            except ValueError:
                continue
            remove_popular_competition_card(section, position_key)
        section.refresh_from_db(fields=['extra'])

    order = payload.get('order')
    if not isinstance(order, list):
        return JsonResponse({'error': 'order must be a list'}, status=400)
    cleaned = [str(key).strip() for key in order if str(key).strip()]
    extra = dict(section.extra or {})
    extra[ORDER_EXTRA_KEY] = cleaned
    section.extra = extra
    section.save(update_fields=['extra', 'updated_at'])
    _bump_cms_public_cache()
    return JsonResponse({'data': {'detail': 'Changes saved.', 'count': len(cleaned)}})


@admin_required
@require_POST
def popular_tournaments_remove(request):
    from cms.catalog.popular_competitions_admin import (
        parse_position_key,
        remove_popular_competition_card,
    )
    from cms.catalog.popular_competitions_sync import homepage_popular_competitions_section

    section = homepage_popular_competitions_section()
    if section is None:
        return JsonResponse({'error': 'Popular competitions section not found'}, status=404)
    position_key = ''
    if request.content_type and 'application/json' in request.content_type:
        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'error': 'Invalid JSON'}, status=400)
        position_key = str(payload.get('position_key') or '').strip()
    else:
        position_key = str(request.POST.get('position_key') or '').strip()
    if not position_key:
        return JsonResponse({'error': 'position_key is required'}, status=400)
    try:
        parse_position_key(position_key)
    except ValueError:
        return JsonResponse({'error': 'Invalid position_key'}, status=400)
    remove_popular_competition_card(section, position_key)
    _bump_cms_public_cache()
    return JsonResponse({'data': {'detail': 'Card removed.', 'position_key': position_key}})


@admin_required
@require_POST
def popular_tournaments_add(request):
    from cms.catalog.popular_competitions_admin import add_popular_competition_tournaments
    from cms.catalog.popular_competitions_sync import homepage_popular_competitions_section

    section = homepage_popular_competitions_section()
    if section is None:
        messages.error(request, 'Popular competitions section not found.')
        return redirect('dashboard:popular-tournaments')
    page = section.page
    from cms.section_tabs import section_tab_labels

    allowed_tabs = section_tab_labels(section.extra or {}) or ['Trending', 'Sports', 'Concerts']
    tabs = [t for t in request.POST.getlist('tabs') if t in allowed_tabs]
    if not tabs:
        single = (request.POST.get('tab') or '').strip()
        if single in allowed_tabs:
            tabs = [single]
    if not tabs:
        messages.error(request, 'Choose at least one tab (Trending, Sports, or Concerts).')
        return redirect('dashboard:popular-tournaments')

    entities: list[tuple[str, str]] = []
    raw = (request.POST.get('entities') or '').strip()
    if raw:
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            messages.error(request, 'Invalid selection payload.')
            return redirect('dashboard:popular-tournaments')
        for row in payload:
            if not isinstance(row, dict):
                continue
            entity_type = str(row.get('entity_type') or row.get('type') or '').strip()
            entity_id = str(row.get('entity_id') or row.get('id') or '').strip()
            if entity_type and entity_id:
                entities.append((entity_type, entity_id))
    if not entities:
        messages.error(request, 'Select at least one tournament from the catalog.')
        return redirect('dashboard:popular-tournaments')

    created_total, skipped_total = add_popular_competition_tournaments(section, page, tabs, entities)
    _bump_cms_public_cache()
    tab_label = ', '.join(tabs)
    if created_total:
        messages.success(request, f'Added {created_total} tournament card(s) to {tab_label}.')
    if skipped_total:
        messages.info(request, f'{skipped_total} tournament(s) were already on the selected tab(s).')
    return redirect('dashboard:popular-tournaments')


@admin_only_required
def cms_api_index(request):
    from django.urls import reverse

    def url(name: str, **kwargs: str) -> str:
        return reverse(name, kwargs=kwargs or None)

    rows = [
        {'api': '/api/cms/locales/', 'editor_label': 'Site locales (languages)', 'editor_url': url('dashboard:site-locales')},
        {'api': '/api/cms/navigation/', 'editor_label': 'Topbar & navigation', 'editor_url': url('dashboard:topbar')},
        {'api': '/api/cms/footer/', 'editor_label': 'Footer', 'editor_url': url('dashboard:footer')},
        {'api': '/api/cms/homepage/', 'editor_label': 'Homepage', 'editor_url': url('dashboard:homepage')},
        {
            'api': '/api/cms/popular-tournaments/',
            'editor_label': 'Popular tournaments (curated cards)',
            'editor_url': url('dashboard:popular-tournaments'),
        },
        {
            'api': '/api/cms/popular-teams/',
            'editor_label': 'Popular teams (curated club cards)',
            'editor_url': url('dashboard:popular-teams'),
        },
        {'api': '/api/cms/football-tickets/', 'editor_label': 'Football tickets hub', 'editor_url': url('dashboard:football-tickets')},
        {'api': '/api/cms/music-show-tickets/', 'editor_label': 'Music & show hub', 'editor_url': url('dashboard:music-show-tickets')},
        {'api': '/api/cms/sports-tickets/', 'editor_label': 'Sports tickets hub', 'editor_url': url('dashboard:sports-tickets')},
        {'api': '/api/cms/more-tickets/', 'editor_label': 'More tickets hub', 'editor_url': url('dashboard:more-tickets')},
        {
            'api': '/api/cms/teams/',
            'editor_label': 'Browse all teams (/teams)',
            'editor_url': url('dashboard:football-teams'),
        },
        {
            'api': '/api/cms/football-teams/<slug>/',
            'editor_label': 'Team pages (e.g. arsenal-tickets)',
            'editor_url': url('dashboard:team-pages'),
        },
        {
            'api': '/api/cms/tournaments/',
            'editor_label': 'Football tournaments (/football-tournaments)',
            'editor_url': url('dashboard:football-tournaments'),
        },
        {
            'api': '/api/cms/football-tournaments/<slug>/',
            'editor_label': 'Tournament pages',
            'editor_url': url('dashboard:tournament-pages'),
        },
        {'api': '/api/cms/artists/', 'editor_label': 'Artists directory', 'editor_url': url('dashboard:artists-directory')},
        {'api': '/api/cms/venues/', 'editor_label': 'Venues directory', 'editor_url': url('dashboard:venues-page')},
        {'api': '/api/cms/cities/', 'editor_label': 'Cities directory', 'editor_url': url('dashboard:cities-page')},
        {'api': '/api/cms/countries/', 'editor_label': 'Countries directory', 'editor_url': url('dashboard:countries-page')},
        {
            'api': '/api/cms/artists/<slug>/',
            'editor_label': 'Artist entity pages',
            'editor_url': url('dashboard:entity-pages') + '?kind=artist',
        },
        {'api': '/api/cms/events/<slug>/', 'editor_label': 'Event pages', 'editor_url': url('dashboard:event-pages')},
        {'api': '/api/cms/my-account/', 'editor_label': 'My Account — authenticated profile, order counts and CMS copy', 'editor_url': url('dashboard:company-page-editor', slug='my-account')},
        {'api': '/api/cms/my-account/orders/', 'editor_label': 'Customer orders — Bearer token; status, q, date_from, date_to, page, per_page', 'editor_url': url('dashboard:company-page-editor', slug='my-account')},
        {'api': '/api/cms/my-account/profile/', 'editor_label': 'GET profile; PATCH first_name, last_name, mobile, dialing_code, newsletter. Email is read-only.', 'editor_url': url('dashboard:company-page-editor', slug='my-account')},
        {'api': '/api/cms/my-account/orders/<booking_no>/', 'editor_label': 'GET authenticated customer order detail and ticket delivery.', 'editor_url': url('dashboard:company-page-editor', slug='my-account')},
        {'api': '/api/cms/my-account/password/', 'editor_label': 'POST current_password, password, confirm_password; returns replacement session tokens.', 'editor_url': url('dashboard:company-page-editor', slug='my-account')},
        {'api': '/api/cms/my-account/payment-methods/', 'editor_label': 'GET capability and payment methods. Saved cards are currently unsupported.', 'editor_url': url('dashboard:company-page-editor', slug='my-account')},
        {'api': '/api/cms/auth/', 'editor_label': 'Login & signup modals', 'editor_url': url('dashboard:auth')},
        {
            'api': '/api/cms/request-ticket/',
            'editor_label': 'Request ticket page',
            'editor_url': url('dashboard:request-ticket'),
        },
        {
            'api': '/api/cms/pages/<slug>/',
            'editor_label': 'Generic page alias — use hub or entity editors above',
            'editor_url': url('dashboard:cms-api-map'),
        },
    ]
    from dashboard.api_map import api_rows, GROUPS
    rows = api_rows(rows)
    return render(
        request,
        'dashboard/cms/cms_api_index.html',
        _base_context(request, rows=rows, api_groups=GROUPS, active='cms-api-map', title='CMS API map'),
    )


@admin_required
def event_cms_pages(request):
    from api.models import Event
    from cms.pages.event_slug import event_page_slug, event_public_href
    from cms.pages.kinds import ENTITY_EVENT

    queryset = Event.objects.order_by('-match_date', 'match_name')
    search = (request.GET.get('q') or '').strip()
    if search:
        queryset = queryset.filter(match_name__icontains=search)
    page_obj = paginate(request, queryset, per_page=50)

    cms_by_event: dict[str, SitePage] = {}
    for cms_page in SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL):
        extra = cms_page.extra or {}
        if extra.get('entity_kind') != ENTITY_EVENT:
            continue
        event_id = str(extra.get('catalog_id') or extra.get('event_id') or '').strip()
        if event_id:
            cms_by_event[event_id] = cms_page

    rows = []
    for event in page_obj.object_list:
        cms_page = cms_by_event.get(event.event_id)
        slug = event_page_slug(event)
        rows.append(
            {
                'event': event,
                'slug': slug,
                'href': event_public_href(event, slug),
                'cms_page': cms_page,
            }
        )

    return render(
        request,
        'dashboard/cms/event_pages.html',
        _base_context(
            request,
            rows=rows,
            page_obj=page_obj,
            search=search,
            querystring=querystring(request),
            active='event-pages',
            title='Event pages',
        ),
    )


@admin_required
@require_POST
def sync_event_cms_pages(request):
    from cms.pages.factory import sync_all_event_entity_pages

    count = sync_all_event_entity_pages()
    messages.success(request, f'Synced {count} event CMS page(s) from the catalog.')
    return redirect('dashboard:event-pages')


@admin_required
def event_cms_page(request, pk: str):
    from api.models import Event
    from cms.pages.factory import ensure_event_entity_page

    event = get_object_or_404(Event, pk=pk)
    page = ensure_event_entity_page(event)
    return redirect('dashboard:entity-page-editor', slug=page.slug)


@admin_required
def page_settings(request, page_type: str):
    page = _page(page_type)
    if page_type == SitePage.TYPE_HOMEPAGE:
        from dashboard.cms.seo_views import homepage_seo_settings

        return homepage_seo_settings(request, page)
    if page_type == SitePage.TYPE_FOOTER:
        form_class = FooterSitePageForm
    elif page_type == SitePage.TYPE_REQUEST_TICKET:
        form_class = RequestTicketSitePageForm
    else:
        form_class = SitePageForm
    form = bind_cms_form(request, form_class, instance=page)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Page settings saved. Public API slug is now live.')
        hub = _cms_hub(page_type)
        return redirect(hub['redirect'])
    hub = _cms_hub(page_type)
    extra_context = {
        'form': form,
        'cms_page': page,
        'title': f'Edit {page.title} settings',
        'cancel_url': hub['url'],
        'active': hub['active'],
    }
    template = 'dashboard/form.html'
    if page.page_type == SitePage.TYPE_TOPBAR:
        template = 'dashboard/cms/topbar_form.html'
        extra_context.update(_topbar_live_preview_context(page))
        extra_context['workspace'] = True
    return render(
        request,
        template,
        _base_context(request, **extra_context),
    )


def _menu_edit(request, page_type: str, pk=None):
    hub = _cms_hub(page_type)
    page = _page(page_type)
    menu = get_object_or_404(NavMenu, pk=pk, page=page) if pk else None
    form = NavMenuForm(request.POST or None, instance=menu, page=page)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Menu saved.')
        return redirect(hub['redirect'])
    extra_context = {
        'form': form,
        'cms_page': page,
        'nav_menu': menu,
        'title': 'Edit menu' if menu else 'Add menu',
        'cancel_url': hub['url'],
        'active': hub['active'],
    }
    template = 'dashboard/form.html'
    if page_type == SitePage.TYPE_TOPBAR:
        template = 'dashboard/cms/topbar_form.html'
        extra_context.update(_topbar_live_preview_context(page))
        extra_context['workspace'] = True
    return render(
        request,
        template,
        _base_context(request, **extra_context),
    )


@admin_required
def menu_edit(request, pk=None):
    return _menu_edit(request, SitePage.TYPE_TOPBAR, pk)


@admin_required
def footer_menu_edit(request, pk=None):
    return _menu_edit(request, SitePage.TYPE_FOOTER, pk)


def _menu_delete(request, page_type: str, pk):
    hub = _cms_hub(page_type)
    page = _page(page_type)
    menu = get_object_or_404(NavMenu, pk=pk, page=page)
    if request.method == 'POST':
        menu.delete()
        messages.success(request, 'Menu deleted.')
        return redirect(hub['redirect'])
    return render(
        request,
        'dashboard/cms/confirm_delete.html',
        _base_context(
            request,
            cms_page=page,
            object_label=menu.label,
            cancel_url=hub['url'],
            active=hub['active'],
        ),
    )


@admin_required
def menu_delete(request, pk):
    return _menu_delete(request, SitePage.TYPE_TOPBAR, pk)


@admin_required
def footer_menu_delete(request, pk):
    return _menu_delete(request, SitePage.TYPE_FOOTER, pk)


def _menu_move(request, page_type: str, pk):
    hub = _cms_hub(page_type)
    page = _page(page_type)
    menu = get_object_or_404(NavMenu, pk=pk, page=page)
    return _move(request, menu, hub['url'])


@admin_required
@require_POST
def menu_move(request, pk):
    return _menu_move(request, SitePage.TYPE_TOPBAR, pk)


@admin_required
@require_POST
def footer_menu_move(request, pk):
    return _menu_move(request, SitePage.TYPE_FOOTER, pk)


def _nav_item_edit(request, page_type: str, pk=None):
    hub = _cms_hub(page_type)
    page = _page(page_type)
    item = get_object_or_404(NavItem, pk=pk, menu__page=page) if pk else None
    menu_id = request.GET.get('menu') or (item.menu_id if item else None)
    menu = get_object_or_404(NavMenu, pk=menu_id, page=page)
    initial = {}
    parent_id = request.GET.get('parent')
    if parent_id and not item:
        initial['parent'] = parent_id
    form_class = UtilityNavItemForm if page_type == SitePage.TYPE_TOPBAR and menu.key == 'utility' else NavItemForm
    form = bind_cms_form(request, form_class, instance=item, menu=menu, initial=initial)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Nav item saved.')
        return redirect(hub['redirect'])
    extra_context = {
        'form': form,
        'cms_page': page,
        'nav_menu': menu,
        'nav_item': item,
        'title': 'Edit nav item' if item else f'Add item · {menu.label}',
        'cancel_url': hub['url'],
        'active': hub['active'],
    }
    template = 'dashboard/form.html'
    if page_type == SitePage.TYPE_TOPBAR:
        template = 'dashboard/cms/topbar_form.html'
        extra_context.update(_topbar_live_preview_context(page))
        extra_context['workspace'] = True
        if item:
            extra_context['highlight_nav_slug'] = item.slug
    return render(
        request,
        template,
        _base_context(request, **extra_context),
    )


@admin_required
def nav_item_edit(request, pk=None):
    return _nav_item_edit(request, SitePage.TYPE_TOPBAR, pk)


@admin_required
def footer_nav_item_edit(request, pk=None):
    return _nav_item_edit(request, SitePage.TYPE_FOOTER, pk)


def _nav_item_delete(request, page_type: str, pk):
    hub = _cms_hub(page_type)
    page = _page(page_type)
    item = get_object_or_404(NavItem, pk=pk, menu__page=page)
    if request.method == 'POST':
        item.delete()
        messages.success(request, 'Nav item deleted.')
        return redirect(hub['redirect'])
    return render(
        request,
        'dashboard/cms/confirm_delete.html',
        _base_context(
            request,
            cms_page=page,
            object_label=item.label,
            cancel_url=hub['url'],
            active=hub['active'],
        ),
    )


@admin_required
def nav_item_delete(request, pk):
    return _nav_item_delete(request, SitePage.TYPE_TOPBAR, pk)


@admin_required
def footer_nav_item_delete(request, pk):
    return _nav_item_delete(request, SitePage.TYPE_FOOTER, pk)


def _nav_item_move(request, page_type: str, pk):
    hub = _cms_hub(page_type)
    page = _page(page_type)
    item = get_object_or_404(NavItem, pk=pk, menu__page=page)
    return _move(request, item, hub['url'])


@admin_required
@require_POST
def nav_item_move(request, pk):
    return _nav_item_move(request, SitePage.TYPE_TOPBAR, pk)


@admin_required
@require_POST
def nav_item_visibility(request, pk):
    page = _page(SitePage.TYPE_TOPBAR)
    item = get_object_or_404(NavItem, pk=pk, menu__page=page)
    item.is_visible = request.POST.get('visible') == '1'
    item.save(update_fields=['is_visible', 'updated_at'])
    messages.success(request, f'{item.label} is now {"visible" if item.is_visible else "hidden"}.')
    return redirect('dashboard:topbar')


def _nav_reorder_wants_json(request) -> bool:
    accept = (request.headers.get('Accept') or '').lower()
    if 'application/json' in accept:
        return True
    if (request.headers.get('Content-Type') or '').startswith('application/json'):
        return True
    return request.POST.get('ajax') == '1'


@admin_required
@require_POST
def nav_item_reorder(request):
    """Reorder CMS nav siblings (drag-and-drop). JSON body: {parent_id: int|null, order: [pk, ...]}."""
    page = _page(SitePage.TYPE_TOPBAR)
    primary_menu = page.menus.filter(key='primary').first()
    if not primary_menu:
        return JsonResponse({'ok': False, 'error': 'Primary menu missing.'}, status=400)

    if (request.headers.get('Content-Type') or '').startswith('application/json'):
        try:
            payload = json.loads(request.body.decode() or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'ok': False, 'error': 'Invalid JSON.'}, status=400)
        parent_raw = payload.get('parent_id')
        menu_raw = payload.get('menu_id')
        order_raw = payload.get('order') or []
    else:
        parent_raw = request.POST.get('parent_id')
        menu_raw = request.POST.get('menu_id')
        order_raw = request.POST.getlist('order')

    parent_id = None
    if parent_raw not in (None, '', 'null', 'None'):
        try:
            parent_id = int(parent_raw)
        except (TypeError, ValueError):
            return JsonResponse({'ok': False, 'error': 'Invalid parent.'}, status=400)

    try:
        ordered_pks = [int(value) for value in order_raw]
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'error': 'Invalid order list.'}, status=400)

    menu_id = None
    if menu_raw not in (None, '', 'null', 'None'):
        try:
            menu_id = int(menu_raw)
        except (TypeError, ValueError):
            return JsonResponse({'ok': False, 'error': 'Invalid menu.'}, status=400)

    if parent_id:
        parent = get_object_or_404(NavItem, pk=parent_id, menu__page=page)
        queryset = parent.children.all()
    elif menu_id:
        menu = get_object_or_404(NavMenu, pk=menu_id, page=page)
        queryset = NavItem.objects.filter(menu=menu, parent__isnull=True)
    else:
        queryset = NavItem.objects.filter(menu=primary_menu, parent__isnull=True)

    if len(ordered_pks) != len(set(ordered_pks)) or not apply_sort_order(queryset, ordered_pks):
        return JsonResponse({'ok': False, 'error': 'Order must include every sibling exactly once.'}, status=400)

    from cms.public_cache import bump_public_cache
    bump_public_cache()
    if _nav_reorder_wants_json(request):
        return JsonResponse({'ok': True})
    messages.success(request, 'Navigation order updated.')
    return redirect('dashboard:topbar')


def _persist_nav_extra(nav_item: NavItem, extra: dict) -> None:
    nav_item.extra = extra
    nav_item.save(update_fields=['extra', 'updated_at'])
    invalidate_catalog_order_panel_cache(nav_item.pk)


def _tournament_cascade_root(page: SitePage, pk: int) -> NavItem:
    item = get_object_or_404(NavItem, pk=pk, menu__page=page, parent__isnull=True)
    mega = effective_nav_extra(item).get('mega')
    if mega not in ('tournament_cascade', 'football_cascade'):
        raise ValueError('not a tournament mega root')
    return item


@admin_required
@require_POST
def nav_sync_music_performers(request, pk):
    page = _page(SitePage.TYPE_TOPBAR)
    category = get_object_or_404(NavItem, pk=pk, menu__page=page)
    if (category.extra or {}).get('nav_role') != 'music_category':
        messages.error(request, 'Import only applies to a music category row (e.g. Concert).')
        return redirect('dashboard:topbar')

    music_root = category.parent
    if music_root is None or effective_nav_extra(music_root).get('mega') != 'music_category_cascade':
        messages.error(request, 'This item is not under Music & Show Tickets.')
        return redirect('dashboard:topbar')

    root_extra = effective_nav_extra(music_root)
    scoped = _music_category_event_filter(
        _category_filter_from_extra(root_extra),
        category.label,
        dict(category.extra or {}),
    )
    prefix = (root_extra.get('href_prefix') or music_root.href or '/music-tickets').rstrip('/')
    cat_slug = category.slug or 'category'
    assigned = {
        ((child.extra or {}).get('catalog_performer_id') or '').strip()
        for child in category.children.all()
    }
    created = 0
    for performer_id, name, performer_slug in catalog_performers_for_music_category(scoped):
        if performer_id in assigned:
            continue
        slug = unique_slug(NavItem.objects.filter(menu=category.menu), f'{cat_slug}-{performer_slug}')
        NavItem.objects.create(
            menu=category.menu,
            parent=category,
            label=f'{name} Tickets' if name and not name.endswith(' Tickets') else name,
            slug=slug,
            href=f'{prefix}/{cat_slug}/{performer_slug}',
            sort_order=next_sort_order(category.children.all()),
            is_visible=True,
            extra={'nav_role': 'music_performer', 'catalog_performer_id': performer_id},
        )
        assigned.add(performer_id)
        created += 1
    messages.success(request, f'Imported {created} performer row{"s" if created != 1 else ""} from catalog.')
    return redirect('dashboard:topbar')


@admin_required
@require_POST
def nav_sync_music_categories(request, pk):
    page = _page(SitePage.TYPE_TOPBAR)
    nav_root = get_object_or_404(NavItem, pk=pk, menu__page=page, parent__isnull=True)
    if effective_nav_extra(nav_root).get('mega') != 'music_category_cascade':
        messages.error(request, 'Import only applies to Music & Show Tickets.')
        return redirect('dashboard:topbar')

    extra = effective_nav_extra(nav_root)
    base_filter = _category_filter_from_extra(extra)
    prefix = (extra.get('href_prefix') or nav_root.href or '/music-tickets').rstrip('/')
    assigned = {
        ((child.extra or {}).get('catalog_category') or child.label).strip().lower()
        for child in nav_root.children.all()
    }
    created = 0
    for cat_slug, label in discover_music_category_labels(base_filter):
        if label.lower() in assigned:
            continue
        slug = unique_slug(
            NavItem.objects.filter(menu=nav_root.menu),
            f'music-{cat_slug}',
        )
        NavItem.objects.create(
            menu=nav_root.menu,
            parent=nav_root,
            label=label,
            slug=slug,
            href=f'{prefix}/{cat_slug}',
            sort_order=next_sort_order(nav_root.children.all()),
            is_visible=True,
            extra={'nav_role': 'music_category', 'catalog_category': label},
        )
        assigned.add(label.lower())
        created += 1
    messages.success(request, f'Imported {created} categor{"y" if created == 1 else "ies"} from catalog.')
    return redirect('dashboard:topbar')


@admin_required
@require_POST
def nav_catalog_tournaments(request, pk):
    page = _page(SitePage.TYPE_TOPBAR)
    try:
        nav_item = _tournament_cascade_root(page, pk)
    except ValueError:
        messages.error(request, 'Tournament ordering applies only to catalog mega menu roots.')
        return redirect('dashboard:topbar')

    stored = dict(nav_item.extra or {})
    merged = effective_nav_extra(nav_item)
    tournaments = discover_tournaments(category_filter_from_extra(merged))
    action = (request.POST.get('action') or '').strip()
    json_body: dict = {}
    if not action and (request.headers.get('Content-Type') or '').startswith('application/json'):
        try:
            json_body = json.loads(request.body.decode() or '{}')
        except json.JSONDecodeError:
            json_body = {}
        action = (json_body.get('action') or 'reorder').strip()

    if action == 'set_sort':
        mode = (request.POST.get('catalog_tournament_sort') or '').strip()
        if mode not in {choice[0] for choice in SORT_CHOICES}:
            messages.error(request, 'Unknown sort mode.')
        else:
            updated = apply_sort_mode(stored, mode, tournaments)
            _persist_nav_extra(nav_item, updated)
            messages.success(request, 'Tournament sort mode updated.')
    elif action == 'move':
        tournament_id = (request.POST.get('tournament_id') or '').strip()
        direction = (request.POST.get('direction') or '').strip()
        if not tournament_id:
            messages.error(request, 'Missing tournament.')
        else:
            updated = move_tournament(stored, tournament_id, direction, tournaments)
            _persist_nav_extra(nav_item, updated)
            messages.success(request, 'Tournament order updated.')
    elif action == 'toggle_hidden':
        tournament_id = (request.POST.get('tournament_id') or json_body.get('tournament_id') or '').strip()
        if not tournament_id:
            messages.error(request, 'Missing tournament.')
        else:
            updated = toggle_tournament_hidden(stored, tournament_id)
            _persist_nav_extra(nav_item, updated)
            if _nav_reorder_wants_json(request):
                return JsonResponse({'ok': True})
            messages.success(request, 'Tournament visibility updated.')
    elif action == 'reset':
        updated = reset_tournament_order(stored)
        _persist_nav_extra(nav_item, updated)
        messages.success(request, 'Tournament order reset to popularity.')
    elif action == 'reorder':
        if json_body:
            order = json_body.get('order') or []
        else:
            order = request.POST.getlist('tournament_id')
        updated = reorder_tournaments(stored, [str(value) for value in order], tournaments)
        _persist_nav_extra(nav_item, updated)
        if _nav_reorder_wants_json(request):
            return JsonResponse({'ok': True})
        messages.success(request, 'Tournament order updated.')
    elif action == 'add_tournament':
        tournament_id = (request.POST.get('tournament_id') or '').strip()
        if not tournament_id:
            messages.error(request, 'Missing tournament.')
        else:
            scoped = _nav_scope_tournaments_for_root(nav_item, merged)
            if not scoped.filter(tournament_id=tournament_id).exists():
                messages.error(request, 'Tournament not found for this menu scope.')
            else:
                updated = ensure_tournament_visible(stored, tournament_id, tournaments)
                _persist_nav_extra(nav_item, updated)
                messages.success(request, 'Tournament added to the menu.')
    else:
        messages.error(request, 'Unknown action.')

    return redirect('dashboard:topbar')


def _nav_scope_tournaments_for_root(nav_item: NavItem, merged_extra: dict):
    from api.models import Tournament

    category_filter = category_filter_from_extra(merged_extra)
    qs = Tournament.objects.all()
    if category_filter is not None:
        qs = qs.filter(category_filter)
    return qs


@admin_required
def nav_catalog_picker_search(request, pk):
    page = _page(SitePage.TYPE_TOPBAR)
    nav_item = get_object_or_404(NavItem, pk=pk, menu__page=page)
    kinds = nav_catalog_picker_kinds(nav_item)
    kind = (request.GET.get('kind') or '').strip()
    if kind not in kinds:
        kind = kinds[0] if kinds else ''
    query = (request.GET.get('q') or '').strip()
    if not kind:
        return JsonResponse({'kinds': [], 'results': []})
    results = attach_picker_bg(search_nav_catalog(nav_item, kind, query))
    return JsonResponse({'kinds': kinds, 'kind': kind, 'results': results})


@admin_required
@require_POST
def nav_catalog_picker_add(request, pk):
    page = _page(SitePage.TYPE_TOPBAR)
    nav_item = get_object_or_404(NavItem, pk=pk, menu__page=page)
    root = nav_item
    while root.parent_id:
        root = root.parent
    mega = effective_nav_extra(root).get('mega')

    entities_raw = request.POST.get('entities') or '[]'
    try:
        entities = json.loads(entities_raw)
    except json.JSONDecodeError:
        messages.error(request, 'Invalid selection.')
        return redirect('dashboard:topbar')

    if mega in ('tournament_cascade', 'football_cascade') and nav_item.pk == root.pk:
        stored = dict(nav_item.extra or {})
        merged = effective_nav_extra(nav_item)
        tournaments = discover_tournaments(category_filter_from_extra(merged))
        added = 0
        for row in entities:
            if (row.get('entity_type') or '').strip() != 'tournament':
                continue
            tid = (row.get('entity_id') or '').strip()
            if not tid:
                continue
            if not _nav_scope_tournaments_for_root(nav_item, merged).filter(tournament_id=tid).exists():
                continue
            stored = ensure_tournament_visible(stored, tid, tournaments)
            added += 1
        if added:
            _persist_nav_extra(nav_item, stored)
            messages.success(request, f'Added {added} tournament{"s" if added != 1 else ""} to the menu.')
        else:
            messages.warning(request, 'No tournaments were added.')
        return redirect('dashboard:topbar')

    menu = nav_item.menu
    created = 0
    for row in entities:
        entity_type = (row.get('entity_type') or '').strip()
        entity_id = (row.get('entity_id') or '').strip()
        if not entity_type or not entity_id:
            continue
        payload = _nav_catalog_row_for_entity(nav_item, entity_type, entity_id)
        if not payload:
            continue
        slug = unique_slug(NavItem.objects.filter(menu=menu), payload.get('slug') or entity_id)
        NavItem.objects.create(
            menu=menu,
            parent=nav_item,
            label=payload['label'],
            slug=slug,
            href=payload['href'],
            sort_order=next_sort_order(nav_item.children.all()),
            is_visible=True,
            extra=payload.get('extra') or {},
        )
        created += 1
    if created:
        messages.success(request, f'Added {created} link{"s" if created != 1 else ""}.')
    else:
        messages.warning(request, 'Nothing was added — check catalog scope.')
    return redirect('dashboard:topbar')


def _nav_catalog_row_for_entity(nav_item: NavItem, entity_type: str, entity_id: str) -> dict | None:
    from api.models import Event, Tournament
    from cms.pages.entity_storefront_href import resolve_tournament_storefront_href
    from cms.pages.event_slug import event_page_slug, event_public_href

    entity_type = entity_type.strip()
    entity_id = entity_id.strip()
    if entity_type == 'category':
        from api.models import Category
        category = Category.objects.filter(pk=entity_id).first()
        if not category:
            return None
        from cms.catalog.picker import category_storefront_href
        return {'label': category.name, 'href': category_storefront_href(category), 'extra': {'entity_type': 'category', 'entity_id': str(category.pk)}}
    if entity_type == 'tournament':
        tournament = Tournament.objects.filter(tournament_id=entity_id).first()
        if not tournament:
            return None
        name = tournament.tournament_name or tournament.tournament_id
        href = resolve_tournament_storefront_href(tournament)
        return {
            'label': name if name.endswith(' Tickets') else f'{name} Tickets',
            'slug': href.strip('/').split('/')[-1] or tournament.tournament_id,
            'href': href,
            'extra': {'source': 'cms', 'catalog_tournament_id': tournament.tournament_id},
        }
    if entity_type == 'event':
        event = _nav_scope_events_for_item(nav_item).filter(event_id=entity_id).first()
        if event is None:
            event = Event.objects.filter(event_id=entity_id).first()
        if not event:
            return None
        slug = event_page_slug(event)
        return {
            'label': event.match_name or event.event_id,
            'slug': slug,
            'href': event_public_href(event, slug),
            'extra': {'source': 'cms', 'catalog_event_id': event.event_id},
        }
    if entity_type == 'performer':
        from api.models import Performer
        from cms.pages.catalogs.music import _performer_slug

        performer = Performer.objects.filter(performer_id=entity_id).first()
        if not performer:
            return None
        slug = _performer_slug(performer)
        name = performer.name or performer.performer_id
        return {
            'label': f'{name} Tickets' if name and not name.endswith(' Tickets') else name,
            'slug': slug,
            'href': f'/{slug}',
            'extra': {'nav_role': 'music_performer', 'catalog_performer_id': performer.performer_id},
        }
    if entity_type == 'team':
        from django.db.models import Q

        event = _nav_scope_events_for_item(nav_item).filter(
            Q(team_id_a=entity_id) | Q(team_id_b=entity_id)
        ).first()
        if not event:
            return None
        from django.utils.text import slugify

        name = event.team_name_a if event.team_id_a == entity_id else event.team_name_b
        slug = slugify(name) or entity_id
        from cms.pages.entity_storefront_href import resolve_team_storefront_href
        return {
            'label': name or entity_id,
            'slug': slug,
            'href': resolve_team_storefront_href(team_id=entity_id, team_name=name),
            'extra': {'source': 'cms', 'catalog_team_id': entity_id},
        }
    return None


def _nav_root_for_item(nav_item: NavItem) -> NavItem:
    current = nav_item
    while current.parent_id:
        current = current.parent
    return current


def _nav_scope_events_for_item(nav_item: NavItem):
    from cms.catalog.picker import _nav_scope_events

    return _nav_scope_events(nav_item)


@admin_required
@require_POST
def footer_nav_item_move(request, pk):
    return _nav_item_move(request, SitePage.TYPE_FOOTER, pk)


VENUE_MAP_SOURCE_LABELS = {
    'cms_override': 'Custom upload (overrides SeatsBrokers)',
    'venue': 'SeatsBrokers map',
    'cms': 'Imported CMS copy',
    'none': 'No verified map: the page shows "Seating plan coming soon"',
}


def _venue_for_seating_section(section: PageSection | None):
    """The catalog venue of a venue page's `seating-map` section, or None for any other section."""
    from api.models import Venue

    extra = (section.page.extra or {}) if section else {}
    if not section or section.key != 'seating-map' or extra.get('entity_kind') != 'venue':
        return None, ''
    venue_id = str(extra.get('catalog_id') or '')
    return Venue.objects.filter(pk=venue_id).first(), venue_id


def _venue_map_panel(section: PageSection | None) -> dict | None:
    """What the storefront shows for a venue's seating map, for the section editor's map panel."""
    from cms.venue_seat_map import build_seat_map

    venue, venue_id = _venue_for_seating_section(section)
    if not venue_id:
        return None
    seat_map = build_seat_map(venue, section)
    return {
        'venue_id': venue_id,
        'venue': venue,
        'svg_url': seat_map['svg_url'],
        'source': seat_map['source'],
        'source_label': VENUE_MAP_SOURCE_LABELS[seat_map['source']],
        'coloured_blocks': len(seat_map['blocks']),
        'categories': len(seat_map['categories']),
        'synced_at': venue.synced_at if venue else None,
    }


@admin_required
@require_POST
def venue_map_sync(request, pk):
    """Re-sync this venue's map, blocks and seat categories from SeatsBrokers."""
    from api.services.seatsbrokers import SeatsBrokersError
    from api.services.sync import sync_venue

    section = get_object_or_404(PageSection.objects.select_related('page'), pk=pk)
    _, venue_id = _venue_for_seating_section(section)
    if not venue_id:
        messages.error(request, 'This section is not a venue seating map.')
        return _redirect_section_edit(section, 'display')
    try:
        venue = sync_venue(venue_id)
    except SeatsBrokersError as exc:
        messages.error(request, f'SeatsBrokers sync failed: {exc}')
        return _redirect_section_edit(section, 'display')
    if venue is None:
        messages.warning(
            request,
            f'SeatsBrokers has no venue with id {venue_id} yet. Ask SeatsBrokers to add the map to this '
            'venue (same id), then sync again.',
        )
        return _redirect_section_edit(section, 'display')
    _bump_cms_public_cache()
    panel = _venue_map_panel(section)
    if panel['source'] == 'venue':
        messages.success(request, f'Synced from SeatsBrokers: map with {panel["coloured_blocks"]} coloured blocks.')
    elif panel['source'] == 'cms_override':
        messages.success(
            request,
            'Synced from SeatsBrokers. Your custom upload still overrides it; clear the image URL and save to use '
            'the SeatsBrokers map.',
        )
    else:
        messages.warning(
            request,
            'Synced, but SeatsBrokers still has no map of its own for this venue (missing, or a placeholder shared '
            'with other venues).',
        )
    return _redirect_section_edit(section, 'display')


@admin_required
@require_POST
def live_table_prices(request):
    """POST {"rows": [[header…], [cells…], …]} → which rows get a live catalogue price on the site
    (cms/dynamic_pricing.py), so the table editor can show it while the admin types."""
    from cms.dynamic_pricing import describe_live_table

    try:
        rows = json.loads(request.body or b'{}').get('rows') or []
    except (ValueError, AttributeError):
        return JsonResponse({'error': 'Invalid table.'}, status=400)
    if not isinstance(rows, list) or len(rows) > 200:
        return JsonResponse({'error': 'Invalid table.'}, status=400)
    return JsonResponse(describe_live_table(rows))


@admin_required
def section_edit(request, pk=None):
    if pk:
        section = get_object_or_404(PageSection.objects.select_related('page'), pk=pk)
        page = section.page
    else:
        hub = request.GET.get('hub') or request.POST.get('hub')
        if hub:
            page = get_object_or_404(
                SitePage,
                slug=hub,
                page_type__in=(
                    SitePage.TYPE_SECTION_LIBRARY,
                    SitePage.TYPE_CONTENT,
                    SitePage.TYPE_FOOTER,
                    SitePage.TYPE_AUTH,
                    SitePage.TYPE_CATEGORY_HUB,
                    SitePage.TYPE_DIRECTORY,
                    SitePage.TYPE_ENTITY_DETAIL,
                    SitePage.TYPE_REQUEST_TICKET,
                ),
            )
        else:
            page = _page(SitePage.TYPE_HOMEPAGE)
        section = None
    if section is None and request.method == 'GET' and request.GET.get('blank') != '1':
        return redirect('dashboard:section-library-picker', page_pk=page.pk)
    form = bind_cms_form(request, PageSectionForm, instance=section, page=page)
    if request.method == 'POST' and form.is_valid():
        saved = form.save()
        _bump_cms_public_cache()
        messages.success(request, 'Section saved.')
        if page.page_type in SECTION_MANAGED_PAGE_TYPES:
            tab = _normalize_section_edit_tab(request.POST.get('edit_tab'), default='content')
            return _redirect_section_edit(saved, tab)
        return _section_admin_redirect(page, request=request)
    if request.method == 'POST' and not form.is_valid():
        messages.error(request, 'Could not save — fix the errors below and try again.')

    template = 'dashboard/cms/section_form.html'
    extra_context: dict = {}
    if page.page_type in SECTION_MANAGED_PAGE_TYPES:
        template = 'dashboard/cms/homepage_section_edit.html'
        extra_context = _homepage_style_section_edit_context(page, section, form, request)
        extra_context['initial_edit_tab'] = _normalize_section_edit_tab(
            request.GET.get('edit_tab') or request.POST.get('edit_tab'),
            default='content',
        )
        extra_context['venue_map'] = _venue_map_panel(section)

    return render(
        request,
        template,
        _base_context(
            request,
            form=form,
            cms_page=page,
            page_section=section,
            title=(
                'Edit hero'
                if section and section_is_hero_role(section.key, page, section)
                else (f'Edit · {section.heading or section.key}' if section else 'Add section')
            ),
            cancel_url=_section_admin_url(page, request=request),
            active=_section_admin_active(page, request),
            **extra_context,
        ),
    )


@admin_required
def section_delete(request, pk):
    section = get_object_or_404(PageSection.objects.select_related('page'), pk=pk)
    page = section.page
    if request.method == 'POST':
        deleted = set((page.extra or {}).get('deleted_section_keys') or [])
        deleted.add(section.key)
        page.extra = {**(page.extra or {}), 'deleted_section_keys': sorted(deleted)}
        page.save(update_fields=['extra', 'updated_at'])
        section.delete()
        _bump_cms_public_cache()
        messages.success(request, 'Section deleted.')
        return _section_admin_redirect(page, request=request)
    return render(
        request,
        'dashboard/cms/confirm_delete.html',
        _base_context(
            request,
            cms_page=page,
            object_label=section.heading or section.key,
            cancel_url=_section_admin_url(page, request=request),
            active=_section_admin_active(page, request),
        ),
    )


@admin_required
@require_POST
def section_move(request, pk):
    section = get_object_or_404(PageSection.objects.select_related('page'), pk=pk)
    return _move(request, section, _section_admin_url(section.page))


@admin_required
@require_POST
def section_catalog_picker_add(request, pk):
    section = get_object_or_404(PageSection.objects.select_related('page'), pk=pk)
    page = section.page
    if not _section_items_from_catalog(section, page) and request.POST.get('action') != 'delete':
        messages.error(request, 'This section is not catalog-backed.')
        return _section_admin_redirect(page, section, request=request)

    import json

    entities: list[tuple[str, str]] = []
    raw = (request.POST.get('entities') or '').strip()
    if raw:
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            messages.error(request, 'Invalid selection payload.')
            return _section_admin_redirect(page, section, request=request)
        for row in payload:
            if not isinstance(row, dict):
                continue
            entity_type = str(row.get('entity_type') or row.get('type') or '').strip()
            entity_id = str(row.get('entity_id') or row.get('id') or '').strip()
            if entity_type and entity_id:
                entities.append((entity_type, entity_id))
    else:
        entity_type = (request.POST.get('entity_type') or '').strip()
        entity_id = (request.POST.get('entity_id') or '').strip()
        if entity_type and entity_id:
            entities.append((entity_type, entity_id))

    if not entities:
        messages.error(request, 'Select at least one catalog item to add.')
        return _section_admin_redirect(page, section, request=request)

    created = 0
    skipped = 0
    missing = 0
    from cms.section_tabs import section_destination_tabs

    allowed_tabs = section_destination_tabs(section)
    chosen_tabs = [tab for tab in request.POST.getlist('tabs') if tab in allowed_tabs]
    if not chosen_tabs:
        single = (request.POST.get('tab') or '').strip()
        if single in allowed_tabs:
            chosen_tabs = [single]
    if allowed_tabs and not chosen_tabs:
        messages.error(
            request,
            'Choose where this card appears: ' + ', '.join(allowed_tabs) + ', or all of them.',
        )
        return _section_admin_redirect(page, section, request=request)
    for entity_type, entity_id in entities:
        item, status = upsert_catalog_override_section_item(
            section, page, entity_type, entity_id, tabs=chosen_tabs,
        )
        if status == 'created':
            created += 1
        elif status == 'exists':
            skipped += 1
        else:
            missing += 1

    if created:
        messages.success(request, f'Added {created} item(s) to this section.')
    if skipped:
        messages.info(request, f'{skipped} item(s) were already in this section.')
    if missing:
        messages.warning(request, f'{missing} item(s) could not be resolved in the catalog.')
    return _section_admin_redirect(page, section, request=request)


@admin_required
def catalog_picker_search(request):
    section = get_object_or_404(PageSection.objects.select_related('page'), pk=request.GET.get('section'))
    page = section.page
    kinds = catalog_picker_kinds(section, page)
    kind = (request.GET.get('kind') or '').strip()
    if kind not in kinds:
        kind = kinds[0] if kinds else ''
    query = (request.GET.get('q') or '').strip()
    if not kind:
        return JsonResponse({'kinds': [], 'results': []})
    results = attach_picker_bg(search_catalog_picker(section, page, kind, query))
    return JsonResponse({'kinds': kinds, 'kind': kind, 'results': results})


@admin_required
def section_item_edit(request, pk=None):
    if pk:
        item = get_object_or_404(SectionItem.objects.select_related('section__page'), pk=pk)
        page = item.section.page
    else:
        item = None
        section_id = request.GET.get('section')
        hub = (request.GET.get('hub') or '').strip()
        if section_id:
            section_row = get_object_or_404(PageSection.objects.select_related('page'), pk=section_id)
            page = section_row.page
        elif hub:
            page = get_object_or_404(
                SitePage,
                slug=hub,
                page_type__in=(
                    SitePage.TYPE_CATEGORY_HUB,
                    SitePage.TYPE_DIRECTORY,
                    SitePage.TYPE_ENTITY_DETAIL,
                    SitePage.TYPE_REQUEST_TICKET,
                ),
            )
        else:
            page = _page(SitePage.TYPE_HOMEPAGE)
    section_id = request.GET.get('section') or (item.section_id if item else None)
    section = get_object_or_404(PageSection, pk=section_id, page=page)
    entity_type = (request.GET.get('entity_type') or request.POST.get('entity_type') or '').strip()
    entity_id = (request.GET.get('entity_id') or request.POST.get('entity_id') or '').strip()
    if item is None and entity_type and entity_id and _section_items_from_catalog(section, page):
        catalog_row = catalog_item_from_entity(section, page, entity_type, entity_id)
        if catalog_row is None:
            catalog_row = catalog_row_for_entity(entity_type, entity_id, section, page)
        if catalog_row is None:
            messages.error(request, 'Catalog row not found for that entity.')
            return _section_admin_redirect(page, section, request=request)
        item_extra = dict(catalog_row.get('extra') or {})
        item_extra.setdefault('source', 'cms_override')
        item_extra['entity_type'] = entity_type
        item_extra['entity_id'] = entity_id
        item = SectionItem(
            section=section,
            title=catalog_row.get('title') or entity_id,
            subtitle=catalog_row.get('subtitle') or '',
            body=catalog_row.get('body') or '',
            slug=catalog_row.get('slug') or entity_id,
            href=catalog_row.get('href') or '',
            image_url=catalog_row.get('image_url') or '',
            bg_image=(catalog_row.get('bg_image') or '').strip(),
            badge=catalog_row.get('badge') or '',
            is_visible=True,
            sort_order=next_sort_order(section.items.all()),
            extra=item_extra,
        )
    elif _catalog_section_blocks_item_crud(section, page, item):
        picker_ok = bool(catalog_picker_kinds(section, page))
        if item is None and (request.GET.get('manual') or picker_ok) and _section_items_from_catalog(
            section, page
        ):
            pass
        else:
            messages.info(
                request,
                'List items for this section come from the synced catalog. '
                'Search the catalog to pin a tournament, event, or team, or add a custom card.',
            )
            return _section_admin_redirect(page, section, request=request)
    if request.method == 'POST' and request.POST.get('catalog_quick_add') == '1':
        entity_type = (request.POST.get('entity_type') or '').strip()
        entity_id = (request.POST.get('entity_id') or '').strip()
        saved, status = upsert_catalog_override_section_item(section, page, entity_type, entity_id)
        if saved and status == 'created':
            messages.success(request, 'Catalog item added to this section.')
        elif saved and status == 'exists':
            messages.info(request, 'That item is already in this section.')
        else:
            messages.error(request, 'Could not add that catalog item.')
        return _section_admin_redirect(page, section, request=request)
    form = bind_cms_form(request, SectionItemForm, instance=item, section=section)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Section item saved.')
        return _section_admin_redirect(page, section, request=request)
    picker_kinds = catalog_picker_kinds(section, page) if _section_items_from_catalog(section, page) else []
    from cms.section_tabs import section_destination_tabs

    section.catalog_picker_tabs = section_destination_tabs(section) if picker_kinds else []
    use_catalog_form = bool(picker_kinds) or _section_items_from_catalog(section, page)
    template = 'dashboard/cms/section_item_form.html' if use_catalog_form else 'dashboard/form.html'
    item_edit_extra: dict = {}
    item_cancel_url = _section_admin_url(page, section, request=request)
    if page.page_type == SitePage.TYPE_HOMEPAGE and item is not None:
        preview_bundle = _homepage_preview_bundle(page)
        item_cancel_url = reverse('dashboard:cms-section-edit', kwargs={'pk': section.pk})
        item_edit_extra = {
            'preview': _section_edit_preview_payload(page, section, preview_bundle['preview']),
            'homepage_logo_url': preview_bundle['homepage_logo_url'],
            'section_edit_single_preview': True,
        }
        template = 'dashboard/cms/homepage_section_item_edit.html'
    add_base_url = reverse('dashboard:cms-section-item-add')
    return render(
        request,
        template,
        _base_context(
            request,
            form=form,
            cms_page=page,
            page_section=section,
            section_item=item,
            catalog_picker_kinds=picker_kinds,
            catalog_picker_from_entity=bool(entity_type and entity_id and item),
            add_item_query=(
                f'?section={section.pk}&hub={page.slug}'
                if page.page_type
                not in (
                    SitePage.TYPE_HOMEPAGE,
                    SitePage.TYPE_TOPBAR,
                    SitePage.TYPE_FOOTER,
                )
                else f'?section={section.pk}'
            ),
            add_base_url=add_base_url,
            title='Edit item' if item else f'Add item · {section.heading or section.key}',
            cancel_url=item_cancel_url,
            active=_section_admin_active(page, request),
            **item_edit_extra,
        ),
    )


@admin_required
def section_item_delete(request, pk):
    item = get_object_or_404(SectionItem.objects.select_related('section__page'), pk=pk)
    page = item.section.page
    if request.method == 'POST':
        from cms.catalog.curation import remove_section_entries
        remove_section_entries(item.section, ['cms:' + str(item.pk)])
        messages.success(request, 'Item deleted.')
        return _section_admin_redirect(page, item.section, request=request)
    return render(
        request,
        'dashboard/cms/confirm_delete.html',
        _base_context(
            request,
            cms_page=page,
            object_label=item.title,
            cancel_url=_section_admin_url(page, item.section, request=request),
            active=_section_admin_active(page, request),
        ),
    )


@admin_required
@require_POST
def section_item_move(request, pk):
    item = get_object_or_404(SectionItem.objects.select_related('section__page'), pk=pk)
    page = item.section.page
    if _catalog_section_blocks_item_crud(item.section, page, item):
        messages.info(request, 'Catalog-backed sections do not use CMS item rows.')
        return _section_admin_redirect(page, item.section, request=request)
    return _move(request, item, _section_admin_url(page, item.section))


@admin_required
@require_POST
def section_catalog_curation(request, pk):
    section = get_object_or_404(PageSection.objects.select_related('page'), pk=pk)
    page = section.page
    if not _section_items_from_catalog(section, page) and request.POST.get('action') != 'delete':
        messages.error(request, 'This section is not catalog-backed.')
        return _section_admin_redirect(page, section, request=request)

    action = (request.POST.get('action') or 'toggle_hidden').strip()
    entity_type = (request.POST.get('entity_type') or '').strip()
    entity_id = (request.POST.get('entity_id') or '').strip()

    if action == 'delete':
        from cms.catalog.curation import remove_section_entries
        entries = request.POST.getlist('entries')
        if entity_type and entity_id:
            entries.append(f'{entity_type}:{entity_id}')
        remove_section_entries(section, entries)
        messages.success(request, 'Selected items removed from this section.')
        return _section_admin_redirect(page, section, request=request)

    if action == 'set_featured':
        value = request.POST.get('featured')
        if value not in ('0', '1'):
            messages.error(request, 'Choose a valid featured status.')
            return _section_admin_redirect(page, section, request=request)
        if request.POST.get('cms_item_id'):
            item = get_object_or_404(SectionItem, pk=request.POST['cms_item_id'], section=section)
        else:
            item, _ = upsert_catalog_override_section_item(section, page, entity_type, entity_id)
        if item is None:
            messages.error(request, 'Catalog card not found.')
            return _section_admin_redirect(page, section, request=request)
        if section.key == 'popular-competitions':
            from cms.catalog.curation import item_entity_ref, _section_item_to_payload
            ref = item_entity_ref(_section_item_to_payload(item))
            selected = ':'.join(ref) if ref else f'cms:{item.pk}'
            tab = (request.POST.get('tab') or (item.extra or {}).get('tab') or 'Trending').strip()
            selections = dict((section.extra or {}).get('featured_cards') or {})
            selections[tab] = selected if value == '1' else ''
            section.extra = {**(section.extra or {}), 'featured_cards': selections}
            section.save(update_fields=['extra', 'updated_at'])
        item.extra = {**(item.extra or {}), 'featured': value == '1'}
        from dashboard.cms.preserve import preserve_section_item_extra
        preserve_section_item_extra(item)
        item.save(update_fields=['extra', 'updated_at'])
        messages.success(request, 'Featured status updated.')
        return _section_admin_redirect(page, section, request=request)

    if action == 'toggle_hidden':
        if not entity_type or not entity_id:
            messages.error(request, 'Missing catalog entity.')
            return _section_admin_redirect(page, section, request=request)
        tab = (request.POST.get('tab') or '').strip()
        if tab:
            section.extra = toggle_catalog_hidden_slot(section.extra or {}, entity_type, entity_id, tab)
        else:
            section.extra = toggle_catalog_hidden(section.extra or {}, entity_type, entity_id)
        section.save(update_fields=['extra'])
        messages.success(request, 'Catalog visibility updated.')
        return _section_admin_redirect(page, section, request=request)

    if action == 'set_tab':
        to_tab = (request.POST.get('tab') or '').strip()
        from_tab = (request.POST.get('from_tab') or '').strip()
        if not entity_type or not entity_id or not to_tab:
            messages.error(request, 'Missing tab or catalog entity.')
            return _section_admin_redirect(page, section, request=request)
        extra = dict(section.extra or {})
        if from_tab and from_tab != to_tab:
            slots = set(catalog_hidden_slot_keys(extra))
            slots.add(catalog_slot_key(entity_type, entity_id, from_tab))
            extra['catalog_hidden_slots'] = sorted(slots)
            section.extra = extra
            section.save(update_fields=['extra'])
        existing = None
        target_key = catalog_entity_key(entity_type, entity_id)
        for row in section.items.all():
            if not section_item_is_catalog_override(row):
                continue
            row_extra = row.extra or {}
            if catalog_entity_key(
                str(row_extra.get('entity_type') or ''),
                str(row_extra.get('entity_id') or row_extra.get('catalog_entity_id') or ''),
            ) == target_key:
                existing = row
                break
        catalog_row = catalog_item_from_entity(section, page, entity_type, entity_id)
        if catalog_row is None:
            catalog_row = catalog_row_for_entity(entity_type, entity_id, section, page)
        if catalog_row is None:
            messages.error(request, 'Catalog row not found for that entity.')
            return _section_admin_redirect(page, section, request=request)
        item_extra = {**(catalog_row.get('extra') or {}), **(existing.extra or {} if existing else {})}
        listed = [str(label).strip() for label in (item_extra.get('tabs') or []) if str(label).strip()]
        if not listed and item_extra.get('tab'):
            listed = [str(item_extra.get('tab')).strip()]
        if from_tab:
            listed = [label for label in listed if label != from_tab]
        if to_tab not in listed:
            listed.append(to_tab)
        if len(listed) > 1:
            item_extra['tabs'] = listed
        else:
            item_extra.pop('tabs', None)
        item_extra['tab'] = listed[0] if listed else to_tab
        item_extra.setdefault('source', 'cms_override')
        item_extra['entity_type'] = entity_type
        item_extra['entity_id'] = entity_id
        if existing:
            existing.extra = item_extra
            existing.save(update_fields=['extra', 'updated_at'])
        else:
            SectionItem.objects.create(
                section=section,
                title=catalog_row.get('title') or entity_id,
                subtitle=catalog_row.get('subtitle') or '',
                body=catalog_row.get('body') or '',
                slug=catalog_row.get('slug') or entity_id,
                href=catalog_row.get('href') or '',
                image_url=catalog_row.get('image_url') or '',
                badge=catalog_row.get('badge') or '',
                is_visible=True,
                sort_order=next_sort_order(section.items.all()),
                extra=item_extra,
            )
        messages.success(request, f'Assigned to {to_tab}.')
        return _section_admin_redirect(page, section, request=request)

    if action == 'create_override':
        if not entity_type or not entity_id:
            messages.error(request, 'Missing catalog entity.')
            return _section_admin_redirect(page, section, request=request)
        existing = None
        target_key = f'{entity_type}:{entity_id}'
        for row in section.items.all():
            if not section_item_is_catalog_override(row):
                continue
            extra = row.extra or {}
            if catalog_entity_key(
                str(extra.get('entity_type') or ''),
                str(extra.get('entity_id') or extra.get('catalog_entity_id') or ''),
            ) == target_key:
                existing = row
                break
        if existing:
            messages.info(request, 'Override already exists — opening editor.')
            return redirect('dashboard:cms-section-item-edit', pk=existing.pk)
        catalog_row = catalog_item_from_entity(section, page, entity_type, entity_id)
        if catalog_row is None:
            catalog_row = catalog_row_for_entity(entity_type, entity_id, section, page)
        if catalog_row is None:
            messages.error(request, 'Catalog row not found for that entity.')
            return _section_admin_redirect(page, section, request=request)
        item_extra = dict(catalog_row.get('extra') or {})
        item_extra.setdefault('source', 'cms_override')
        item_extra['entity_type'] = entity_type
        item_extra['entity_id'] = entity_id
        override = SectionItem.objects.create(
            section=section,
            title=catalog_row.get('title') or entity_id,
            subtitle=catalog_row.get('subtitle') or '',
            body=catalog_row.get('body') or '',
            slug=catalog_row.get('slug') or entity_id,
            href=catalog_row.get('href') or '',
            image_url=catalog_row.get('image_url') or '',
            badge=catalog_row.get('badge') or '',
            is_visible=True,
            sort_order=next_sort_order(section.items.all()),
            extra=item_extra,
        )
        messages.success(request, 'CMS override created — edit copy below.')
        return redirect('dashboard:cms-section-item-edit', pk=override.pk)

    messages.error(request, 'Unknown action.')
    return _section_admin_redirect(page, section, request=request)


@admin_required
def footer_section_edit(request, pk):
    hub = _cms_hub(SitePage.TYPE_FOOTER)
    page = _page(SitePage.TYPE_FOOTER)
    section = get_object_or_404(PageSection, pk=pk, page=page)
    if (page.extra or {}).get('entity_kind') == 'tournament' and request.method == 'GET' and request.GET.get('advanced') != '1':
        return redirect(reverse('dashboard:entity-page-editor', args=[page.slug]) + '?section=' + (str(section.pk) if section else 'new') + ('&blank=1' if request.GET.get('blank') == '1' else ''))
    form = bind_cms_form(request, PageSectionForm, instance=section, page=page)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Section saved.')
        return redirect(hub['redirect'])
    if section.key == 'brand-strip':
        title = 'Edit brand strip'
    elif section.key == 'guarantees':
        title = 'Edit guarantees row'
    else:
        title = f'Edit {section.heading or section.key}'
    return render(
        request,
        'dashboard/cms/section_form.html',
        _base_context(
            request,
            form=form,
            cms_page=page,
            page_section=section,
            title=title,
            cancel_url=hub['url'],
            active=hub['active'],
        ),
    )


@admin_required
def footer_section_item_edit(request, pk=None):
    hub = _cms_hub(SitePage.TYPE_FOOTER)
    page = _page(SitePage.TYPE_FOOTER)
    item = get_object_or_404(SectionItem, pk=pk, section__page=page) if pk else None
    section_id = request.GET.get('section') or (item.section_id if item else None)
    section = get_object_or_404(PageSection, pk=section_id, page=page)
    form = bind_cms_form(request, SectionItemForm, instance=item, section=section)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Section item saved.')
        return redirect(hub['redirect'])
    return render(
        request,
        'dashboard/form.html',
        _base_context(
            request,
            form=form,
            cms_page=page,
            page_section=section,
            section_item=item,
            title='Edit item' if item else f'Add item · {section.heading or section.key}',
            cancel_url=hub['url'],
            active=hub['active'],
        ),
    )


@admin_required
def footer_section_item_delete(request, pk):
    hub = _cms_hub(SitePage.TYPE_FOOTER)
    page = _page(SitePage.TYPE_FOOTER)
    item = get_object_or_404(SectionItem, pk=pk, section__page=page)
    if request.method == 'POST':
        from cms.catalog.curation import remove_section_entries
        remove_section_entries(item.section, ['cms:' + str(item.pk)])
        messages.success(request, 'Item deleted.')
        return redirect(hub['redirect'])
    return render(
        request,
        'dashboard/cms/confirm_delete.html',
        _base_context(
            request,
            cms_page=page,
            object_label=item.title,
            cancel_url=hub['url'],
            active=hub['active'],
        ),
    )


@admin_required
@require_POST
def footer_section_item_move(request, pk):
    hub = _cms_hub(SitePage.TYPE_FOOTER)
    page = _page(SitePage.TYPE_FOOTER)
    item = get_object_or_404(SectionItem, pk=pk, section__page=page)
    return _move(request, item, hub['url'])


@admin_required
def site_locales(request):
    locales = SiteLocale.objects.order_by('sort_order', 'code')
    return render(
        request,
        'dashboard/cms/site_locales.html',
        _base_context(request, locales=locales, active='site-locales', title='Site locales'),
    )


@admin_required
def site_locale_edit(request, pk=None):
    locale = get_object_or_404(SiteLocale, pk=pk) if pk else None
    form = SiteLocaleForm(request.POST or None, instance=locale)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Locale saved.')
        return redirect('dashboard:site-locales')
    return render(
        request,
        'dashboard/form.html',
        _base_context(
            request,
            form=form,
            title='Edit locale' if locale else 'Add locale',
            cancel_url=reverse('dashboard:site-locales'),
            active='site-locales',
        ),
    )


@admin_required
def site_locale_delete(request, pk):
    locale = get_object_or_404(SiteLocale, pk=pk)
    if request.method == 'POST':
        locale.delete()
        messages.success(request, 'Locale deleted.')
        return redirect('dashboard:site-locales')
    return render(
        request,
        'dashboard/cms/confirm_delete.html',
        _base_context(
            request,
            object_label=f'{locale.label} ({locale.code})',
            cancel_url=reverse('dashboard:site-locales'),
            active='site-locales',
        ),
    )


@admin_required
@require_POST
@transaction.atomic
def sports_navigation_edit(request, pk):
    import uuid
    from dashboard.cms.forms import SportsNavigationForm
    from cms.catalog.navigation import build_catalog_mega_children
    from cms.public_cache import bump_public_cache

    item = get_object_or_404(NavItem.objects.select_for_update(), pk=pk,
        menu__page__page_type=SitePage.TYPE_TOPBAR, parent__isnull=True)
    mega = effective_nav_extra(item).get('mega')
    if mega not in ('category_tournament_cascade', 'football_cascade', 'tournament_cascade', 'music_category_cascade', 'performer_cascade'):
        return JsonResponse({'error': 'This menu does not support sports editing.'}, status=400)
    form = SportsNavigationForm(request.POST)
    if not form.is_valid():
        return JsonResponse({'error': 'Check the highlighted fields.', 'fields': dict(form.errors)}, status=400)
    data = form.cleaned_data
    tree = build_catalog_mega_children(item, include_hidden=True)
    nodes, siblings, depths = {}, {'': tree}, {}
    def index(rows, depth=0):
        for row in rows:
            key = row['extra']['management_key']
            nodes[key], depths[key], siblings[key] = row, depth, row['children']
            index(row['children'], depth + 1)
    index(tree)
    key, parent, action = data.get('key', ''), data.get('parent', ''), data['action']
    extra = dict(item.extra or {})
    config = extra.setdefault('sports_navigation', {})
    if action in ('edit', 'remove', 'restore') and key not in nodes:
        return JsonResponse({'error': 'This link has changed. Refresh and try again.'}, status=409)
    if action in ('add', 'bulk_add', 'reorder') and parent not in siblings:
        return JsonResponse({'error': 'Choose an existing parent.'}, status=400)
    if action == 'reset_order':
        # Back to the default order (categories with tournaments first, then A to Z).
        if parent not in siblings:
            return JsonResponse({'error': 'Choose an existing parent.'}, status=400)
        config.get('orders', {}).pop(parent, None)
        if not config.get('orders'):
            config.pop('orders', None)
    elif action == 'bulk_remove':
        keys = data.get('order') or []
        if not isinstance(keys, list) or any(key not in nodes for key in keys):
            return JsonResponse({'error': 'Invalid selection. Refresh and try again.'}, status=400)
        for selected in keys:
            config.setdefault('overrides', {}).setdefault(selected, {})['is_visible'] = False
    elif action == 'bulk_add':
        entries = data.get('order') or []
        if not isinstance(entries, list) or len(entries) > 100:
            return JsonResponse({'error': 'Select up to 100 catalog items.'}, status=400)
        depth = depths[parent] + 1 if parent else 0
        allowed = {0: ('category',), 1: ('tournament', 'team'), 2: ('event', 'team')}
        if mega in ('football_cascade', 'tournament_cascade'):
            allowed = {0: ('tournament',), 1: ('team',), 2: ('event',)}
        elif mega in ('music_category_cascade', 'performer_cascade'):
            allowed = {0: ('category',), 1: ('performer', 'tournament'), 2: ('event',)}
        resolved = []
        for entry in entries:
            if not isinstance(entry, dict) or entry.get('entity_type') not in allowed.get(depth, ()):
                return JsonResponse({'error': 'Invalid catalog selection.'}, status=400)
            kind, identifier = entry['entity_type'], str(entry.get('entity_id') or '')
            row = _nav_catalog_row_for_entity(item, kind, identifier)
            if not row:
                return JsonResponse({'error': 'A selected catalog item is no longer available.'}, status=400)
            if not any(k == kind and i == identifier for k, i, _ in resolved):
                resolved.append((kind, identifier, row))
        for kind, identifier, row in resolved:
            existing = next((n for n in siblings[parent] if n['extra'].get('entity_type') == kind and str(n['extra'].get('entity_id')) == identifier), None)
            if existing:
                existing_key = existing['extra']['management_key']
                config.setdefault('overrides', {}).setdefault(existing_key, {})['is_visible'] = True
                if kind == 'performer':
                    # Explicit selections stay in this category after their events end.
                    config.setdefault('custom', {})[existing_key] = {
                        'parent': parent, 'label': row['label'], 'href': row['href'],
                        'entity_type': kind, 'entity_id': identifier,
                    }
                continue
            key = 'custom:' + str(uuid.uuid4())
            config.setdefault('custom', {})[key] = {'parent': parent, 'label': row['label'], 'href': row['href'], 'entity_type': kind, 'entity_id': identifier}
    elif action == 'add':
        depth = depths[parent] + 1 if parent else 0
        allowed = {0: ('category',), 1: ('tournament', 'team'), 2: ('event', 'team', 'link')}
        if mega in ('football_cascade', 'tournament_cascade'):
            allowed = {0: ('tournament',), 1: ('team',), 2: ('event', 'link')}
        elif mega in ('music_category_cascade', 'performer_cascade'):
            allowed = {0: ('category',), 1: ('performer', 'tournament'), 2: ('event', 'link')}
        if data.get('entity_type') not in allowed.get(depth, ()):
            return JsonResponse({'error': 'Invalid link type for this level.'}, status=400)
        key = 'custom:' + str(uuid.uuid4())
        config.setdefault('custom', {})[key] = {k: data[k] for k in ('parent', 'label', 'href', 'entity_type')}
    elif action == 'reorder':
        order = data.get('order')
        expected = [row['extra']['management_key'] for row in siblings[parent]]
        if not isinstance(order, list) or any(not isinstance(v, str) for v in order) or len(order) != len(expected) or set(order) != set(expected):
            return JsonResponse({'error': 'The list has changed. Refresh before reordering.'}, status=409)
        config.setdefault('orders', {})[parent] = order
    else:
        overlay = config.setdefault('overrides', {}).setdefault(key, {})
        if action == 'edit':
            overlay.update(label=data['label'], href=data['href'])
        else:
            overlay['is_visible'] = action == 'restore'
    _persist_nav_extra(item, extra)
    bump_public_cache()
    return JsonResponse({'ok': True, 'key': key, 'tree': build_catalog_mega_children(item, include_hidden=True)})


@transaction.atomic
def _tournament_content_workspace(request, page):
    """Author one section without catalog serialization or eager page preview."""
    from django.forms import modelformset_factory
    from dashboard.cms.forms import TournamentContentForm
    from dashboard.cms.preserve import preserve_section_item_extra
    section_rows = page.sections.all()
    sections = list(section_rows.only('id', 'page_id', 'key', 'heading', 'is_visible', 'sort_order').order_by('sort_order', 'id'))
    library = page.page_type == SitePage.TYPE_SECTION_LIBRARY
    company = page.page_type == SitePage.TYPE_CONTENT
    entity_editor = page.page_type == SitePage.TYPE_ENTITY_DETAIL and (page.extra or {}).get('entity_kind') in ('team', 'event')
    editor_url = _section_manager_admin_path(page)
    selected = request.POST.get('section_id') if request.method == 'POST' else request.GET.get('section')
    if selected == 'new' and request.method == 'GET' and request.GET.get('blank') != '1':
        return redirect('dashboard:section-library-picker', page_pk=page.pk)
    section = None
    if selected != 'new' and (selected or sections):
        selected = selected or str(sections[0].pk)
        if not str(selected).isdigit():
            raise Http404
        section_query = PageSection.objects.select_for_update() if request.method == 'POST' else PageSection.objects
        section = get_object_or_404(section_query, pk=selected, page=page)
    form = bind_cms_form(request, TournamentContentForm, instance=section, page=page)
    if library:
        form.fields['is_visible'].label = 'Show this section after importing it'
    faqs = None
    if section and (section.key == 'faqs' or (section.extra or {}).get('layout') == 'faq'):
        FAQSet = modelformset_factory(SectionItem, fields=('title', 'body'), extra=1, can_delete=True)
        faqs = FAQSet(request.POST if request.method == 'POST' else None,
                      queryset=section.items.filter(is_visible=True), prefix='faq')
    if request.method == 'POST':
        valid = form.is_valid()
        faq_valid = faqs.is_valid() if faqs is not None else True
        if valid and faq_valid:
            saved = form.save()
            if faqs is not None:
                instances = faqs.save(commit=False)
                for item in faqs.deleted_objects:
                    item.delete()
                for item in instances:
                    item.section = saved
                    item.sort_order = item.sort_order or next_sort_order(saved.items.all())
                    preserve_section_item_extra(item)
                    item.save()
                blocks = []
                for item in saved.items.filter(is_visible=True).order_by('sort_order', 'id'):
                    blocks.extend([{'type': 'heading', 'level': 3, 'text': item.title}, {'type': 'paragraph', 'text': item.body}])
                table_blocks = [b for b in saved.extra.get('blocks', []) if b.get('source') == 'admin_table_html']
                saved.extra = {**saved.extra, 'blocks': blocks + table_blocks}
                saved.body = '\n\n'.join(b['text'] for b in blocks)
                saved.save(update_fields=['extra', 'body', 'updated_at'])
            messages.success(request, 'Section saved.' if page.is_published else 'Draft section saved.')
            return redirect(editor_url + '?section=' + str(saved.pk))
        messages.error(request, 'Please correct the highlighted fields. Your changes have not been saved.')
    from dashboard.cms.company_pages import storefront_page_url
    template = 'dashboard/cms/company_page_editor.html' if company else 'dashboard/cms/section_page_manager.html'
    editor_context = {}
    if entity_editor:
        from dashboard.cms.team_editor import event_editor_context, team_editor_context
        template = 'dashboard/cms/team_page_editor.html'
        editor_context = event_editor_context(page, sections) if page.extra.get('entity_kind') == 'event' else team_editor_context(page, sections)
    return render(request, template, _base_context(
        request, dashboard_today=timezone.localdate(), company_editor=company, preview_url=editor_context.pop('preview_url', storefront_page_url(page.slug)), active=_section_admin_active(page), tournament_workspace=True, library_workspace=library, company_workspace=company, manager_title=page.title,
        manager_subtitle='Reusable content for your CMS pages.' if library else 'Edit your page, one section at a time.', cms_page=page,
        sections=sections, current_section=section, form=form, faq_formset=faqs,
        section_id=section.pk if section else 'new',
        sections_reorder_url=reverse('dashboard:cms-page-sections-reorder', args=[page.pk]),
        page_settings_href='' if library else _page_settings_href(page),
        **editor_context,
    ))


@admin_required
def common_sections(request):
    from cms.section_library import common_sections_page
    page = common_sections_page()
    if request.method == 'POST':
        return _tournament_content_workspace(request, page)
    if request.GET.get('section', '').isdigit():
        section = get_object_or_404(PageSection, page=page, pk=request.GET['section'])
        return redirect('dashboard:cms-section-edit', pk=section.pk)
    return _render_section_page_manager(request, page, manager_title='Common Sections', manager_subtitle='Create reusable sections and import them into your pages.', active='common-sections')


def _company_page_title(slug):
    return {'faqs': 'FAQs', 'whatsapp-support': 'WhatsApp Support'}.get(slug, slug.replace('-', ' ').title())


@admin_required
def company_pages(request):
    from dashboard.cms.company_pages import company_directory_rows
    return render(request, 'dashboard/cms/company_pages.html', _base_context(
        request, active='company-pages', company_directory=True, dashboard_today=timezone.localdate(),
        title='Company & Help Pages', rows=company_directory_rows()))


@admin_required
def company_page_add(request):
    from dashboard.cms.company_pages import CompanyPageCreateForm
    form = CompanyPageCreateForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        page = form.save()
        messages.success(request, 'Draft page created. Add sections to start writing.')
        return redirect('dashboard:company-page-editor', slug=page.slug)
    return render(request, 'dashboard/form.html', _base_context(
        request, active='company-pages', title='Add company page', form=form,
        cancel_url=reverse('dashboard:company-pages')))


@admin_required
def company_page_editor(request, slug):
    from cms.content.company_pages import COMPANY_PAGE_SLUGS
    from dashboard.cms.more_tickets_workspace import leave_admin_workspace

    if slug == 'blog':
        from dashboard.cms.more_tickets_workspace import company_page_editor as blog_layout
        return blog_layout(request, slug)
    leave_admin_workspace(request)
    if slug not in COMPANY_PAGE_SLUGS:
        page = get_object_or_404(SitePage, slug=slug, page_type=SitePage.TYPE_CONTENT)
    else:
        page, _ = SitePage.objects.get_or_create(slug=slug, defaults={
            'page_type': SitePage.TYPE_CONTENT, 'title': _company_page_title(slug),
            'is_published': False, 'extra': {'ui_only': True},
        })
        if page.page_type != SitePage.TYPE_CONTENT:
            raise Http404
    if request.method == 'POST':
        return _tournament_content_workspace(request, page)
    if request.GET.get('section', '').isdigit():
        section = get_object_or_404(PageSection, page=page, pk=request.GET['section'])
        return redirect('dashboard:cms-section-edit', pk=section.pk)
    if request.GET.get('section') == 'new':
        if request.GET.get('blank') == '1':
            return _tournament_content_workspace(request, page)
        return redirect('dashboard:section-library-picker', page_pk=page.pk)
    return _render_section_page_manager(request, page, manager_title=page.title, manager_subtitle='Manage sections, content and visibility.', active='company-pages')


@admin_required
def company_page_settings(request, slug):
    from dashboard.cms.forms import CompanySitePageForm
    if slug == 'blog':
        from dashboard.cms.more_tickets_workspace import company_page_settings as blog_settings
        return blog_settings(request, slug)
    page = get_object_or_404(SitePage, slug=slug, page_type=SitePage.TYPE_CONTENT)
    if request.GET.get('advanced') != '1' and (request.method != 'POST' or 'page-title' in request.POST):
        from dashboard.cms.seo_views import homepage_seo_settings
        return homepage_seo_settings(request, page, editor_url=reverse('dashboard:company-page-editor', args=[page.slug]), advanced_url=request.path + '?advanced=1')
    form = bind_cms_form(request, CompanySitePageForm, instance=page)
    if request.method == 'POST' and form.is_valid():
        form.save()
        _bump_cms_public_cache()
        messages.success(request, 'Page settings saved.')
        return redirect('dashboard:company-page-editor', slug=slug)
    return render(request, 'dashboard/form.html', _base_context(
        request, form=form, cms_page=page, title=f'{page.title} — page settings & SEO',
        active='company-pages', cancel_url=reverse('dashboard:company-page-editor', args=[slug])))


@admin_required
@require_POST
def save_common_section(request, pk):
    from cms.section_library import common_sections_page, copy_sections
    source = get_object_or_404(PageSection.objects.prefetch_related('items'), pk=pk)
    copied = copy_sections([source], common_sections_page())[0]
    messages.success(request, 'Copy saved to Common Sections. The original page is unchanged.')
    return redirect(reverse('dashboard:common-sections') + '?section=' + str(copied.pk))


@admin_required
def section_library_picker(request, page_pk):
    from django.db.models import Count
    from django.db.models.functions import Substr
    from dashboard.query import apply_search, paginate, querystring
    from cms.section_library import copy_sections
    page = get_object_or_404(SitePage.objects.exclude(page_type=SitePage.TYPE_TOPBAR), pk=page_pk)
    candidates = PageSection.objects.exclude(page=page).exclude(page__page_type=SitePage.TYPE_TOPBAR)
    error = ''
    if request.method == 'POST':
        try:
            ids = [int(value) for value in request.POST.getlist('sections')]
        except (TypeError, ValueError):
            ids = []
        if not ids or len(ids) > 50 or len(ids) != len(set(ids)):
            error = 'Select between 1 and 50 different sections.'
        else:
            sources = list(candidates.filter(pk__in=ids).prefetch_related('items').order_by('page_id', 'sort_order', 'id'))
            if len(sources) != len(ids):
                error = 'One of the selected sections is no longer available. Refresh and select again.'
            else:
                copies = copy_sections(sources, page)
                messages.success(request, f'Imported {len(copies)} section(s). These are independent copies; existing sections were kept.')
                if page.page_type == SitePage.TYPE_SECTION_LIBRARY:
                    return redirect(reverse('dashboard:common-sections') + '?section=' + str(copies[0].pk))
                return _redirect_section_edit(copies[0], 'content')
    sources = SitePage.objects.filter(sections__isnull=False).exclude(pk=page.pk).exclude(page_type=SitePage.TYPE_TOPBAR).distinct().only('id', 'title', 'page_type').order_by('title')
    source = request.GET.get('source', 'all' if page.page_type == SitePage.TYPE_SECTION_LIBRARY else 'common')
    if source == 'common':
        candidates = candidates.filter(page__page_type=SitePage.TYPE_SECTION_LIBRARY)
    elif source.isdigit():
        candidates = candidates.filter(page_id=source)
    candidates = apply_search(candidates, request, ['heading', 'key', 'page__title', 'page__slug'])
    candidates = candidates.select_related('page').defer('body', 'extra', 'page__extra').annotate(item_count=Count('items'), preview_text=Substr('body', 1, 180)).order_by('page__title', 'sort_order', 'id')
    page_obj = paginate(request, candidates, per_page=25)
    if page.page_type == SitePage.TYPE_SECTION_LIBRARY:
        blank_url = reverse('dashboard:common-sections') + '?section=new&blank=1'
        cancel_url = reverse('dashboard:common-sections')
    elif (page.extra or {}).get('entity_kind') in ('tournament', 'team', 'event'):
        cancel_url = reverse('dashboard:entity-page-editor', args=[page.slug])
        blank_url = reverse('dashboard:cms-section-add') + '?hub=' + page.slug + '&blank=1'
    else:
        from urllib.parse import urlencode
        blank_url = reverse('dashboard:cms-section-add') + '?' + urlencode({'hub':page.slug, 'blank':'1'})
        cancel_url = _section_admin_url(page)
    return render(request, 'dashboard/cms/section_library_picker.html', _base_context(
        request, active='common-sections', title='Add sections', cms_page=page, page_obj=page_obj,
        sources=sources, source_filter=source, search=request.GET.get('q',''), querystring=querystring(request),
        error=error, blank_url=blank_url, cancel_url=cancel_url,
    ))


