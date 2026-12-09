"""Read-only presentation data for the team CMS directory."""
from django.conf import settings
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from api.models import Performer
from cms.catalog.navigation import football_events_filter
from cms.event_lifecycle import upcoming_events
from cms.models import SitePage
from cms.pages.entity_catalog import build_teams_index
from cms.pages.entity_storefront_href import normalize_storefront_href
from dashboard.query import paginate, querystring


def team_directory_context(request):
    catalog = build_teams_index(limit=500)
    pages = SitePage.objects.filter(
        page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind='team',
    )
    # A team can have more than one page (6 Oct 2026 created a second, unrouted page per team).
    # Edit the one the storefront serves: the one with the public URL (`storefront_href`), so
    # dashboard changes reach the site.
    pages_by_id = {}
    for page in pages:
        identity = str(page.extra.get('catalog_id') or page.extra.get('entity_id') or '')
        current = pages_by_id.get(identity)
        if current is None or (
            (page.extra or {}).get('storefront_href') and not (current.extra or {}).get('storefront_href')
        ):
            pages_by_id[identity] = page
    performers = {
        performer.pk: performer
        for performer in Performer.objects.filter(pk__in=[row['id'] for row in catalog])
    }
    rows = []
    for item in catalog:
        identity = str(item['id'])
        page = pages_by_id.get(identity)
        performer = performers.get(identity)
        status = 'published' if page and page.is_published else ('draft' if page else 'missing')
        href = normalize_storefront_href(
            (performer.storefront_href if performer else '')
            or ((page.extra or {}).get('storefront_href') if page else '')
            or item.get('href') or ''
        )
        preview_url = href if href.startswith(('http://', 'https://')) else str(
            getattr(settings, 'FRONTEND_URL', '')
        ).rstrip('/') + href
        rows.append({
            'team_id': identity, 'title': item['title'], 'cms_page': page,
            'slug': page.slug if page else '', 'status': status,
            'event_count': item.get('event_count', 0), 'performer': performer,
            'logo': (performer.image if performer else '') or item.get('image_url', ''),
            'background': (performer.bg_image if performer else '') or item.get('bg_image', ''),
            'country': item.get('country_name', ''),
            'tournament': item.get('tournament_name', ''),
            'preview_url': preview_url if page and page.is_published and href else '',
            'edit_url': reverse('dashboard:entity-page-editor', args=[page.slug]) + '?preview=1' if page
            else reverse('dashboard:team-cms-page', args=[identity]),
        })

    # A fixture appears in two team rows. Count fixtures once for the summary.
    ids = [row['team_id'] for row in rows]
    names = [row['title'] for row in rows]
    fixtures = upcoming_events().filter(football_events_filter()).filter(
        Q(team_id_a__in=ids) | Q(team_id_b__in=ids)
        | Q(team_id_a='', team_name_a__in=names)
        | Q(team_id_b='', team_name_b__in=names),
    ).aggregate(total=Count('pk'), undated=Count('pk', filter=Q(lifecycle_start__isnull=True)))
    stats = {
        'total': len(rows), 'published': sum(row['status'] == 'published' for row in rows),
        'draft': sum(row['status'] == 'draft' for row in rows),
        'missing': sum(row['status'] == 'missing' for row in rows),
        'events': fixtures['total'], 'undated': fixtures['undated'],
        'top_team': min(rows, key=lambda row: (-row['event_count'], row['title'].casefold())) if rows else None,
    }
    missing_teams = sorted((row for row in rows if row['status'] == 'missing'), key=lambda row: row['title'].casefold())
    search = request.GET.get('q', '').strip()
    status = request.GET.get('status', '')
    if status not in ('published', 'draft', 'missing'):
        status = ''
    rows = [row for row in rows if (
        not search or search.casefold() in ' '.join([
            row['title'], row['slug'], row['team_id'], row['country'], row['tournament'],
        ]).casefold()
    ) and (not status or row['status'] == status)]
    ordering = request.GET.get('ordering', 'events')
    if ordering == 'name':
        rows.sort(key=lambda row: (row['title'].casefold(), row['team_id']))
    elif ordering == 'updated':
        rows.sort(key=lambda row: (-(row['cms_page'].updated_at.timestamp() if row['cms_page'] else 0), row['title'].casefold()))
    else:
        ordering = 'events'
        rows.sort(key=lambda row: (-row['event_count'], row['title'].casefold()))
    per_page = request.GET.get('per_page', '10')
    per_page = int(per_page) if per_page in ('10', '25', '50') else 10
    page_obj = paginate(request, rows, per_page=per_page)
    return {
        'rows': page_obj, 'page_obj': page_obj, 'result_count': len(rows),
        'page_numbers': list(page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=1)),
        'querystring': querystring(request), 'per_page': per_page,
        'search': search, 'status': status, 'ordering': ordering,
        'stats': stats, 'missing_teams': missing_teams,
        'dashboard_today': timezone.localdate(), 'team_directory': True,
        'active': 'team-pages', 'title': 'Team pages',
    }
