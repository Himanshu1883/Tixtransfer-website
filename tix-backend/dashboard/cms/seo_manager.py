"""One SEO entry point for every public CMS page and existing storefront route."""
from hashlib import sha256

from django.conf import settings
from django.utils import timezone
from django import forms
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods
from cms.editorial import EditorialError, authorise
from cms.bulk_indexing import preview_bulk_seo, queue_bulk_seo, action_groups, indexing_settings

from cms.models import SitePage
from cms.seo import PAGE_DEFAULTS, plain, seo_settings
from cms.seo_routes import PUBLIC_TYPES, page_path, is_private_path, normalize_path, route_registry
from dashboard.auth import admin_required
from dashboard.query import paginate, querystring
from dashboard.views import _base_context


class RouteSEOForm(forms.Form):
    title = forms.CharField(max_length=255, label='Page name')
    path = forms.RegexField(r'^/[A-Za-z0-9_~%./-]*$', max_length=500, label='Existing storefront path',
                           help_text='For example /privacy-policy. This adds SEO settings; it does not create a new website route.')

    def clean_path(self):
        value = self.cleaned_data['path']
        if value.startswith('//') or '..' in value.split('/') or is_private_path(value):
            raise forms.ValidationError('Use an existing public route, without a query string or fragment.')
        value = normalize_path(value)
        if value in route_registry()['by_path']:
            raise forms.ValidationError('This route already has SEO settings. Find it in the page list.')
        return value


@admin_required
@require_http_methods(['GET', 'POST'])
def seo_manager(request):
    authorise(request.dashboard_user)
    if request.method == 'POST' and request.POST.get('action') == 'bulk_index_apply':
        try:
            job = queue_bulk_seo(request.dashboard_user, request.POST.get('preview_token', ''),
                request.POST.get('reason'), request.POST.get('confirm') == 'on')
            messages.success(request, f'Job {job.pk} queued for {job.total} pages. Track progress in Publishing jobs.')
            return redirect('dashboard:publishing-jobs')
        except EditorialError as exc:
            messages.error(request, str(exc))
        return redirect(request.get_full_path())
    pages = list(SitePage.objects.filter(page_type__in=PUBLIC_TYPES).order_by('title', 'pk'))
    paths = route_registry()['paths']
    frontend = str(getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/')
    stats = {'total': len(pages), 'published': 0, 'missing': 0, 'indexable': 0, 'pending': 0}
    for page in pages:
        config = indexing_settings(page)
        page.indexing_pending = not page.search_index_approved and seo_settings(page.extra, PAGE_DEFAULTS)['index']
        page.public_path = paths.get(page.pk, '')
        page.indexable = bool(page.is_published and config['index'] and page.public_path)
        page.metadata_ready = bool(plain(page.seo_title) and plain(page.seo_description))
        page.schema_enabled = config['schema_enabled']
        page.frontend_url = frontend + page.public_path if frontend and page.public_path and page.is_published else ''
        stats['published'] += page.is_published
        stats['missing'] += not page.metadata_ready
        stats['indexable'] += page.indexable
        stats['pending'] += page.indexing_pending
    stats['ready'] = stats['total'] - stats['missing']
    stats['percent'] = int(stats['ready'] * 100 / stats['total']) if stats['total'] else 0
    search = request.GET.get('q', '').strip()
    kind = request.GET.get('type', '')
    status = request.GET.get('status', '')
    if kind not in PUBLIC_TYPES:
        kind = ''
    if status not in ('draft', 'missing', 'indexable', 'noindex', 'pending'):
        status = ''
    filtered = [page for page in pages if (not search or search.casefold() in f'{page.title} {page.slug} {page.public_path}'.casefold())
                and (not kind or kind == page.page_type)
                and (not status or (status == 'pending' and page.indexing_pending)
                     or (status == 'draft' and not page.is_published)
                     or (status == 'missing' and not page.metadata_ready)
                     or (status == 'indexable' and page.indexable)
                     or (status == 'noindex' and page.is_published and not page.indexable))]
    if request.method == 'POST':
        try:
            if request.POST.get('action') != 'bulk_index_preview':
                raise EditorialError('Choose a bulk SEO action and preview the changes first.')
            scope = request.POST.get('selection_scope')
            if scope == 'all_matching':
                selected = filtered
            elif scope == 'selected':
                ids = request.POST.getlist('page_ids')
                if any(not value.isdigit() for value in ids):
                    raise EditorialError('Choose valid pages from the current results.')
                selected_ids = {int(value) for value in ids}
                selected = [page for page in filtered if page.pk in selected_ids]
                if len(selected) != len(selected_ids):
                    raise EditorialError('Some selected pages no longer match these filters. Select them again.')
            else:
                raise EditorialError('Choose selected pages or all matching pages.')
            preview = preview_bulk_seo(request.dashboard_user, selected,
                request.POST.get('operation'), request.POST.get('operation_value'))
            return render(request, 'dashboard/cms/bulk_indexing_preview.html', _base_context(
                request, title='Review SEO changes', active='seo-manager', workspace=True,
                preview=preview, cancel_url=request.get_full_path(), search=search, kind=kind,
                status_filter=status))
        except EditorialError as exc:
            messages.error(request, str(exc))
    page_obj = paginate(request, filtered, 25)
    return render(request, 'dashboard/cms/seo_manager.html', _base_context(
        request, title='Search & AI SEO', active='seo-manager', pages=page_obj, page_obj=page_obj,
        workspace=True, stats=stats, dashboard_today=timezone.localdate(),
        result_count=page_obj.paginator.count,
        page_numbers=list(page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=1)),
        total=stats['total'], search=search, kind=kind, status_filter=status, querystring=querystring(request),
        bulk_action_groups=action_groups(), selected_operation=request.POST.get('operation', 'disable_indexing'),
        operation_value=request.POST.get('operation_value', ''),
        public_types=[(key, label) for key, label in SitePage.TYPE_CHOICES if key in PUBLIC_TYPES]))


@admin_required
def page_seo_settings(request, pk):
    from dashboard.cms.seo_views import homepage_seo_settings
    page = get_object_or_404(SitePage, pk=pk, page_type__in=PUBLIC_TYPES)
    return homepage_seo_settings(request, page, editor_url=reverse('dashboard:seo-manager'))


@admin_required
def seo_route_add(request):
    form = RouteSEOForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        path = form.cleaned_data['path']
        page, created = SitePage.objects.get_or_create(slug='seo-route-' + sha256(path.encode()).hexdigest()[:24], defaults={
            'title': form.cleaned_data['title'], 'page_type': SitePage.TYPE_CONTENT,
            'extra': {'seo_only': True, 'cms_preserved': True, 'seo': {'public_path': path}},
        })
        messages.success(request, 'SEO settings are ready for this storefront route.')
        return redirect('dashboard:page-seo-settings', pk=page.pk)
    return render(request, 'dashboard/form.html', _base_context(request, title='Add storefront SEO settings',
        active='seo-manager', form=form, cancel_url=reverse('dashboard:seo-manager')))
