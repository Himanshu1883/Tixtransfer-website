"""Presentation and filtering for tournament CMS page management."""
from django.conf import settings
from django.db.models import Count
from django.urls import reverse
from django.utils import timezone

from api.models import Tournament
from cms.models import SitePage
from cms.pages.tournament_slug import tournament_public_href
from dashboard.query import paginate, querystring


def tournament_directory_context(request, music=False):
    pages = SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind='tournament').annotate(section_count=Count('sections'))
    by_id = {str((page.extra or {}).get('catalog_id') or (page.extra or {}).get('entity_id') or ''): page for page in pages}
    rows = []
    tournaments = Tournament.objects.select_related('category').annotate(event_count=Count('events')).order_by('tournament_name', 'tournament_id')
    if music:
        from cms.pages.music_category_pages import categories
        tournaments = tournaments.filter(category__in=categories())
    for tournament in tournaments:
        page = by_id.get(tournament.pk)
        status = 'published' if page and page.is_published else ('draft' if page else 'missing')
        path = tournament_public_href(tournament, page.slug) if page else tournament.storefront_href
        rows.append({'tournament':tournament, 'title':tournament.tournament_name or 'Unnamed tournament', 'cms_page':page,
                     'sport':tournament.parent_category_name or (tournament.category.name if tournament.category else '') or tournament.category_name,
                     'status':status, 'event_count':tournament.event_count, 'path':path,
                     'preview_url':str(getattr(settings,'FRONTEND_URL','')).rstrip('/') + path if page and path else '',
                     'edit_url':reverse('dashboard:entity-page-editor',args=[page.slug]) + '?preview=1' if page else reverse('dashboard:tournament-cms-page',args=[tournament.pk])})
    if music:
        from api.models import Event
        for page in SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind='artist').annotate(section_count=Count('sections')):
            path = '/' + page.slug
            title = str((page.extra or {}).get('title') or page.title)
            rows.append({'tournament':None, 'title':title, 'cms_page':page, 'sport':'Music & Shows',
                         'status':'published' if page.is_published else 'draft',
                         'event_count':Event.objects.filter(match_name__icontains=title, match_date__gte=timezone.now()).count(),
                         'path':path, 'preview_url':str(getattr(settings,'FRONTEND_URL','')).rstrip('/') + '/en' + path,
                         'edit_url':reverse('dashboard:entity-page-editor',args=[page.slug]) + '?preview=1'})
    stats = {'total':len(rows), 'published':sum(row['status']=='published' for row in rows),
             'missing':sum(row['status']=='missing' for row in rows), 'draft':sum(row['status']=='draft' for row in rows)}
    sports = sorted({row['sport'] for row in rows if row['sport']})
    missing = [row for row in rows if row['status']=='missing']
    search = request.GET.get('q','').strip()
    status = request.GET.get('status','')
    if status == 'hidden':
        status = 'draft'
    sport = request.GET.get('sport','')
    events = request.GET.get('events','')
    rows = [row for row in rows if (not search or search.casefold() in ' '.join([row['title'],str(getattr(row['tournament'], 'pk', '')),row['cms_page'].slug if row['cms_page'] else '',row['path'] or '']).casefold())
            and (status not in ('published','draft','missing') or row['status']==status)
            and (not sport or row['sport']==sport)
            and (events not in ('with','without') or bool(row['event_count']) == (events=='with'))]
    ordering = request.GET.get('ordering','name')
    if ordering in ('updated','oldest'):
        rows.sort(key=lambda row: row['cms_page'].updated_at.timestamp() if row['cms_page'] else 0, reverse=ordering=='updated')
    else:
        ordering = 'name'
        # Artist pages have no tournament; retain them with a stable page tie-breaker.
        rows.sort(key=lambda row: (
            row['title'].casefold(),
            ('tournament', str(row['tournament'].pk)) if row['tournament'] is not None
            else ('artist', str(row['cms_page'].pk)),
        ))
    try:
        per_page = int(request.GET.get('per_page','10'))
    except ValueError:
        per_page = 10
    if per_page not in (10,25,50):
        per_page = 10
    page_obj = paginate(request, rows, per_page=per_page)
    return {'rows':page_obj, 'page_obj':page_obj, 'querystring':querystring(request), 'result_count':len(rows),
            'page_numbers':list(page_obj.paginator.get_elided_page_range(page_obj.number,on_each_side=2,on_ends=1)),
            'search':search,'status':status,'sport':sport,'events':events,'ordering':ordering,'per_page':per_page,
            'stats':stats,'sports':sports,'missing_tournaments':missing,'dashboard_today':timezone.localdate(),
            'tournament_directory':True,
            'directory_route':'dashboard:music-tournament-pages' if music else 'dashboard:tournament-pages',
            'active':'music-tournament-pages' if music else 'tournament-pages',
            'title':'Music & show tournament pages (CMS)' if music else 'Tournament pages (CMS)'}
