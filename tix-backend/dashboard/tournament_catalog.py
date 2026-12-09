"""Read-only presentation for tournament catalog management."""
from django.db.models import Count, Min, Q
from django.urls import reverse
from django.utils import timezone

from api.models import Event, Tournament
from cms.models import SitePage
from dashboard.filters import apply_tournament_list_filters, tournament_list_filters
from dashboard.query import paginate, querystring


def _cms_pages():
    return SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind='tournament')


def _cms_identity(page):
    return str((page.extra or {}).get('catalog_id') or (page.extra or {}).get('entity_id') or '')


def tournament_catalog_context(request):
    now = timezone.now()
    pages = {_cms_identity(page): page for page in _cms_pages()}
    tournaments = Tournament.objects.select_related('category', 'category__parent').annotate(
        event_count=Count('events'),
        upcoming_count=Count('events', filter=Q(events__match_date__gte=now)),
    )
    stats = Tournament.objects.aggregate(total=Count('pk'), missing_images=Count('pk', filter=Q(tournament_image='') | Q(bg_image='')))
    stats['upcoming'] = Event.objects.filter(tournament__isnull=False, match_date__gte=now).count()
    stats['missing_cms'] = Tournament.objects.exclude(pk__in=pages).count()
    queryset = apply_tournament_list_filters(tournaments, request)
    cms_status = request.GET.get('cms', '')
    if cms_status == 'missing':
        queryset = queryset.exclude(pk__in=pages)
    elif cms_status in ('published', 'draft'):
        queryset = queryset.filter(pk__in=[identity for identity, page in pages.items() if page.is_published == (cms_status == 'published')])
    else:
        cms_status = ''
    events = request.GET.get('events', '')
    if events == 'upcoming':
        queryset = queryset.filter(upcoming_count__gt=0)
    elif events == 'with':
        queryset = queryset.filter(event_count__gt=0)
    elif events == 'without':
        queryset = queryset.filter(event_count=0)
    else:
        events = ''
    images = request.GET.get('images', '')
    if images == 'missing':
        queryset = queryset.filter(Q(tournament_image='') | Q(bg_image=''))
    elif images == 'ready':
        queryset = queryset.exclude(tournament_image='').exclude(bg_image='')
    else:
        images = ''
    ordering = request.GET.get('ordering', 'tournament_name')
    if ordering not in ('tournament_name', '-tournament_name', '-event_count', '-upcoming_count', '-synced_at', 'total_match', '-total_match'):
        ordering = 'tournament_name'
    queryset = queryset.order_by(ordering, 'pk')
    per_page = request.GET.get('per_page', '10')
    per_page = int(per_page) if per_page in ('10', '25', '50') else 10
    page_obj = paginate(request, queryset, per_page=per_page)
    for tournament in page_obj.object_list:
        tournament.cms_page = pages.get(tournament.pk)
        tournament.cms_edit_url = (
            reverse('dashboard:entity-page-editor', args=[tournament.cms_page.slug]) + '?preview=1'
            if tournament.cms_page else reverse('dashboard:tournament-cms-page', args=[tournament.pk])
        )
    return {
        'tournament_catalog': True, 'active': 'tournaments', 'dashboard_today': timezone.localdate(),
        'tournaments': page_obj.object_list, 'page_obj': page_obj, 'stats': stats,
        'filters': [f for f in tournament_list_filters(request) if f['name'] in ('category', 'parent_category')],
        'search': request.GET.get('q', '').strip(), 'cms_status': cms_status, 'events_filter': events,
        'images_filter': images, 'ordering': ordering, 'per_page': per_page,
        'querystring': querystring(request), 'result_count': page_obj.paginator.count,
        'page_numbers': list(page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=1)),
        'filter_values': {key: value for key, value in request.GET.items() if key not in ('page', 'per_page')},
    }


def tournament_editor_context(tournament, form):
    now = timezone.now()
    cms_page = _cms_pages().filter(Q(extra__catalog_id=tournament.pk) | Q(extra__entity_id=tournament.pk)).first()
    form.fields['category'].queryset = form.fields['category'].queryset.select_related('parent')
    categories = {str(category.pk): {'name': category.name, 'parent': category.parent.name if category.parent else ''}
                  for category in form.fields['category'].queryset}
    groups = [
        ('details', 'Tournament details', 'A clear name and category help fans find the right competition.', 'trophy', ('tournament_name', 'category')),
        ('appearance', 'Accent color', 'Used on homepage competition badges. Choose a color or type its six-digit hex code.', 'trophy', ('accent_color_picker', 'accent_color')),
        ('destination', 'Website destination', 'Choose the public URL used by competition cards and navigation.', 'globe', ('storefront_href',)),
        ('catalog', 'Catalog information', 'Reported matches are separate from linked events. Selecting a category updates the category labels when you save.', 'cards', ('total_match', 'category_name', 'parent_category_name')),
        ('checkout', 'Checkout', 'Attendee details for every event in this tournament. Each event can override it.', 'people', ('checkout_attendees',)),
    ]
    return {
        'tournament_catalog_editor': True, 'dashboard_today': timezone.localdate(), 'cms_page': cms_page,
        'cms_edit_url': reverse('dashboard:entity-page-editor', args=[cms_page.slug]) + '?preview=1' if cms_page else reverse('dashboard:tournament-cms-page', args=[tournament.pk]),
        'event_stats': tournament.events.aggregate(total=Count('pk'), upcoming=Count('pk', filter=Q(match_date__gte=now)), next_date=Min('match_date', filter=Q(match_date__gte=now))),
        'field_groups': [{'key': key, 'title': title, 'description': description, 'icon': icon,
                          'fields': [form[name] for name in names]} for key, title, description, icon, names in groups],
        'image_groups': [{'key': key, 'title': title, 'description': description, 'url': form[key], 'upload': form[key + '_upload']}
                         for key, title, description in [('tournament_image', 'Tournament logo', 'A square logo with a clear or transparent background.'), ('bg_image', 'Card background', 'A wide photo that brings the competition to life.')]],
        'category_choices': categories,
    }
