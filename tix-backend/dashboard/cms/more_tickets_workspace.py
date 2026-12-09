"""More Tickets admin workspace — separate URLs and nav active keys from catalog / events."""
from __future__ import annotations

from django.contrib import messages
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from cms.content_dates import content_date
from cms.models import BlogPost, SitePage
from dashboard.auth import admin_required
from dashboard.cms.blog_forms import BlogPostForm
from dashboard.cms.forms import CategoryHubSitePageForm, CompanySitePageForm
from dashboard.cms.views import (
    MORE_HUB_SLUG,
    _bump_cms_public_cache,
    _base_context,
    _category_hub_nav_extras,
    _category_hub_page,
    _category_hub_page_settings,
    _company_page_title,
    _directory_hub_page,
    _directory_hub_page_settings,
    _render_section_page_manager,
    bind_cms_form,
)
from dashboard.cms.company_pages import storefront_page_url
from dashboard.more_tickets_nav import (
    MORE_TICKETS_COMPANY_SLUGS,
    company_page_nav_active,
    more_tickets_directory_slugs,
    more_tickets_hub_active,
    more_tickets_nav_active,
    cities_directory_preview_context,
    about_us_page_preview_context,
    blog_page_preview_context,
    contact_us_page_preview_context,
    countries_directory_preview_context,
    faqs_page_preview_context,
    sell_tickets_page_preview_context,
    more_tickets_company_storefront_path,
    venues_directory_preview_context,
)
from cms.pages.kinds import DIRECTORY_CITIES, DIRECTORY_COUNTRIES, DIRECTORY_VENUES

WORKSPACE_SESSION_KEY = 'dashboard_workspace'
WORKSPACE_ID = 'more_tickets'


def enter_more_tickets_workspace(request) -> None:
    request.session[WORKSPACE_SESSION_KEY] = WORKSPACE_ID


def leave_admin_workspace(request) -> None:
    request.session.pop(WORKSPACE_SESSION_KEY, None)


def in_more_tickets_workspace(request) -> bool:
    return request.session.get(WORKSPACE_SESSION_KEY) == WORKSPACE_ID


def workspace_editor_route_name(page: SitePage) -> str | None:
    slug = page.slug
    if slug == 'blog' and page.page_type == SitePage.TYPE_CONTENT:
        return 'blog-layout'
    if slug == MORE_HUB_SLUG:
        return 'more-tickets-hub'
    if slug in more_tickets_directory_slugs():
        return more_tickets_nav_active(slug)
    if page.page_type == SitePage.TYPE_CONTENT and slug in MORE_TICKETS_COMPANY_SLUGS:
        return 'more-tickets-page-editor'
    return None


def workspace_settings_route_name(page: SitePage) -> str | None:
    editor = workspace_editor_route_name(page)
    if not editor:
        return None
    if editor == 'blog-layout':
        return 'blog-settings'
    if editor == 'more-tickets-page-editor':
        return 'more-tickets-page-settings'
    return f'{editor}-settings'


def workspace_editor_url(request, page: SitePage) -> str | None:
    if page.slug != 'blog' and not in_more_tickets_workspace(request):
        return None
    name = workspace_editor_route_name(page)
    if not name:
        return None
    if name == 'more-tickets-page-editor':
        return reverse(f'dashboard:{name}', args=[page.slug])
    return reverse(f'dashboard:{name}')


def workspace_settings_url(request, page: SitePage) -> str | None:
    if page.slug != 'blog' and not in_more_tickets_workspace(request):
        return None
    name = workspace_settings_route_name(page)
    if not name:
        return None
    if name == 'more-tickets-page-settings':
        return reverse(f'dashboard:{name}', args=[page.slug])
    return reverse(f'dashboard:{name}')


@admin_required
def hub_editor(request):
    enter_more_tickets_workspace(request)
    page = _category_hub_page(MORE_HUB_SLUG)
    return _render_section_page_manager(
        request,
        page,
        manager_title='More Tickets hub',
        manager_subtitle='Cross-category hub — venues, cities, countries and help routes',
        active=more_tickets_hub_active(),
        manager_api_note='Public API: /api/cms/more-tickets/ · /api/cms/pages/more-tickets/',
        section_add_hub=MORE_HUB_SLUG,
        page_settings_href=reverse('dashboard:more-tickets-hub-settings'),
        section_manager_url=reverse('dashboard:more-tickets-hub'),
        **_category_hub_nav_extras(MORE_HUB_SLUG),
    )


@admin_required
def hub_settings(request):
    enter_more_tickets_workspace(request)
    return _category_hub_page_settings(
        request,
        MORE_HUB_SLUG,
        'More Tickets hub',
        'dashboard:more-tickets-hub',
        nav_active=more_tickets_hub_active(),
    )


@admin_required
def venues_editor(request):
    enter_more_tickets_workspace(request)
    page = _directory_hub_page(DIRECTORY_VENUES)
    active = more_tickets_nav_active(DIRECTORY_VENUES)
    return _render_section_page_manager(
        request,
        page,
        manager_title='Venues page',
        manager_subtitle='Stadium directory — the grid syncs from catalog venues. Upload photo and card bg_image on each venue record.',
        active=active,
        manager_api_note='Public API: /api/cms/venues/ · /api/cms/pages/venues/',
        section_add_hub=DIRECTORY_VENUES,
        page_settings_href=reverse('dashboard:more-tickets-venues-settings'),
        section_manager_url=reverse('dashboard:more-tickets-venues'),
        frontend_url=storefront_page_url(DIRECTORY_VENUES),
        **venues_directory_preview_context(),
    )


@admin_required
def venues_settings(request):
    enter_more_tickets_workspace(request)
    return _directory_hub_page_settings(
        request,
        DIRECTORY_VENUES,
        'Venues',
        'dashboard:more-tickets-venues',
        nav_active=more_tickets_nav_active(DIRECTORY_VENUES),
    )


@admin_required
def cities_editor(request):
    enter_more_tickets_workspace(request)
    page = _directory_hub_page(DIRECTORY_CITIES)
    active = more_tickets_nav_active(DIRECTORY_CITIES)
    return _render_section_page_manager(
        request,
        page,
        manager_title='Cities page',
        manager_subtitle='City directory — destination cards sync from Cities. Upload images on each city.',
        active=active,
        manager_api_note='Public API: /api/cms/cities/ · /api/cms/pages/cities/',
        section_add_hub=DIRECTORY_CITIES,
        page_settings_href=reverse('dashboard:more-tickets-cities-settings'),
        section_manager_url=reverse('dashboard:more-tickets-cities'),
        frontend_url=storefront_page_url(DIRECTORY_CITIES),
        **cities_directory_preview_context(),
    )


@admin_required
def cities_settings(request):
    enter_more_tickets_workspace(request)
    return _directory_hub_page_settings(
        request,
        DIRECTORY_CITIES,
        'Cities',
        'dashboard:more-tickets-cities',
        nav_active=more_tickets_nav_active(DIRECTORY_CITIES),
    )


@admin_required
def countries_editor(request):
    enter_more_tickets_workspace(request)
    page = _directory_hub_page(DIRECTORY_COUNTRIES)
    active = more_tickets_nav_active(DIRECTORY_COUNTRIES)
    return _render_section_page_manager(
        request,
        page,
        manager_title='Countries page',
        manager_subtitle='Country directory — cards sync from Countries. Upload images on each country.',
        active=active,
        manager_api_note='Public API: /api/cms/countries/ · /api/cms/pages/countries/',
        section_add_hub=DIRECTORY_COUNTRIES,
        page_settings_href=reverse('dashboard:more-tickets-countries-settings'),
        section_manager_url=reverse('dashboard:more-tickets-countries'),
        frontend_url=storefront_page_url(DIRECTORY_COUNTRIES),
        **countries_directory_preview_context(),
    )


@admin_required
def countries_settings(request):
    enter_more_tickets_workspace(request)
    return _directory_hub_page_settings(
        request,
        DIRECTORY_COUNTRIES,
        'Countries',
        'dashboard:more-tickets-countries',
        nav_active=more_tickets_nav_active(DIRECTORY_COUNTRIES),
    )


@admin_required
def company_page_editor(request, slug):
    if slug not in MORE_TICKETS_COMPANY_SLUGS:
        raise Http404
    leave_admin_workspace(request) if slug == 'blog' else enter_more_tickets_workspace(request)
    page, _ = SitePage.objects.get_or_create(
        slug=slug,
        defaults={
            'page_type': SitePage.TYPE_CONTENT,
            'title': _company_page_title(slug),
            'is_published': False,
            'extra': {'ui_only': True},
        },
    )
    if page.page_type != SitePage.TYPE_CONTENT:
        raise Http404
    preview_extra: dict = {}
    if slug == 'faqs':
        preview_extra = faqs_page_preview_context()
    elif slug == 'contact-us':
        preview_extra = contact_us_page_preview_context()
    elif slug == 'about-us':
        preview_extra = about_us_page_preview_context()
    elif slug == 'sell-tickets':
        preview_extra = sell_tickets_page_preview_context()
    elif slug == 'blog':
        preview_extra = blog_page_preview_context()
    subtitle = 'Manage sections, content and visibility.'
    if slug == 'blog':
        subtitle = (
            'Hero, search, topics, updates and newsletter are CMS sections. '
            'Article cards are Blog posts — edit them below; they power the same API as /blog.'
        )
    return _render_section_page_manager(
        request,
        page,
        manager_title=page.title,
        manager_subtitle=subtitle,
        active=company_page_nav_active(slug),
        page_settings_href=(reverse('dashboard:blog-settings') if slug == 'blog' else
                            reverse('dashboard:more-tickets-page-settings', args=[slug])),
        section_manager_url=(reverse('dashboard:blog-layout') if slug == 'blog' else
                             reverse('dashboard:more-tickets-page-editor', args=[slug])),
        frontend_url=storefront_page_url(more_tickets_company_storefront_path(slug)),
        **preview_extra,
    )


@admin_required
def company_page_settings(request, slug):
    if slug not in MORE_TICKETS_COMPANY_SLUGS:
        raise Http404
    leave_admin_workspace(request) if slug == 'blog' else enter_more_tickets_workspace(request)
    page = get_object_or_404(SitePage, slug=slug, page_type=SitePage.TYPE_CONTENT)
    if request.GET.get('advanced') != '1' and (request.method != 'POST' or 'page-title' in request.POST):
        from dashboard.cms.seo_views import homepage_seo_settings

        return homepage_seo_settings(
            request,
            page,
            editor_url=(reverse('dashboard:blog-layout') if slug == 'blog' else
                        reverse('dashboard:more-tickets-page-editor', args=[slug])),
            advanced_url=request.path + '?advanced=1',
        )
    form = bind_cms_form(request, CompanySitePageForm, instance=page)
    if request.method == 'POST' and form.is_valid():
        form.save()
        _bump_cms_public_cache()
        messages.success(request, 'Page settings saved.')
        return redirect('dashboard:blog-layout') if slug == 'blog' else redirect('dashboard:more-tickets-page-editor', slug=slug)
    return render(
        request,
        'dashboard/form.html',
        _base_context(
            request,
            form=form,
            cms_page=page,
            title=f'{page.title} — page settings & SEO',
            active='blog-settings' if slug == 'blog' else company_page_nav_active(slug),
            cancel_url=(reverse('dashboard:blog-layout') if slug == 'blog' else
                        reverse('dashboard:more-tickets-page-editor', args=[slug])),
        ),
    )


def _blog_workspace_active() -> str:
    return 'blog-posts'


BLOG_STATUS_FILTERS = (
    ('', 'All'),
    ('published', 'Published'),
    ('draft', 'Drafts'),
    ('featured', 'Featured'),
    ('no-body', 'Card only'),
)


@admin_required
def blog_post_list(request):
    leave_admin_workspace(request)
    from dashboard.query import apply_search, paginate, querystring

    base = BlogPost.objects.all()
    totals = base.aggregate(
        total=Count('pk'), published=Count('pk', filter=Q(is_published=True)),
        draft=Count('pk', filter=Q(is_published=False)),
        featured=Count('pk', filter=Q(is_featured=True)),
        card_only=Count('pk', filter=Q(content_html='')),
    )
    counts = {'': totals['total'], 'published': totals['published'], 'draft': totals['draft'],
              'featured': totals['featured'], 'no-body': totals['card_only']}
    status = request.GET.get('status', '')
    if status not in counts:
        status = ''
    queryset = base
    if status == 'published':
        queryset = queryset.filter(is_published=True)
    elif status == 'draft':
        queryset = queryset.filter(is_published=False)
    elif status == 'featured':
        queryset = queryset.filter(is_featured=True)
    elif status == 'no-body':
        queryset = queryset.filter(content_html='')
    queryset = apply_search(
        queryset.order_by('-is_featured', '-published_at', 'sort_order', 'id'),
        request,
        ('title', 'slug', 'excerpt', 'category_label', 'topic_label', 'author_name'),
    )
    page_obj = paginate(request, queryset, per_page=24)
    return render(
        request,
        'dashboard/cms/blog_post_list.html',
        _base_context(
            request,
            page_obj=page_obj,
            posts=page_obj.object_list,
            search=request.GET.get('q', '').strip(),
            status=status,
            status_tabs=[(key, label, counts[key]) for key, label in BLOG_STATUS_FILTERS],
            querystring=querystring(request),
            result_count=page_obj.paginator.count,
            page_numbers=list(page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=1)),
            active='blog-drafts' if status == 'draft' else _blog_workspace_active(),
            title='Blog & News',
        ),
    )


def _blog_categories() -> list[dict]:
    from cms.models import PageSection

    extra = (
        PageSection.objects.filter(page__slug='blog', key='articles').values_list('extra', flat=True).first()
        or {}
    )
    categories = extra.get('categories') if isinstance(extra, dict) else []
    return [
        {'label': str(cat.get('label') or ''), 'slug': str(cat.get('slug') or '')}
        for cat in categories or []
        if isinstance(cat, dict) and cat.get('slug')
    ]


def _blog_grid_slot(post: BlogPost | None) -> dict | None:
    """Where a saved post currently appears on /blog (page + card position)."""
    if post is None or not post.pk or not post.is_published:
        return None
    from cms.blog_posts import blog_grid_per_page, featured_blog_post

    featured = featured_blog_post()
    if featured and featured.pk == post.pk:
        return {'featured': True}
    grid = BlogPost.objects.filter(is_published=True)
    if featured:
        grid = grid.exclude(pk=featured.pk)
    # Count preceding cards without loading the entire archive into the editor.
    same_date = Q(published_at=post.published_at)
    newer = Q(published_at__gt=post.published_at) if post.published_at else Q(published_at__isnull=False)
    preceding = newer | (same_date & (Q(sort_order__lt=post.sort_order) | Q(sort_order=post.sort_order, pk__lt=post.pk)))
    index = grid.filter(preceding).count()
    per_page = blog_grid_per_page()
    return {'featured': False, 'page': index // per_page + 1, 'slot': index % per_page + 1, 'per_page': per_page}


@admin_required
def blog_post_edit(request, pk=None):
    leave_admin_workspace(request)
    post = get_object_or_404(BlogPost, pk=pk) if pk else None
    if request.method == 'POST':
        data = request.POST.copy()
        action = data.get('action', '')
        if action == 'publish':
            data['is_published'] = 'on'
        elif action == 'draft':
            data.pop('is_published', None)
        elif post is not None and post.is_published:
            data['is_published'] = 'on'
        else:
            # New articles and existing drafts require an explicit Publish action.
            data.pop('is_published', None)
        form = BlogPostForm(data, request.FILES, instance=post, upload_request=request)
        if form.is_valid():
            saved = form.save()
            _bump_cms_public_cache()
            if action == 'publish':
                messages.success(request, 'Post published. It is live on /blog now.')
            elif saved.is_published:
                messages.success(request, 'Post updated on /blog.')
            else:
                messages.success(request, 'Draft saved. Publish when you are ready.')
            return redirect('dashboard:blog-post-edit', pk=saved.pk)
        messages.error(request, 'Please fix the highlighted fields.')
    else:
        form = BlogPostForm(instance=post, initial={'is_published': False} if post is None else None, upload_request=request)
    live_url = ''
    if post and post.is_published:
        href = post.href or f'/blog/{post.slug}'
        live_url = href if href.startswith('http') else storefront_page_url(href.lstrip('/'))
    return render(
        request,
        'dashboard/cms/blog_post_editor.html',
        _base_context(
            request,
            form=form,
            post=post,
            title=post.title if post else 'New blog post',
            active=_blog_workspace_active() if post else 'blog-post-add',
            modified_at=content_date('cms.blogpost', post.pk) if post else None,
            blog_categories=_blog_categories(),
            grid_slot=_blog_grid_slot(post),
            live_url=live_url,
            storefront_base=storefront_page_url('blog/'),
            media_upload_url=reverse('dashboard:cms-media-upload'),
            today=timezone.localdate(),
        ),
    )


@admin_required
def blog_post_delete(request, pk):
    leave_admin_workspace(request)
    post = get_object_or_404(BlogPost, pk=pk)
    if request.method == 'POST':
        post.delete()
        _bump_cms_public_cache()
        messages.success(request, 'Blog post deleted.')
        return redirect('dashboard:blog-posts')
    return render(
        request,
        'dashboard/cms/confirm_delete.html',
        _base_context(
            request,
            object_label=post.title,
            cancel_url=reverse('dashboard:blog-posts'),
            active=_blog_workspace_active(),
        ),
    )
