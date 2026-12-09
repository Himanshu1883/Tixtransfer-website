from datetime import timedelta

from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from cms.models import NotFoundURL
from cms.not_found import SUGGESTIONS
from dashboard.auth import admin_required
from dashboard.query import apply_search, apply_exact, build_filters, list_context, paginate
from dashboard.views import _base_context


@admin_required
def not_found_urls(request):
    # This workspace tracks broken storefront pages, not internal API probes.
    queryset = NotFoundURL.objects.filter(source='storefront')
    if request.method == 'POST':
        state = request.POST.get('state')
        if state not in dict(NotFoundURL.STATES):
            return HttpResponseBadRequest('Choose a valid status.')
        row = get_object_or_404(queryset, pk=request.POST.get('id') if request.POST.get('id', '').isdigit() else 0)
        NotFoundURL.objects.filter(pk=row.pk).update(state=state, resolved_at=timezone.now() if state == 'resolved' else None)
        messages.success(request, f'URL marked {dict(NotFoundURL.STATES)[state].lower()}.')
        return redirect(request.get_full_path())
    stats = queryset.aggregate(total=Count('pk'), hits=Sum('hits'), open=Count('pk', filter=Q(state='open')),
                               recent=Count('pk', filter=Q(last_seen__gte=timezone.now() - timedelta(hours=24))))
    queryset = apply_search(queryset, request, ['path', 'detail', 'referrer'])
    queryset = apply_exact(queryset, request, {field: field for field in ('cause', 'state')})
    ordering = request.GET.get('ordering', '')
    queryset = queryset.order_by('-hits', '-last_seen') if ordering == 'hits' else queryset.order_by('-last_seen', '-pk')
    page = paginate(request, queryset, per_page=30)
    for row in page:
        row.suggestion = SUGGESTIONS.get(row.cause, SUGGESTIONS['not_found'])
    options = lambda choices: [{'value': value, 'label': label} for value, label in choices]
    filters = build_filters(request, [
        {'name': 'q', 'label': 'Search URLs', 'placeholder': 'URL, cause detail or referring page…'},
        {'name': 'cause', 'label': 'Cause', 'type': 'select', 'options': options(NotFoundURL.CAUSES)},
        {'name': 'state', 'label': 'Status', 'type': 'select', 'options': options(NotFoundURL.STATES)},
        {'name': 'ordering', 'label': 'Order', 'type': 'select', 'options': options([('recent', 'Most recent'), ('hits', 'Most hits')])},
    ])
    return render(request, 'dashboard/cms/not_found_urls.html', _base_context(
        request, title='404 URLs', active='not-found-urls', workspace=True, stats=stats, rows=page,
        **list_context(request, reverse('dashboard:not-found-urls'), filters, page, page.paginator.count)))
