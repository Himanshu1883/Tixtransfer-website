"""SEO > URL redirects: list, add, edit and remove rows of the `url_redirects` table.

The table and its rows come from the previous admin and are shown as they are.
"""
from urllib.parse import urlsplit

from django import forms
from django.conf import settings
from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from cms.models import UrlRedirect
from cms.redirects import redirects_changed
from dashboard.auth import admin_required
from dashboard.query import apply_search, paginate, querystring
from dashboard.views import _base_context

STATUS_CHOICES = [(301, '301 · Permanent'), (302, '302 · Temporary'),
                  (307, '307 · Temporary, preserve method'), (308, '308 · Permanent, preserve method'),
                  (404, '404 · Not found'), (410, '410 · Gone')]
REMOVAL_CODES = (404, 410)


def _own_hosts():
    host = (urlsplit(getattr(settings, 'FRONTEND_URL', '')).hostname or '').lower()
    return {name for name in (host, '1boxoffice.com', 'www.1boxoffice.com') if name}


def _as_path(value):
    """Accept a pasted storefront link (https://<site>/en/x) as its path (/en/x)."""
    value = (value or '').strip()
    parsed = urlsplit(value)
    if parsed.scheme in ('http', 'https') and (parsed.hostname or '').lower() in _own_hosts():
        value = parsed.path or '/'
        if parsed.query:
            value += '?' + parsed.query
    return value


def _check_path(value):
    if not value.startswith('/') or value.startswith('//') or any(c.isspace() for c in value):
        raise forms.ValidationError('Use a path on this site that starts with /, such as /en/old-page.')
    return value


class RedirectForm(forms.ModelForm):
    status_code = forms.TypedChoiceField(coerce=int, choices=STATUS_CHOICES, initial=301, label='Status code')

    class Meta:
        model = UrlRedirect
        fields = ['source_url', 'target_url', 'status_code', 'status', 'sitemap_status']
        labels = {'source_url': 'Source URL', 'target_url': 'Target URL',
                  'status': 'Status', 'sitemap_status': 'Show sitemap'}
        widgets = {'source_url': forms.TextInput(attrs={'placeholder': '/en/old-page-tickets'}),
                   'target_url': forms.TextInput(attrs={'placeholder': '/en/new-page-tickets'})}

    def clean_source_url(self):
        return _check_path(_as_path(self.cleaned_data['source_url']))

    def clean_target_url(self):
        value = _as_path(self.cleaned_data.get('target_url'))
        return _check_path(value) if value else ''

    def clean(self):
        data = super().clean()
        source, target, code = data.get('source_url'), data.get('target_url'), data.get('status_code')
        if code in REMOVAL_CODES:
            data['target_url'] = ''
        elif source and not target and 'target_url' not in self.errors:
            self.add_error('target_url', 'Enter the target URL, or choose 404 / 410 to remove the page.')
        elif source and target and source.rstrip('/') == target.rstrip('/'):
            self.add_error('target_url', 'A URL cannot redirect to itself.')
        if source and 'source_url' not in self.errors:
            duplicate = UrlRedirect.objects.filter(source_url=source).exclude(pk=self.instance.pk)
            self.duplicate = duplicate.order_by('-id').first()
            if self.duplicate:
                self.add_error('source_url', 'A redirect for this source URL already exists.')
        return data


@admin_required
def url_redirects(request):
    if request.method == 'POST':
        row = UrlRedirect.objects.filter(pk=request.POST.get('id') if request.POST.get('id', '').isdigit() else 0).first()
        if request.POST.get('action') != 'delete' or row is None:
            messages.error(request, 'Choose a redirect to remove.')
        else:
            row.delete()
            redirects_changed()
            messages.success(request, f'Removed the redirect for {row.source_url}.')
        return redirect(request.get_full_path())

    rows = UrlRedirect.objects.all()
    stats = rows.aggregate(total=Count('pk'), active=Count('pk', filter=Q(status=True)),
                           inactive=Count('pk', filter=Q(status=False)),
                           in_sitemap=Count('pk', filter=Q(sitemap_status=True)))
    rows = apply_search(rows, request, ['source_url', 'target_url'])
    code = request.GET.get('status_code', '')
    if code.isdigit():
        rows = rows.filter(status_code=int(code))
    state = request.GET.get('state', '')
    if state in ('active', 'inactive'):
        rows = rows.filter(status=state == 'active')
    sitemap = request.GET.get('sitemap', '')
    if sitemap in ('yes', 'no'):
        rows = rows.filter(sitemap_status=sitemap == 'yes')
    page = paginate(request, rows.order_by('-id'), per_page=25)
    return render(request, 'dashboard/cms/url_redirects.html', _base_context(
        request, title='URL redirects', active='url-redirects', workspace=True, stats=stats, rules=page,
        page_obj=page, result_count=page.paginator.count, querystring=querystring(request),
        search=request.GET.get('q', ''), status_filter=code, state_filter=state, sitemap_filter=sitemap,
        status_choices=STATUS_CHOICES))


@admin_required
def url_redirect_edit(request, pk=None):
    row = get_object_or_404(UrlRedirect, pk=pk) if pk else None
    form = RedirectForm(request.POST or None, instance=row)
    if request.method == 'POST' and form.is_valid():
        saved = form.save(commit=False)
        if row is None:
            saved.add_by = request.dashboard_user.pk
        saved.save()
        redirects_changed()
        messages.success(request, 'URL redirect saved.' if row else 'URL redirect added.')
        return redirect('dashboard:url-redirects')
    title = 'Edit URL redirect' if row else 'Add URL redirect'
    return render(request, 'dashboard/cms/url_redirect_form.html', _base_context(
        request, title=title, active='url-redirects', workspace=True, form=form,
        duplicate=getattr(form, 'duplicate', None), back_url=reverse('dashboard:url-redirects')))
