"""City and country detail pages (CMS): the admin lists for /cities/<slug> and /countries/<slug>."""
from django.conf import settings
from django.shortcuts import render

from cms.models import SitePage
from api.models import City, Country
from dashboard.query import apply_search, paginate, querystring
from dashboard.views import _base_context, admin_required

PLACE_LISTS = {
    'city': {'route': 'city-pages', 'title': 'City pages', 'noun': 'city', 'nouns': 'cities'},
    'country': {'route': 'country-pages', 'title': 'Country pages', 'noun': 'country', 'nouns': 'countries'},
}


def _place_cms_pages(request, kind: str):
    config = PLACE_LISTS[kind]
    all_pages = SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind=kind)
    stats = {
        'total': all_pages.count(),
        'catalog_total': (City if kind == 'city' else Country).objects.count(),
        'published': all_pages.filter(is_published=True).count(),
        'draft': all_pages.filter(is_published=False).count(),
    }
    pages = apply_search(all_pages, request, ['title', 'slug'])
    status = request.GET.get('status', '')
    ordering = request.GET.get('ordering', 'title')
    if status in ('published', 'draft'):
        pages = pages.filter(is_published=status == 'published')
    pages = pages.order_by('-updated_at' if ordering == 'updated' else 'title', 'pk')
    page_obj = paginate(request, pages, per_page=25)
    return render(request, 'dashboard/cms/place_pages.html', _base_context(
        request, active=config['route'], team_directory=True, place=config, pages=page_obj, stats=stats,
        search=request.GET.get('q', ''), status=status, ordering=ordering, querystring=querystring(request),
        frontend_base=(getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/') + '/en',
        page_numbers=page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=2),
    ))


@admin_required
def city_cms_pages(request):
    return _place_cms_pages(request, 'city')


@admin_required
def country_cms_pages(request):
    return _place_cms_pages(request, 'country')
