from django.shortcuts import render
from cms.models import SitePage
from dashboard.views import admin_required, _base_context
from dashboard.query import apply_search, paginate, querystring

@admin_required
def venue_cms_pages(request):
    all_pages = SitePage.objects.filter(page_type='entity_detail', extra__entity_kind='venue')
    stats = {'total': all_pages.count(), 'published': all_pages.filter(is_published=True).count(), 'detail': all_pages.filter(extra__venue_view='detail').count(), 'seating': all_pages.filter(extra__venue_view='seating-plan').count()}
    pages = apply_search(all_pages, request, ['title', 'slug'])
    status = request.GET.get('status', '')
    view = request.GET.get('view', '')
    ordering = request.GET.get('ordering', 'title')
    if status in ('published', 'draft'):
        pages = pages.filter(is_published=status == 'published')
    if view in ('detail', 'seating-plan'):
        pages = pages.filter(extra__venue_view=view)
    pages = pages.order_by('-updated_at' if ordering == 'updated' else 'title', 'pk')
    page_obj = paginate(request, pages, per_page=25)
    return render(request, 'dashboard/cms/venue_pages.html', _base_context(request, active='venue-pages', team_directory=True, pages=page_obj, stats=stats, search=request.GET.get('q', ''), status=status, view=view, ordering=ordering, querystring=querystring(request), page_numbers=page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=2)))
