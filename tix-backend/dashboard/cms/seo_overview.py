"""Live Content & SEO overview; reuses existing publication and diagnostic records."""
from django.db.models import Count, Q, Case, When, IntegerField
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET
from cms.editorial import authorise
from cms.models import EditorialRevision, NotFoundURL, SEOIssue, SitePage, SearchConsoleSnapshot, TranslationReview
from cms.seo_routes import PUBLIC_TYPES
from dashboard.auth import admin_required
from dashboard.views import _base_context


@admin_required
@require_GET
def seo_overview(request):
    authorise(request.dashboard_user)
    pages = SitePage.objects.filter(page_type__in=PUBLIC_TYPES).aggregate(
        total=Count('pk'), published=Count('pk', filter=Q(is_published=True)))
    issues = SEOIssue.objects.filter(state='open')
    pending = EditorialRevision.objects.filter(status__in=['draft', 'scheduled', 'paused'])
    misses = NotFoundURL.objects.filter(source='storefront', state='open')
    def url(route, anchor=''):
        return reverse('dashboard:' + route) + anchor
    critical = issues.filter(severity__in=['critical', 'error'])
    high = issues.filter(severity='high')
    snapshots = SearchConsoleSnapshot.objects.filter(page__is_published=True, performance_checked_at__isnull=False)
    latest = snapshots.order_by('-end_date', '-performance_checked_at').first()
    clicks = None
    period = 'No Search Console data yet'
    if latest is not None:
        clicks = 0
        for performance in snapshots.filter(start_date=latest.start_date, end_date=latest.end_date).values_list('performance', flat=True):
            try:
                clicks += max(0, int((performance.get('totals') or {}).get('clicks', 0)))
            except (TypeError, ValueError, AttributeError, OverflowError):
                continue
        period = f'{latest.start_date} – {latest.end_date}'
    metrics = [
        {'icon': 'alert', 'tone': 'red', 'label': 'Critical issues', 'value': critical.count(), 'hint': 'Critical and error-level checks', 'href': url('editorial-workspace', '?view=issues#open-issues')},
        {'icon': 'clock', 'tone': 'amber', 'label': 'High issues', 'value': high.count(), 'hint': 'High-priority checks', 'href': url('editorial-workspace', '?view=issues#open-issues')},
        {'icon': 'page', 'label': 'Pages with blockers', 'value': critical.exclude(page_id=None).values('page_id').distinct().count(), 'hint': f"Of {pages['total']} public CMS pages", 'href': url('editorial-workspace', '?view=issues#open-issues')},
        {'icon': 'globe', 'label': 'Translation backlog', 'value': TranslationReview.objects.exclude(status__in=['approved', 'published', 'stale']).count(), 'hint': 'Translation reviews awaiting approval', 'href': url('editorial-workspace', '#arabic-review')},
        {'icon': 'chart', 'label': 'Organic clicks', 'value': clicks, 'hint': period, 'href': url('search-console')},
    ]
    tools = [
        ('Pages & search appearance', 'Edit titles, descriptions, social previews, indexing and structured data.', 'seo-manager'),
        ('Image SEO & media', 'Manage image titles, alternative text, rights and uploaded files.', 'cms-media'),
        ('Drafts & publishing', 'Review changes, publish, schedule and restore earlier revisions.', 'editorial-workspace'),
        ('Search performance', 'Review imported Search Console data and search opportunities.', 'search-console'),
        ('Internal links', 'Review links between your public pages and find gaps.', 'internal-links'),
        ('Bulk editor', 'Preview changes across pages before applying them.', 'bulk-content'),
    ]
    issue_rows = list(issues.annotate(priority=Case(When(severity__in=['critical', 'error'], then=0), When(severity='high', then=1), default=2, output_field=IntegerField())).order_by('priority', '-last_seen').select_related('page')[:6])
    search_snapshots = SearchConsoleSnapshot.objects.filter(page__is_published=True, performance_checked_at__isnull=False)
    search_count = search_snapshots.count()
    for issue in issue_rows:
        issue.display_kind = issue.kind.split(':', 1)[0].replace('_', ' ').replace('-', ' ').capitalize()
    context = _base_context(request, active='seo-overview', workspace=True, metrics=metrics,
        tools=[{'title': title, 'description': description, 'href': url(route)} for title, description, route in tools],
        seo_issues=issue_rows, storefront_404_count=misses.count(), published_pages=pages['published'],
        search_snapshot_count=search_count,
        pending_count=pending.count(), verified_count=EditorialRevision.objects.filter(status='verified').count(),
        inspected_count=SearchConsoleSnapshot.objects.filter(page__is_published=True, inspection_checked_at__isnull=False).count(),
        recent_revisions=EditorialRevision.objects.select_related('page')[:8])
    return render(request, 'dashboard/cms/seo_overview.html', context)
