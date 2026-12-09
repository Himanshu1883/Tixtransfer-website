from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.db.models import Q
from cms.models import SitePage, SEOIssue
from cms.internal_links import scan_page_links, editorial_graph
from cms.editorial import authorise
from cms.seo_routes import PUBLIC_TYPES
from dashboard.auth import admin_required
from dashboard.views import _base_context
from dashboard.query import paginate

@admin_required
def internal_links(request):
    authorise(request.dashboard_user)
    if request.method=='POST':
        identifier=request.POST.get('page_id','')
        page=SitePage.objects.filter(pk=identifier).first() if identifier.isdigit() else None
        if page:
            report=scan_page_links(page, detailed=True)
            if 'application/json' in request.headers.get('Accept',''):
                response=JsonResponse({'data': report})
                response['Cache-Control']='no-store'
                return response
            messages.success(request,f"Checked {report['total']} links. {report['summary']['review']} need review.")
        if not page and 'application/json' in request.headers.get('Accept',''):
            return JsonResponse({'error': {'message': 'Page not found.'}}, status=404)
        if not page:
            messages.error(request, 'Choose an existing page to check its internal links.')
        return redirect(request.get_full_path())
    search=request.GET.get('q','').strip()
    pages=SitePage.objects.filter(page_type__in=PUBLIC_TYPES)
    if search:pages=pages.filter(Q(title__icontains=search)|Q(slug__icontains=search))
    graph=editorial_graph()
    graph['pages']=[row for row in graph['pages'] if not search or search.lower() in (row['page'].title+' '+row['page'].slug).lower()][:100]
    paged=paginate(request,pages.order_by('title'))
    return render(request,'dashboard/cms/internal_links.html',_base_context(request,
        title='Internal links',active='internal-links',workspace=True,search=search,pages=paged,graph=graph,
        issues=SEOIssue.objects.filter(kind__in=['internal_link_review','arabic_link_missing']).exclude(state='resolved').select_related('page')[:100]))
