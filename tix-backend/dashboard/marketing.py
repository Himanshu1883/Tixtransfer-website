"""Catalog, content and SEO workspace for marketing; no checkout data is read."""
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from api.models import Category, City, Country, Event, Performer, Tournament, Venue
from cms.models import CmsMediaAsset, PageSection, SectionItem, SitePage
from cms.seo import PAGE_DEFAULTS, plain, seo_settings
from cms.seo_readiness import page_readiness
from cms.seo_routes import PUBLIC_TYPES, route_registry
from dashboard.query import paginate, querystring


def _editor_url(page):
    if (page.extra or {}).get('seo_only'):
        return reverse('dashboard:page-seo-settings', args=[page.pk])
    if page.page_type == SitePage.TYPE_HOMEPAGE:
        return reverse('dashboard:homepage')
    if page.page_type == SitePage.TYPE_CONTENT:
        return reverse('dashboard:company-page-editor', args=[page.slug])
    if page.page_type == SitePage.TYPE_ENTITY_DETAIL:
        return reverse('dashboard:entity-page-editor', args=[page.slug]) + '?preview=1'
    editors = {'football-tickets':'football-tickets', 'sports-tickets':'sports-tickets', 'music-show-tickets':'music-show-tickets',
               'more-tickets':'more-tickets', 'football-teams':'football-teams', 'football-tournaments':'football-tournaments',
               'artists':'artists-directory', 'venues':'venues-page', 'cities':'cities-page', 'countries':'countries-page'}
    return reverse('dashboard:' + editors[page.slug]) if page.slug in editors else reverse('dashboard:page-seo-settings', args=[page.pk])


def marketing_context(request):
    now = timezone.now()
    today = timezone.localdate(now)
    window = request.GET.get('window', '30')
    window = int(window) if window in ('7', '30', '90') else 30
    upcoming = Event.objects.filter(match_date__gte=now, match_date__lt=now + timedelta(days=window)).order_by('match_date', 'pk')
    categories = Category.objects.aggregate(total=Count('pk'), parents=Count('pk', filter=Q(parent__isnull=True)))
    stats = {'categories':categories['total'], 'parents':categories['parents'], 'subcategories':categories['total']-categories['parents'],
             'tournaments':Tournament.objects.count(), 'events':Event.objects.count(), 'upcoming':upcoming.count(),
             'venues':Venue.objects.count(), 'performers':Performer.objects.count(), 'cities':City.objects.count(),
             'countries':Country.objects.count(), 'media':CmsMediaAsset.objects.count()}
    cards = [
        ('Categories', stats['categories'], f"{stats['parents']} parent · {stats['subcategories']} subcategories", 'layers', 'orange', 'categories'),
        ('Tournaments', stats['tournaments'], 'All catalog competitions', 'trophy', 'blue', 'tournaments'),
        ('Events', stats['events'], f"{stats['upcoming']} in the next {window} days", 'calendar', 'green', 'events'),
        ('Teams & performers', stats['performers'], 'Teams, artists and participants', 'people', 'red', 'performers'),
        ('Venues', stats['venues'], f"{stats['cities']} cities · {stats['countries']} countries", 'pin', 'purple', 'venues'),
        ('Media assets', stats['media'], 'Images and files in your library', 'document', 'blue', 'cms-media'),
    ]
    # Resolve storefront paths in bounded catalog queries, then inspect lightweight metadata.
    paths = route_registry()['paths']
    pages = list(SitePage.objects.filter(page_type__in=PUBLIC_TYPES).annotate(section_count=Count('sections')).order_by('-updated_at', '-pk'))
    homepage = next((page for page in pages if page.page_type == 'homepage'), None)
    summary = {'total':len(pages), 'published':0, 'draft':0, 'missing':0, 'indexable':0, 'schema':0, 'metadata_ready':0}
    breakdown = {}
    frontend = str(getattr(settings, 'FRONTEND_URL', '')).rstrip('/')
    for page in pages:
        config = seo_settings(page.extra, PAGE_DEFAULTS)
        page.public_path = paths.get(page.pk, '')
        page.frontend_url = frontend + page.public_path if frontend and page.public_path and page.is_published else ''
        page.editor_url = _editor_url(page)
        page.metadata_ready = bool(plain(page.seo_title) and plain(page.seo_description))
        page.indexable = bool(page.is_published and config['index'] and page.public_path)
        summary['published' if page.is_published else 'draft'] += 1
        summary['metadata_ready' if page.metadata_ready else 'missing'] += 1
        summary['indexable'] += page.indexable
        summary['schema'] += bool(page.indexable and config['schema_enabled'])
        breakdown[page.page_type] = breakdown.get(page.page_type, 0) + 1
    summary['metadata_percent'] = int(summary['metadata_ready'] * 100 / summary['total']) if summary['total'] else 0
    section_stats = PageSection.objects.filter(page__page_type__in=PUBLIC_TYPES).aggregate(
        total=Count('pk'), visible=Count('pk', filter=Q(is_visible=True)))
    summary.update({'sections':section_stats['total'], 'visible_sections':section_stats['visible'],
                    'hidden_sections':section_stats['total']-section_stats['visible']})
    search = request.GET.get('q', '').strip()
    page_status = request.GET.get('page_status', '')
    if page_status not in ('published', 'draft', 'missing', 'indexable'):
        page_status = ''
    page_type = request.GET.get('page_type', '')
    if page_type not in PUBLIC_TYPES:
        page_type = ''
    filtered = [page for page in pages if (not search or search.casefold() in f'{page.title} {page.slug} {page.public_path}'.casefold())
                and (not page_type or page.page_type == page_type)
                and (not page_status or (page_status == 'published' and page.is_published)
                     or (page_status == 'draft' and not page.is_published)
                     or (page_status == 'missing' and not page.metadata_ready)
                     or (page_status == 'indexable' and page.indexable))]
    page_obj = paginate(request, filtered, per_page=12)
    readiness = None
    if homepage:
        sections = list(homepage.sections.all())
        items = list(SectionItem.objects.filter(section__page=homepage))
        readiness = page_readiness(homepage, sections, items)
    tools = [
        ('Homepage', 'Arrange sections and featured content', 'home', 'homepage'),
        ('Company & help pages', 'About, contact, FAQs and more', 'document', 'company-pages'),
        ('Tournament pages', 'Competition content and SEO', 'trophy', 'tournament-pages'),
        ('Team pages', 'Sports team content and SEO', 'people', 'team-pages'),
        ('Artist pages', 'Music and concert participants', 'people', 'entity-pages'),
        ('Event pages', 'Editorial content for each event', 'calendar', 'event-pages'),
        ('Popular tournaments', 'Curate homepage competitions', 'trophy', 'popular-tournaments'),
        ('Popular teams', 'Manage featured team cards', 'people', 'popular-teams'),
        ('Common sections', 'Reuse content across pages', 'layers', 'common-sections'),
        ('Topbar', 'Navigation and header links', 'layers', 'topbar'),
        ('Footer', 'Footer menus and site information', 'document', 'footer'),
        ('Search & AI SEO', 'Manage every page’s search settings', 'globe', 'seo-manager'),
    ]
    return {
        'stats':stats, 'marketing_dashboard':True, 'workspace':True, 'active':'dashboard', 'dashboard_today':today,
        'marketing_cards':[{'label':label,'value':f'{value:,}','note':note,'icon':icon,'color':color,'url':reverse('dashboard:'+url)} for label,value,note,icon,color,url in cards],
        'content_summary':summary, 'homepage_readiness':readiness, 'homepage_page':homepage,
        'page_breakdown':[{'key':key,'label':dict(SitePage.TYPE_CHOICES)[key],'count':count} for key,count in breakdown.items()],
        'content_tools':[{'title':title,'description':description,'icon':icon,'url':reverse('dashboard:'+url)+('?kind=artist' if url=='entity-pages' else '')} for title,description,icon,url in tools],
        'upcoming_events':list(upcoming[:6]), 'window':window, 'window_choices':(7,30,90),
        'upcoming_url':reverse('dashboard:events')+'?'+urlencode({'match_after':today.isoformat(),'match_before':(today+timedelta(days=window)).isoformat(),'ordering':'match_date'}),
        'page_obj':page_obj, 'pages':page_obj.object_list, 'page_numbers':list(page_obj.paginator.get_elided_page_range(page_obj.number,on_each_side=1)),
        'result_count':len(filtered), 'search':search, 'page_status':page_status, 'page_type':page_type,
        'public_types':[(key,label) for key,label in SitePage.TYPE_CHOICES if key in PUBLIC_TYPES],
        'querystring':querystring(request), 'frontend_url':frontend,
    }
