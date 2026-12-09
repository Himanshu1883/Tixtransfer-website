"""CMS directories built from actual event participants, without a result cap."""
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from api.models import Category, Event, Performer
from cms.models import SitePage
from dashboard.auth import admin_required
from dashboard.query import paginate, querystring


def participant_rows(kind):
    roots = ('sports',) if kind == 'team' else ('music', 'concert')
    categories = list(Category.objects.values('pk', 'name', 'parent_id'))
    category_ids = {c['pk'] for c in categories if c['name'].strip().casefold() in roots}
    while True:
        descendants = {c['pk'] for c in categories if c['parent_id'] in category_ids}
        if descendants <= category_ids:
            break
        category_ids |= descendants
    scope = Q(category_id__in=category_ids) | Q(tournament__category_id__in=category_ids)
    for root in roots:
        for field in ('parent_category_name', 'category_name', 'tournament__parent_category_name', 'tournament__category_name'):
            scope |= Q(**{field + '__iexact': root})
    events = Event.objects.filter(scope).select_related('performer_a', 'performer_b', 'category', 'tournament').order_by('pk')
    # Resolve raw participant IDs as well as newer foreign-key associations.
    performers = {str(p.pk): p for p in Performer.objects.all()}
    by_name = {}
    for performer in performers.values():
        by_name.setdefault(performer.name.strip().casefold(), []).append(performer)
    rows = {}
    now = timezone.now()
    for event in events.iterator(chunk_size=500):
        seen = set()
        for side in ('a', 'b'):
            performer = getattr(event, 'performer_' + side)
            raw_id = str(getattr(event, 'team_id_' + side) or '').strip()
            name = (getattr(event, 'team_name_' + side) or '').strip()
            if performer is None:
                performer = performers.get(raw_id)
            if performer is None and not raw_id and len(by_name.get(name.casefold(), [])) == 1:
                performer = by_name[name.casefold()][0]
            identity = str(performer.pk) if performer else raw_id or slugify(name)
            if not identity or identity in seen:
                continue
            seen.add(identity)
            name = (performer.name if performer and performer.name else name) or identity
            row = rows.setdefault(identity, {'id': identity, 'title': name, 'image_url': '', 'event_count': 0,
                                            'upcoming_count': 0, 'categories': set(), 'next_date': None})
            row['image_url'] = row['image_url'] or (performer.image if performer else '') or getattr(event, 'team_image_' + side)
            row['event_count'] += 1
            if event.match_date and event.match_date >= now:
                row['upcoming_count'] += 1
                if row['next_date'] is None or event.match_date < row['next_date']:
                    row['next_date'] = event.match_date
            category = event.category.name if event.category else event.category_name
            if category:
                row['categories'].add(category)
    pages = {}
    for page in SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind=kind).order_by('-is_published', 'pk'):
        extra = page.extra or {}
        pages.setdefault(str(extra.get('catalog_id') or extra.get('entity_id') or ''), []).append(page)
    for row in rows.values():
        row['categories'] = sorted(row['categories'])
        row['cms_pages'] = pages.get(row['id'], [])
        row['cms_page'] = next(iter(row['cms_pages']), None)
        row['edit_url'] = reverse('dashboard:entity-page-editor', args=[row['cms_page'].slug]) + ('?preview=1' if kind == 'team' else '') if row['cms_page'] else ''
    return list(rows.values())


def participant_directory_context(request, kind):
    rows = participant_rows(kind)
    stats = {'total': len(rows), 'published': sum(p.is_published for r in rows for p in r['cms_pages']),
             'missing': sum(r['cms_page'] is None for r in rows), 'upcoming': sum(r['upcoming_count'] > 0 for r in rows)}
    search = request.GET.get('q', '').strip()
    status = request.GET.get('status', '')
    if search:
        term = search.casefold()
        rows = [r for r in rows if term in ' '.join([r['title'], r['id'], *r['categories']]).casefold()]
    if status == 'missing':
        rows = [r for r in rows if r['cms_page'] is None]
    elif status in ('published', 'draft'):
        rows = [r for r in rows if any(p.is_published == (status == 'published') for p in r['cms_pages'])]
    else:
        status = ''
    ordering = request.GET.get('ordering', 'events')
    if ordering not in ('name', 'events', 'upcoming'):
        ordering = 'events'
    rows.sort(key=lambda r: ((-r['event_count'] if ordering == 'events' else -r['upcoming_count'] if ordering == 'upcoming' else 0), r['title'].casefold(), r['id']))
    page_obj = paginate(request, rows, per_page=25)
    return {'participant_directory': True, 'team_directory': True, 'rows': page_obj.object_list, 'kind': kind,
            'title': 'Sports team pages' if kind == 'team' else 'Artist pages', 'active': 'sports-team-pages' if kind == 'team' else 'artist-pages',
            'stats': stats, 'search': search, 'status_filter': status, 'ordering': ordering, 'page_obj': page_obj,
            'result_count': page_obj.paginator.count, 'querystring': querystring(request),
            'page_numbers': list(page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=1)),
            'dashboard_today': timezone.localdate()}


@admin_required
@require_POST
@transaction.atomic
def create_participant_page(request):
    kind = request.POST.get('kind')
    if kind not in ('team', 'artist'):
        raise Http404('Unknown participant type')
    row = next((r for r in participant_rows(kind) if r['id'] == request.POST.get('catalog_id')), None)
    if row is None:
        raise Http404('Participant not found in these events')
    page = row['cms_page']
    if page is None:
        from cms.pages.factory import ensure_artist_entity_page, ensure_team_entity_page
        from cms.slugs import unique_slug
        slug = unique_slug(SitePage.objects.all(), (slugify(row['title']) or kind)[:55])
        ensure = ensure_team_entity_page if kind == 'team' else ensure_artist_entity_page
        page = ensure(row['id'], row['title'], slug=slug, image_url=row['image_url'])
        page.is_published = False
        page.save(update_fields=['is_published', 'updated_at'])
        messages.success(request, 'Draft page created. Review the content and SEO before publishing.')
    return redirect('dashboard:entity-page-editor', slug=page.slug)
