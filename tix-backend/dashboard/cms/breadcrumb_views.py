"""Content & SEO > Breadcrumbs: change the breadcrumb trail of event, tournament and team pages.

The storefront builds every trail automatically. This workspace lets an admin override it:

* edit one page's whole trail, or put it back to automatic;
* merge edit: apply the same parent steps to many pages at once (selected rows, or every row that
  matches the current search). Each page keeps its own last step.

The override lives in `SitePage.extra['manual_breadcrumbs']` (see cms/pages/manual_breadcrumbs.py).
"""
from urllib.parse import urlencode

from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from api.models import Event
from cms.models import SitePage
from cms.pages.kinds import ENTITY_EVENT, ENTITY_TEAM, ENTITY_TOURNAMENT
from cms.pages.manual_breadcrumbs import (
    MANUAL_KEY,
    BreadcrumbError,
    auto_breadcrumbs,
    clear_manual_breadcrumbs,
    manual_breadcrumbs,
    manual_trail,
    own_href,
    parse_trail_text,
    set_manual_breadcrumbs,
    trail_to_text,
    with_parents,
)
from cms.public_cache import bump_public_cache
from dashboard.auth import admin_required
from dashboard.query import paginate
from dashboard.views import _base_context

KINDS = {
    'events': ('Events', ENTITY_EVENT),
    'tournaments': ('Tournaments', ENTITY_TOURNAMENT),
    'teams': ('Teams', ENTITY_TEAM),
}
MAX_BULK = 500
PER_PAGE = 50


def _kind(value):
    return value if value in KINDS else 'events'


def _entity_pages(entity_kind):
    return SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind=entity_kind)


def _manual_event_ids():
    ids = set()
    for extra in _entity_pages(ENTITY_EVENT).filter(extra__has_key=MANUAL_KEY).values_list('extra', flat=True):
        event_id = str((extra or {}).get('catalog_id') or (extra or {}).get('event_id') or '').strip()
        if event_id:
            ids.add(event_id)
    return ids


def _event_queryset(params):
    queryset = Event.objects.order_by('-match_date', 'match_name')
    term = (params.get('q') or '').strip()
    if term:
        queryset = queryset.filter(Q(match_name__icontains=term) | Q(tournament_name__icontains=term))
    state = params.get('state')
    if state in ('manual', 'auto'):
        manual = _manual_event_ids()
        queryset = queryset.filter(event_id__in=manual) if state == 'manual' else queryset.exclude(event_id__in=manual)
    return queryset


def _page_queryset(entity_kind, params):
    queryset = _entity_pages(entity_kind).order_by('title', 'slug')
    term = (params.get('q') or '').strip()
    if term:
        queryset = queryset.filter(Q(title__icontains=term) | Q(slug__icontains=term))
    state = params.get('state')
    if state == 'manual':
        queryset = queryset.filter(extra__has_key=MANUAL_KEY)
    elif state == 'auto':
        queryset = queryset.exclude(extra__has_key=MANUAL_KEY)
    return queryset


def _event_pages_by_id(event_ids):
    """SitePage per event id, for the events shown or changed."""
    wanted = set(event_ids)
    found = {}
    for page in _entity_pages(ENTITY_EVENT).filter(
        Q(extra__catalog_id__in=wanted) | Q(extra__event_id__in=wanted)
    ):
        extra = page.extra or {}
        event_id = str(extra.get('catalog_id') or extra.get('event_id') or '')
        if event_id in wanted:
            found[event_id] = page
    return found


def _event_page(event, pages=None):
    from cms.pages.factory import ensure_event_entity_page
    existing = (pages or _event_pages_by_id([event.event_id])).get(event.event_id)
    return existing or ensure_event_entity_page(event)


def _event_auto(event):
    from cms.pages.catalogs.event_fixture import build_event_breadcrumbs
    return build_event_breadcrumbs(event)


def _arrows(trail):
    return ' › '.join(step.get('label', '') for step in trail)


def _event_rows(events):
    pages = _event_pages_by_id([event.event_id for event in events])
    rows = []
    for event in events:
        page = pages.get(event.event_id)
        manual = manual_breadcrumbs(page) if page else None
        trail = manual or _event_auto(event)
        rows.append({
            'key': event.pk, 'name': event.match_name or event.event_id,
            'sub': ' · '.join(part for part in (event.tournament_name, str(event.match_date or '')[:10]) if part),
            'trail': trail, 'trail_text': _arrows(trail), 'manual': bool(manual),
            'edit_url': reverse('dashboard:breadcrumb-edit', args=['events', event.pk]),
        })
    return rows


def _page_rows(kind, pages):
    rows = []
    for page in pages:
        manual = manual_breadcrumbs(page)
        trail = manual or auto_breadcrumbs(page)
        rows.append({
            'key': page.pk, 'name': (page.extra or {}).get('title') or page.title, 'sub': f'/{page.slug}',
            'trail': trail, 'trail_text': _arrows(trail), 'manual': bool(manual),
            'edit_url': reverse('dashboard:breadcrumb-edit', args=[kind, page.pk]),
        })
    return rows


def _template_parents(kind, key):
    """The parent steps of one row, to start a merge edit from it."""
    try:
        if kind == 'events':
            event = Event.objects.filter(pk=key).first()
            if event is None:
                return ''
            page = _event_pages_by_id([event.event_id]).get(event.event_id)
            trail = (manual_trail(page) if page else None) or _event_auto(event)
        else:
            page = _entity_pages(KINDS[kind][1]).filter(pk=key).first()
            if page is None:
                return ''
            trail = manual_trail(page) or auto_breadcrumbs(page)
    except (ValueError, TypeError):
        return ''
    return trail_to_text(trail[1:-1], skip_home=False) if len(trail) > 2 else ''


def _apply_parents(kind, ids, params, scope, parents_text):
    """Merge edit. Returns (changed, problems)."""
    try:
        parents = parse_trail_text(parents_text)[1:]
    except BreadcrumbError as error:
        return 0, [str(error)]
    changed, problems = 0, []
    if kind == 'events':
        queryset = _event_queryset(params) if scope == 'filtered' else Event.objects.filter(pk__in=ids)
        events = list(queryset[:MAX_BULK])
        pages = _event_pages_by_id([event.event_id for event in events])
        for event in events:
            try:
                with transaction.atomic():
                    trail = with_parents(_event_auto(event), parents)
                    set_manual_breadcrumbs(_event_page(event, pages), trail)
                changed += 1
            except BreadcrumbError as error:
                problems.append(f'{event.match_name or event.event_id}: {error}')
    else:
        queryset = _page_queryset(KINDS[kind][1], params) if scope == 'filtered' else _entity_pages(KINDS[kind][1]).filter(pk__in=ids)
        for page in queryset[:MAX_BULK]:
            try:
                with transaction.atomic():
                    trail = with_parents(auto_breadcrumbs(page), parents)
                    set_manual_breadcrumbs(page, trail)
                changed += 1
            except BreadcrumbError as error:
                problems.append(f'{page.title}: {error}')
    return changed, problems


def _reset(kind, ids, params, scope):
    changed = 0
    if kind == 'events':
        queryset = _event_queryset(params) if scope == 'filtered' else Event.objects.filter(pk__in=ids)
        events = list(queryset[:MAX_BULK])
        for page in _event_pages_by_id([event.event_id for event in events]).values():
            changed += int(clear_manual_breadcrumbs(page))
    else:
        queryset = _page_queryset(KINDS[kind][1], params) if scope == 'filtered' else _entity_pages(KINDS[kind][1]).filter(pk__in=ids)
        for page in queryset[:MAX_BULK]:
            changed += int(clear_manual_breadcrumbs(page))
    return changed


def _ids(values, kind):
    """Row ids from the form. Page ids are numbers; anything else is ignored."""
    return [value for value in values if value and (kind == 'events' or value.isdigit())][:MAX_BULK]


@admin_required
def breadcrumb_manager(request):
    kind = _kind(request.GET.get('kind') or request.POST.get('kind'))
    source = request.POST if request.method == 'POST' else request.GET
    params = {'q': (source.get('q') or '').strip(), 'state': source.get('state') or ''}
    back = reverse('dashboard:breadcrumb-manager') + '?' + urlencode({'kind': kind, **{k: v for k, v in params.items() if v}})

    if request.method == 'POST':
        action = request.POST.get('action')
        scope = 'filtered' if request.POST.get('scope') == 'filtered' else 'selected'
        ids = _ids(request.POST.getlist('ids'), kind)
        if scope == 'selected' and not ids:
            messages.error(request, 'Select at least one row, or choose "all rows that match".')
        elif action == 'apply':
            changed, problems = _apply_parents(kind, ids, params, scope, request.POST.get('parents', ''))
            if changed:
                bump_public_cache()
                messages.success(request, f'Updated the breadcrumb trail on {changed} page{"s" if changed != 1 else ""}.')
            for problem in problems[:5]:
                messages.error(request, problem)
            if len(problems) > 5:
                messages.error(request, f'{len(problems) - 5} more problems were not shown.')
        elif action == 'reset':
            changed = _reset(kind, ids, params, scope)
            if changed:
                bump_public_cache()
            messages.success(request, f'{changed} page{"s" if changed != 1 else ""} went back to the automatic trail.')
        else:
            messages.error(request, 'Choose what to do with the selected rows.')
        return redirect(back)

    if kind == 'events':
        page_obj = paginate(request, _event_queryset(params), per_page=PER_PAGE)
        rows = _event_rows(list(page_obj.object_list))
    else:
        page_obj = paginate(request, _page_queryset(KINDS[kind][1], params), per_page=PER_PAGE)
        rows = _page_rows(kind, list(page_obj.object_list))
    result_count = page_obj.paginator.count
    parents_text = _template_parents(kind, request.GET['template']) if request.GET.get('template') else ''
    keep = {k: v for k, v in {'kind': kind, **params}.items() if v}
    base = reverse('dashboard:breadcrumb-manager')
    tabs = [{'label': label, 'url': f'{base}?{urlencode({"kind": name})}', 'on': name == kind}
            for name, (label, _entity) in KINDS.items()]
    return render(request, 'dashboard/cms/breadcrumb_manager.html', _base_context(
        request, title='Breadcrumbs', active='breadcrumb-manager', workspace=True, kind=kind, kind_label=KINDS[kind][0],
        tabs=tabs, clear_url=f'{base}?{urlencode({"kind": kind})}',
        rows=rows, page_obj=page_obj, result_count=result_count, search=params['q'], state_filter=params['state'],
        parents_text=parents_text, max_bulk=MAX_BULK, filter_params=params,
        querystring=urlencode(keep), matches_over_limit=result_count > MAX_BULK))


@admin_required
def breadcrumb_edit(request, kind, key):
    kind = _kind(kind)
    list_url = reverse('dashboard:breadcrumb-manager') + '?' + urlencode({'kind': kind})
    event = page = None
    if kind != 'events' and not str(key).isdigit():
        raise Http404('No such page.')
    if kind == 'events':
        event = get_object_or_404(Event, pk=key)
        page = _event_pages_by_id([event.event_id]).get(event.event_id)
        auto = _event_auto(event)
        name = event.match_name or event.event_id
        own = f'/{page.slug}' if page else ''
    else:
        page = get_object_or_404(_entity_pages(KINDS[kind][1]), pk=key)
        auto = auto_breadcrumbs(page)
        name = (page.extra or {}).get('title') or page.title
        own = own_href(page)
    manual = manual_trail(page) if page else None
    text = request.POST.get('trail') if request.method == 'POST' else trail_to_text(manual or auto)
    error = ''

    if request.method == 'POST':
        if request.POST.get('action') == 'reset':
            if page is not None and clear_manual_breadcrumbs(page):
                bump_public_cache()
            messages.success(request, f'{name} now uses the automatic trail.')
            return redirect(list_url)
        try:
            # Check the trail first: an event page is only created once the trail is valid.
            trail = parse_trail_text(text, own_href=own or (auto[-1].get('href') if auto else ''))
            if kind == 'events' and page is None:
                page = _event_page(event)
            set_manual_breadcrumbs(page, trail)
        except BreadcrumbError as problem:
            error = str(problem)
        else:
            bump_public_cache()
            messages.success(request, f'Saved the breadcrumb trail for {name}.')
            return redirect(list_url)

    return render(request, 'dashboard/cms/breadcrumb_edit.html', _base_context(
        request, title=f'Breadcrumbs: {name}', active='breadcrumb-manager', workspace=True, kind=kind,
        item_name=name, auto_trail=auto, auto_text=_arrows(auto), is_manual=bool(manual),
        trail_text=text, error=error, back_url=list_url, auto_lines=trail_to_text(auto)))
