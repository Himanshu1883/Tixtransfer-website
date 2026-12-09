from collections import Counter
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET
from cms.editorial import authorise
from cms.models import SitePage, PageLocaleRelease, SEORouteRule
from cms.seo import PAGE_DEFAULTS, seo_settings, site_url
from cms.seo_routes import PUBLIC_TYPES, route_registry, normalize_path
from cms.sitemap_eligibility import sitemap_eligibility, REASONS
from dashboard.auth import admin_required
from dashboard.query import apply_search, paginate, querystring
from dashboard.views import _base_context


@admin_required
@require_GET
def sitemap_workspace(request):
    authorise(request.dashboard_user)
    paths = route_registry()['paths']
    redirects = {normalize_path(path) for path in SEORouteRule.objects.filter(enabled=True).values_list('source_path', flat=True)}
    released = set(PageLocaleRelease.objects.filter(locale='ar',status__in=('published','stale')).values_list('page_id',flat=True))
    pages = apply_search(SitePage.objects.filter(page_type__in=PUBLIC_TYPES).only('id','title','slug','extra','is_published').order_by('title','id'), request, ['title','slug'])
    rows = []
    stats = Counter()
    selected = request.GET.get('status','')
    for page in pages:
        reason, url = sitemap_eligibility(page, seo_settings(page.extra,PAGE_DEFAULTS), paths.get(page.pk,''),redirects)
        stats[reason] += 1
        arabic = page.pk in released
        if selected and selected != reason and not (selected == 'arabic-pending' and not arabic):
            continue
        rows.append({'page':page,'reason':REASONS[reason],'included':reason=='included','url':url,'arabic':arabic,
            'seo_url':reverse('dashboard:page-seo-settings',args=[page.pk]),
            'release_url':reverse('dashboard:release-readiness')+'?page_id='+str(page.pk)})
    page_obj = paginate(request, rows, 30)
    return render(request,'dashboard/cms/sitemap_workspace.html',_base_context(request,
        title='Sitemaps',active='sitemap-workspace',workspace=True,rows=page_obj.object_list,page_obj=page_obj,
        querystring=querystring(request),search=request.GET.get('q',''),selected=selected,reasons=REASONS.items(),
        included=stats['included'],excluded=sum(stats.values())-stats['included'],site_url=site_url()))
