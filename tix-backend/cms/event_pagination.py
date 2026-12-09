"""Catalogue-backed CMS event windows. The display size never caps the available catalogue."""
from copy import deepcopy
from contextvars import ContextVar

_window_identity = ContextVar("cms_window_identity", default=None)
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import ValidationError, NotFound

CONFIG = 'event_display'
EVENT_KEYS = frozenset({'upcoming-events', 'upcoming-fixtures', 'featured-fixtures', 'featured-events',
                       'related-events', 'events', 'trending-events', 'popular-events',
                       'home-tickets', 'away-tickets', 'fixture-matches', 'team-a-fixtures',
                       'team-b-fixtures', 'team-a-home-fixtures', 'team-b-away-fixtures'})
PRIMARY_KEYS = frozenset({'upcoming-events', 'upcoming-fixtures', 'events'})

def role(section):
    return (section.get('extra') or {}).get('template_key') or section.get('key', '')

def is_event_section(section):
    return role(section) in EVENT_KEYS

def settings_for(section):
    extra = section.get('extra') or {}
    config = dict(extra.get(CONFIG) or {})
    # Honour existing section display settings until an editor saves event_display.
    # Fixture lists still use extra.limit as the first-page size when event_display is absent.
    legacy_initial = extra.get('limit_per_tab') if extra.get('tabs') else extra.get('limit')
    if legacy_initial is not None:
        config.setdefault('initial_count', legacy_initial)
    def number(key, default):
        try:return max(1, min(int(config.get(key, default)), 100))
        except (TypeError, ValueError):return default
    return {'initial_count': number('initial_count', 20), 'load_more_count': number('load_more_count', 20)}

def initial_count(section, default=20):
    raw = {'key': section.key, 'extra': section.extra or {}} if section is not None else {}
    return settings_for(raw)['initial_count'] if CONFIG in raw.get('extra', {}) else default

def _positive(query, name, default):
    raw = query.get(name, default)
    try:
        if str(raw).strip() != str(int(raw)):raise ValueError
        value = int(raw)
        if value < 1 or value > 1_000_000_000 or (name.endswith('per_page') and value > 100):raise ValueError
        return value
    except (TypeError, ValueError):
        raise ValidationError({name: 'Use a positive integer' + (' from 1 to 100.' if name.endswith('per_page') else '.')})

def page_window(qs, section, request):
    config = settings_for(section)
    page = _positive(request.query_params, 'events_page', request.query_params.get('page', 1))
    more = _positive(request.query_params, 'events_per_page', request.query_params.get('per_page', config['load_more_count']))
    size = config['initial_count'] if page == 1 else more
    offset = 0 if page == 1 else config['initial_count'] + (page - 2) * more
    if isinstance(qs, list):
        total, rows = len(qs), qs[offset:offset + size]
    else:
        from cms.derived_cache import cached_event_projection
        from django.core.exceptions import EmptyResultSet
        try:
            sql, params = qs.query.sql_with_params()
        except EmptyResultSet:
            sql, params = "EMPTY", ()
        def build():
            total = qs.count()
            ordering = [F('lifecycle_start' if 'lifecycle_start' in qs.query.annotations else 'match_date').asc(nulls_last=True), 'event_id']
            if 'homepage_competition_round' in qs.query.annotations:
                ordering = ['homepage_competition_round', 'homepage_competition_priority'] + ordering
            rows = _window_rows(qs.order_by(*ordering), offset, size)
            return (total, rows), [row.pk for row in rows]
        total, rows = cached_event_projection('page-window',
            [qs.db, _window_identity.get() or [sql, params], offset, size], build)
    if not isinstance(qs, list):
        from cms.catalog.event_cards import remember_event_records
        remember_event_records(rows)
    has_next = offset + len(rows) < total
    def link(number, *, events_only=False):
        params = request.query_params.copy()
        params['events_page'] = str(number)
        params['events_per_page'] = str(more)
        if section.get('key'):
            params['events_section'] = section['key']
        if events_only:
            params['events_only'] = '1'
        return request.path + '?' + params.urlencode()
    return rows, {'total': total, 'page': page, 'per_page': size, 'initial_count': config['initial_count'],
        'load_more_count': more, 'offset': offset, 'returned': len(rows), 'has_next': has_next,
        'next_page': page + 1 if has_next else None, 'next': link(page + 1) if has_next else None,
        'next_events': link(page + 1, events_only=True) if has_next else None,
        'previous': link(page - 1) if page > 1 else None}

def _window_rows(ordered, offset, size):
    """The window's events, fully loaded. The page build and the other sections and tabs of this
    request have usually loaded most of them already (same events, large venue JSON): only the
    window's ids are queried then, and the rest are reused."""
    from api.models import Event
    from cms.catalog.event_cards import CARD_RECORD_RELATIONS, _request_event_records, remember_event_records
    records = _request_event_records()
    if records is None:
        return list(ordered.select_related(*CARD_RECORD_RELATIONS)[offset:offset + size])
    # The same model query with only the key loaded: its annotations, aliases and window-function
    # ranks still filter and order it exactly as before.
    window = ordered.select_related(None).prefetch_related(None).only('event_id')[offset:offset + size]
    ids = [row.event_id for row in window]
    missing = [identity for identity in ids if records.get(identity) is None]
    if missing:
        remember_event_records(Event.objects.filter(event_id__in=missing).select_related(*CARD_RECORD_RELATIONS))
    return [records[identity] for identity in ids if records.get(identity) is not None]


def _section_queryset(page, model):
    """Keep each existing catalogue source's scope, before applying a database window."""
    from django.db.models import Q
    from cms.dynamic_pricing import _scope_events
    from cms.pages.catalogs.homepage import _upcoming_events
    from cms.catalog.event_filters import apply_catalog_extra_to_event_qs, concert_events_filter_q
    extra = page.extra or {}
    kind = extra.get('entity_kind')
    key = role({'key': model.key, 'extra': model.extra})
    # These branches construct their own scope below. Resolving the generic
    # event scope first loaded a fully joined event and then discarded it.
    qs = None if kind in ('event', 'artist', 'city', 'country') else _scope_events(page)
    identity = str(extra.get('catalog_id') or extra.get('entity_id') or '')
    title = str(extra.get('title') or page.title or '').strip()
    if kind in ('city', 'country'):
        match = Q(pk__in=[])
        for name in [title, *(extra.get(f'catalog_{kind}_names') or [])]:
            if isinstance(name, str) and name.strip():
                match |= Q(**{f'{kind}_name__iexact': name.strip()})
        qs = _upcoming_events().filter(match)
    elif kind == 'artist':
        match = Q(match_name__icontains=title) if title else Q(pk__in=[])
        if identity:
            match |= Q(team_id_a=identity) | Q(team_id_b=identity) | Q(performer_a_id=identity) | Q(performer_b_id=identity)
        qs = _upcoming_events().filter(match)
    elif kind == 'team' and key in ('home-tickets', 'away-tickets'):
        from cms.pages.catalogs.event_fixture import _team_q
        qs = qs.filter(_team_q(identity, title, home=key == 'home-tickets')) if identity or title else qs.none()
    elif kind == 'event':
        from cms.pages.catalogs.event_fixture import page_event, _team, _team_q, _same_competition
        from cms.pages.catalogs.entity_detail import _page_event
        event = page_event(page) or _page_event(page)
        qs = _upcoming_events()
        if event is None:
            return qs.none()
        if key == 'fixture-matches':
            match = Q(pk=event.pk)
            if event.match_name:
                match |= Q(match_name=event.match_name)
            qs = qs.filter(match)
        elif key in ('team-a-fixtures', 'team-b-fixtures', 'team-a-home-fixtures', 'team-b-away-fixtures'):
            side = 'a' if key.startswith('team-a') else 'b'
            team_id, name = _team(event, side)
            if not team_id and not name:
                return qs.none()
            home = (side == 'a') if key in ('team-a-home-fixtures', 'team-b-away-fixtures') else None
            qs = qs.filter(_team_q(team_id, name, home=home)).exclude(pk=event.pk)
            if home is not None:
                qs = _same_competition(qs, event)
            elif not qs.exists():
                qs = _upcoming_events().filter(pk=event.pk)
        else:
            qs = qs.exclude(pk=event.pk)
            if event.tournament_id_external or event.tournament_id or event.tournament_name:
                qs = _same_competition(qs, event)
            else:
                qs = qs.filter(category_name=event.category_name) if event.category_name else qs.none()
    if page.page_type in ('category_hub', 'directory'):
        from cms.pages.catalogs.category_hub import resolve_category_hub_catalog_extra
        qs = apply_catalog_extra_to_event_qs(qs, resolve_category_hub_catalog_extra(page, model))
    else:
        qs = apply_catalog_extra_to_event_qs(qs, extra, model.extra)
    from cms.event_lifecycle import upcoming_events
    from cms.editions import page_edition
    from cms.models import EditionEvent
    edition = page_edition(page)
    if edition:
        qs = qs.filter(pk__in=EditionEvent.objects.filter(edition=edition).values('event_id'))
    return upcoming_events(qs)


def _filter_queryset(qs, request):
    from api.filters.events import CmsEventFilterSet
    from cms.api.views import _cms_events_search_q, _cms_events_category_q
    search = (request.query_params.get('search') or request.query_params.get('q') or '').strip()
    category = (request.query_params.get('category') or '').strip()
    if search:
        qs = qs.filter(_cms_events_search_q(search))
    if category:
        qs = qs.filter(_cms_events_category_q(category))
    params = request.query_params.copy()
    params.pop('search', None)
    filters = CmsEventFilterSet(params, queryset=qs)
    if not filters.is_valid():
        raise ValidationError(filters.errors)
    start, end = filters.form.cleaned_data.get('date_from'), filters.form.cleaned_data.get('date_to')
    if start and end and start > end:
        raise ValidationError({'date_to': 'Must be on or after date_from.'})
    return filters.qs


def _curated_queryset(qs, model, tab):
    from django.db.models import Q
    from cms.catalog.curation import catalog_hidden_keys, catalog_deleted_keys, catalog_hidden_slot_keys
    from cms.catalog.event_filters import concert_events_filter_q
    excluded = {key.split(':', 1)[1] for key in catalog_hidden_keys(model.extra) | catalog_deleted_keys(model.extra)
                if key.startswith('event:')}
    overrides = {}
    assigned_tabs = set()
    for item in model.items.all():
        extra = item.extra or {}
        if (extra.get('entity_type') or extra.get('override_entity_type')) != 'event':
            continue
        identity = str(extra.get('catalog_entity_id') or extra.get('entity_id') or '')
        assigned_tabs.update(value for value in (extra.get('tabs') or [extra.get('tab')]) if value)
        if not item.is_visible:
            excluded.add(identity)
        elif extra.get('tabs') or extra.get('tab'):
            overrides[identity] = extra.get('tabs') or [extra['tab']]
    curated_tab = model.key == 'featured-events' and tab in (assigned_tabs | set((model.extra or {}).get('curated_tabs') or []))
    if tab and tab.startswith('tournament:'):
        if curated_tab:
            qs = qs.filter(pk__in=[pk for pk, tabs in overrides.items() if tab in tabs])
        from cms.catalog.event_filters import tournament_events_filter_q
        qs = qs.filter(tournament_events_filter_q([tab.split(':', 1)[1]]))
    if tab and not tab.startswith('tournament:'):
        # Explicit tab assignments win over the automatic sports/concert buckets.
        if curated_tab:
            automatic = Q(pk__in=[])
        elif tab in ('Sports', 'Concerts'):
            music = concert_events_filter_q()
            automatic = music if tab == 'Concerts' else ~music
        elif tab == 'Trending':
            curated_trending = model.key == 'featured-events' and (
                'Trending' in assigned_tabs
                or bool(catalog_deleted_keys(model.extra))
                or bool((model.extra or {}).get('trending_curated'))
            )
            automatic = Q(pk__in=[]) if curated_trending else Q()
        else:
            automatic = Q(pk__in=[])
        assigned = [pk for pk, tabs in overrides.items() if tab in tabs]
        qs = qs.filter((automatic & ~Q(pk__in=list(overrides))) | Q(pk__in=assigned))
        if tab == 'Concerts':
            qs = qs.filter(concert_events_filter_q())
    for slot in catalog_hidden_slot_keys(model.extra):
        key, _, slot_tab = slot.partition('|')
        if key.startswith('event:') and (not tab or slot_tab == tab):
            identity = key.split(':', 1)[1]
            if identity not in overrides:
                excluded.add(identity)
    return qs.exclude(pk__in=excluded) if model.is_visible else qs.none()


def _window_items(page, model, target, request, tab):
    from cms.derived_cache import model_identity
    # Public filters reconstruct time-dependent SQL on each request. Use the exact
    # page/section/filter identity instead; membership is bounded by the 15s TTL.
    identity = [model_identity(page), model_identity(model), target,
        request.path, list(request.query_params.lists()), getattr(request, 'locale', 'en'), tab]
    token = _window_identity.set(identity)
    try:
        return _build_window_items(page, model, target, request, tab)
    finally:
        _window_identity.reset(token)


def _build_window_items(page, model, target, request, tab):
    from cms.catalog.curation import merge_catalog_with_cms_items
    from cms.catalog.event_cards import enrich_event_card_list
    if (model.extra or {}).get('source') == 'cms':
        # A manually curated list must never expand into unrelated catalogue events.
        from cms.catalog.curation import _section_item_to_payload, apply_catalog_hidden
        items = [_section_item_to_payload(item) for item in model.items.all() if item.is_visible] if model.is_visible else []
        for item in items:
            extra = item.get('extra') or {}
            if extra.get('override_entity_type'):
                extra.setdefault('entity_type', extra['override_entity_type'])
        items = apply_catalog_hidden(items, model.extra)
        from cms.catalog.curation import item_entity_ref
        refs = {ref[1] for item in items if (ref := item_entity_ref(item)) and ref[0] == 'event'}
        if refs:
            from cms.pages.catalogs.homepage import _upcoming_events
            allowed = set(_filter_queryset(_upcoming_events().filter(pk__in=refs), request).values_list('pk', flat=True))
            items = [item for item in items if not (ref := item_entity_ref(item)) or ref[0] != 'event' or ref[1] in allowed]
        if request.query_params.get('tickets_available') in ('1', 'true'):
            # Unlinked editorial cards cannot claim confirmed ticket availability.
            items = [item for item in items if (ref := item_entity_ref(item)) and ref[0] == 'event'
                     and ref[1] in (allowed if refs else set())]
        if tab and tab.startswith('tournament:'):
            from cms.catalog.event_filters import tournament_events_filter_q
            from cms.pages.catalogs.homepage import _upcoming_events
            matching = set(_upcoming_events().filter(tournament_events_filter_q([tab.split(':', 1)[1]])).values_list('pk', flat=True))
            items = [item for item in items if (ref := item_entity_ref(item)) and ref[0] == 'event' and ref[1] in matching]
        elif tab:
            items = [item for item in items if tab in ((item.get('extra') or {}).get('tabs') or
                     [(item.get('extra') or {}).get('tab') or target['extra']['tabs'][0]])]
        items, meta = page_window(items, target, request)
    else:
        qs = _curated_queryset(_filter_queryset(_section_queryset(page, model), request), model, tab)
        if page.page_type == 'homepage' and model.key == 'featured-events':
            qs = qs.exclude(match_name__icontains='DO NOT BUY')
        from cms.team_fixture_filters import apply_team_filters, filter_options, supports_fixture_filters
        options = filter_options(_section_queryset(page, model)) if supports_fixture_filters(page) else None
        qs = apply_team_filters(qs, page, request)
        target.setdefault('extra', {})['fixture_filter_options'] = options
        if page.page_type == 'homepage' and model.key == 'featured-events' and tab in ('Trending', 'Sports') and (model.extra or {}).get('event_order') != 'date':
            from cms.homepage_tournament_filters import mixed_competition_events
            qs = mixed_competition_events(qs, model.extra or {})
        rows, meta = page_window(qs, target, request)
        from cms.pages.catalogs.entity_detail import _event_item
        items = [_event_item(event, meta['offset'] + i) for i, event in enumerate(rows)]
        if tab:
            for item in items:
                item['extra']['tab'] = tab
        merged = merge_catalog_with_cms_items(items, model, include_hidden=False)
        by_id = {str((item.get('extra') or {}).get('entity_id')): item for item in merged}
        items = [by_id[str(event.pk)] for event in rows if str(event.pk) in by_id]
    # Overrides contain the editorial assignment, but this response is a window
    # for one specific tab. Do not relabel Sports/tournament copies as Trending.
    if tab:
        for item in items:
            item.setdefault('extra', {})['tab'] = tab
    return enrich_event_card_list(items), meta


def apply_event_pagination(payload, request):
    """Paginate every event section after the page cache, retaining its own catalogue scope."""
    if getattr(request, '_cms_legacy_events_pagination', False):
        return payload
    if not isinstance(payload, dict) or not payload.get('page_type'):
        return payload
    sections = [s for s in payload.get('sections', []) if is_event_section(s)]
    if not sections and 'events' not in payload:
        return payload
    from cms.models import SitePage
    from types import SimpleNamespace
    from cms.section_tabs import section_tab_labels
    page = SitePage.objects.filter(pk=payload.get('id'), is_published=True).first()
    if not page:
        return payload
    from django.db.models import Q
    section_filter = Q(pk__in=[s.get('id') for s in sections])
    if not request.query_params.get('events_section'):
        section_filter |= Q(is_visible=False) & (Q(key__in=PRIMARY_KEYS) | Q(extra__template_key__in=list(PRIMARY_KEYS)))
    models = {model.pk: model for model in page.sections.filter(section_filter).prefetch_related('items')}
    hidden_targets = [{'id': m.pk, 'key': m.key, 'extra': m.extra or {}}
                      for m in models.values() if not m.is_visible and is_event_section({'key': m.key, 'extra': m.extra})
                      and not any(s.get('id') == m.pk for s in sections)]
    sections += hidden_targets
    if not sections:
        return payload
    selected = request.query_params.get('events_section')
    if selected and not any(str(s.get('id')) == selected or s['key'] == selected for s in sections):
        raise ValidationError({'events_section': 'Choose an event section on this page.'})
    primary = next((s for s in sections if role(s) in PRIMARY_KEYS), sections[0])
    out = deepcopy(payload)
    for target in out.get('sections', []) + hidden_targets:
        if not is_event_section(target):
            continue
        model = models.get(target.get('id'))
        if model is None:
            continue
        chosen = (str(target.get('id')) == selected or target['key'] == selected) if selected else target['key'] == primary['key']
        params = request.query_params.copy()
        if not chosen:
            params['events_page'] = '1'
        target.setdefault('extra', {})['event_controls'] = (model.extra or {}).get('event_controls', {})
        target_config = {**target, 'extra': model.extra or {}}
        tabs = section_tab_labels(model.extra)
        if page.page_type == 'homepage' and model.key == 'featured-events':
            from cms.homepage_tournament_filters import tournament_tabs
            configured = tournament_tabs(model.extra or {})
            tabs = list(dict.fromkeys(tabs + [row['key'] for row in configured]))
            target['extra']['tabs'] = tabs
            target['extra']['tab_labels'] = {row['key']: row['label_ar'] if params.get('lang') == 'ar' else row['label'] for row in configured}
            target_config['extra'] = {**target_config['extra'], 'tabs': tabs}
        active = params.get('tab') or params.get('homepage_tab')
        if active and tabs and active not in tabs and chosen:
            raise ValidationError({'tab': 'Choose a tab from this event section.'})
        groups, metadata = {}, {}
        for tab in tabs or ['']:
            tab_params = params.copy()
            if tab:
                tab_params['tab'] = tab
                if active and tab != active:
                    tab_params['events_page'] = '1'
            scoped_request = SimpleNamespace(path=request.path, query_params=tab_params)
            items, meta = _window_items(page, model, target_config, scoped_request, tab)
            groups[tab], metadata[tab] = items, meta
        display_tab = active if active in tabs else (tabs[0] if tabs else '')
        if chosen and metadata[display_tab]['page'] > 1 and not metadata[display_tab]['returned']:
            raise NotFound('This event page does not exist. Follow the returned pagination links.')
        target['items'] = groups[display_tab] if active in tabs else [item for group in groups.values() for item in group]
        target['pagination'] = metadata[display_tab]
        if target_config.get('extra', {}).get('fixture_filter_options') is not None:
            target['extra']['fixture_filter_options'] = target_config['extra']['fixture_filter_options']
        if tabs:
            target.setdefault('extra', {})['items_by_tab'] = groups
            target['extra']['pagination_by_tab'] = metadata
            if active in tabs:
                target['extra']['active_tab'] = active
        if chosen:
            out['events'] = deepcopy(groups[display_tab])
            out['events_pagination'] = deepcopy(metadata[display_tab])
            meta = metadata[display_tab]
            if 'count' in out:
                out.update(count=meta['total'], page=meta['page'], per_page=meta['per_page'])
            if role(target) in PRIMARY_KEYS:
                if out.get('entity'):
                    out['entity']['event_count'] = meta['total']
                if out.get('tournament'):
                    out['tournament']['upcoming_event_count'] = meta['total']
    return out


def events_only_payload(page, request=None):
    """Skip full-page serialization on Show more; emit only eligible event sections."""
    from django.db.models import Q
    sections = list(page.sections.filter(Q(key__in=EVENT_KEYS) | Q(extra__template_key__in=list(EVENT_KEYS)))
                    .only('id', 'page_id', 'key', 'is_visible', 'extra').order_by('sort_order', 'id'))
    selected = request.query_params.get('events_section') if request else None
    if selected:
        sections = [section for section in sections if str(section.pk) == selected or section.key == selected]
        if not sections:
            raise ValidationError({'events_section': 'Choose an event section on this page.'})
    return {'id': page.pk, 'slug': page.slug, 'page_type': page.page_type,
            'extra': {'entity_kind': (page.extra or {}).get('entity_kind', '')},
            'sections': [{'id': s.pk, 'key': s.key, 'is_visible': s.is_visible,
                          'extra': {key: value for key, value in (s.extra or {}).items()
                                    if key in (CONFIG, 'event_controls', 'template_key', 'tabs')}, 'items': []} for s in sections]}
