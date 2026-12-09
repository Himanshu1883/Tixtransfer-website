from __future__ import annotations

from django.core.cache import cache

from api.models import Category, Event, Tournament, User, Venue
from dashboard.query import build_filters, integer_filter_value

_TOURNAMENT_FILTER_OPTIONS_CACHE = 'dashboard:filter:tournament_options:v2'
_TOURNAMENT_FILTER_OPTIONS_TTL = 300
_TOURNAMENT_FILTER_OPTIONS_LIMIT = 2500
_DISTINCT_FILTER_VALUE_LIMIT = 400


def _category_options(parents_only=False):
    qs = Category.objects.order_by('name')
    if parents_only:
        qs = qs.filter(parent__isnull=True)
    return [{'value': str(row.pk), 'label': row.name} for row in qs]


def _parent_category_options():
    return _category_options(parents_only=True)


def _tournament_options():
    cached = cache.get(_TOURNAMENT_FILTER_OPTIONS_CACHE)
    if cached is not None:
        return cached
    options = [
        {'value': row.pk, 'label': row.tournament_name or row.pk}
        for row in Tournament.objects.order_by('tournament_name').only('tournament_id', 'tournament_name')[
            :_TOURNAMENT_FILTER_OPTIONS_LIMIT
        ]
    ]
    cache.set(_TOURNAMENT_FILTER_OPTIONS_CACHE, options, _TOURNAMENT_FILTER_OPTIONS_TTL)
    return options


def invalidate_tournament_filter_options_cache() -> None:
    cache.delete(_TOURNAMENT_FILTER_OPTIONS_CACHE)


def _distinct_values(queryset, field: str, limit: int = _DISTINCT_FILTER_VALUE_LIMIT):
    return [
        {'value': value, 'label': value}
        for value in queryset.exclude(**{field: ''})
        .order_by(field)
        .values_list(field, flat=True)
        .distinct()[:limit]
        if value
    ]


def _distinct_event_values(field, queryset=None):
    qs = queryset if queryset is not None else Event.objects.all()
    return _distinct_values(qs, field)


def _venue_options_from_events(event_qs, limit: int = _DISTINCT_FILTER_VALUE_LIMIT):
    venue_ids = list(
        event_qs.exclude(venue_id__isnull=True).order_by().values_list('venue_id', flat=True).distinct()[:limit]
    )
    if not venue_ids:
        return []
    return [
        {'value': row.pk, 'label': row.name or row.pk}
        for row in Venue.objects.filter(pk__in=venue_ids).order_by('name').only('pk', 'name')
    ]


def _distinct_tournament_values(field):
    return [
        {'value': value, 'label': value}
        for value in Tournament.objects.exclude(**{field: ''})
        .order_by(field)
        .values_list(field, flat=True)
        .distinct()
        if value
    ]


def _venue_country_options():
    return [
        {'value': value, 'label': value}
        for value in Venue.objects.exclude(country_name='')
        .order_by('country_name')
        .values_list('country_name', flat=True)
        .distinct()
        if value
    ]


def _venue_city_options():
    return [
        {'value': value, 'label': value}
        for value in Venue.objects.exclude(city_name='')
        .order_by('city_name')
        .values_list('city_name', flat=True)
        .distinct()
        if value
    ]


def _ordering_options(pairs):
    return [{'value': value, 'label': label} for value, label in pairs]


def category_list_filters(request):
    specs = [
        {
            'name': 'q',
            'label': 'Search',
            'type': 'search',
            'placeholder': 'Name, slug, external id…',
        },
        {
            'name': 'type',
            'label': 'Type',
            'type': 'select',
            'options': [
                {'value': 'parent', 'label': 'Parent only'},
                {'value': 'sub', 'label': 'Subcategory only'},
            ],
        },
        {
            'name': 'parent',
            'label': 'Parent category',
            'type': 'select',
            'options': _parent_category_options(),
        },
        {
            'name': 'ordering',
            'label': 'Sort',
            'type': 'select',
            'options': _ordering_options(
                [
                    ('name', 'Name A–Z'),
                    ('-name', 'Name Z–A'),
                    ('-synced_at', 'Recently synced'),
                    ('synced_at', 'Oldest synced'),
                ]
            ),
        },
    ]
    return build_filters(request, specs)


def tournament_list_filters(request):
    specs = [
        {
            'name': 'q',
            'label': 'Search',
            'type': 'search',
            'placeholder': 'Tournament, category, parent…',
        },
        {
            'name': 'category',
            'label': 'Subcategory',
            'type': 'select',
            'options': _category_options(),
        },
        {
            'name': 'parent_category',
            'label': 'Parent category',
            'type': 'select',
            'options': _distinct_tournament_values('parent_category_name'),
        },
        {
            'name': 'ordering',
            'label': 'Sort',
            'type': 'select',
            'options': _ordering_options(
                [
                    ('tournament_name', 'Name A–Z'),
                    ('-tournament_name', 'Name Z–A'),
                    ('-total_match', 'Most matches'),
                    ('total_match', 'Fewest matches'),
                    ('-synced_at', 'Recently synced'),
                ]
            ),
        },
    ]
    return build_filters(request, specs)


def event_list_filters(request, scope_queryset=None, lock_tournament: Tournament | None = None):
    """
    Build event list filter fields.

    ``scope_queryset`` limits distinct country/city/venue options (tournament detail, category detail).
    ``lock_tournament`` fixes the tournament dropdown to a single competition.
    """
    scoped_events = scope_queryset if scope_queryset is not None else Event.objects.all()
    if lock_tournament is not None:
        tournament_options = [
            {
                'value': lock_tournament.pk,
                'label': lock_tournament.tournament_name or lock_tournament.pk,
            }
        ]
    else:
        tournament_options = _tournament_options()
    specs = [
        {
            'name': 'q',
            'label': 'Search',
            'type': 'search',
            'placeholder': 'Event, teams, venue, city…',
        },
        {
            'name': 'tournament',
            'label': 'Tournament',
            'type': 'select',
            'options': tournament_options,
        },
        {
            'name': 'category',
            'label': 'Category',
            'type': 'select',
            'options': _category_options(),
        },
        {
            'name': 'event_type',
            'label': 'Event type',
            'type': 'select',
            'options': _distinct_event_values('event_type', scoped_events),
        },
        {
            'name': 'country',
            'label': 'Country',
            'type': 'select',
            'options': _distinct_event_values('country_name', scoped_events),
        },
        {
            'name': 'city',
            'label': 'City',
            'type': 'select',
            'options': _distinct_event_values('city_name', scoped_events),
        },
        {
            'name': 'venue',
            'label': 'Venue',
            'type': 'select',
            'options': _venue_options_from_events(scoped_events),
        },
        {'name': 'match_after', 'label': 'Date from', 'type': 'date'},
        {'name': 'match_before', 'label': 'Date to', 'type': 'date'},
        {
            'name': 'ordering',
            'label': 'Sort',
            'type': 'select',
            'options': _ordering_options(
                [
                    ('match_date', 'Date soonest'),
                    ('-match_date', 'Date latest'),
                    ('match_name', 'Name A–Z'),
                    ('-price_start_from', 'Price high–low'),
                    ('price_start_from', 'Price low–high'),
                    ('-synced_at', 'Recently synced'),
                ]
            ),
        },
    ]
    return build_filters(request, specs)


def embedded_event_list_filters(request):
    """
    Search / date / sort only — for tournament and category detail pages.

    Avoids loading global tournament, venue, and distinct-event dropdowns (OOM/timeouts on large catalogs).
    """
    specs = [
        {
            'name': 'q',
            'label': 'Search',
            'type': 'search',
            'placeholder': 'Event, teams, venue, city…',
        },
        {'name': 'match_after', 'label': 'Date from', 'type': 'date'},
        {'name': 'match_before', 'label': 'Date to', 'type': 'date'},
        {
            'name': 'ordering',
            'label': 'Sort',
            'type': 'select',
            'options': _ordering_options(
                [
                    ('match_date', 'Date soonest'),
                    ('-match_date', 'Date latest'),
                    ('match_name', 'Name A–Z'),
                    ('-price_start_from', 'Price high–low'),
                    ('price_start_from', 'Price low–high'),
                    ('-synced_at', 'Recently synced'),
                ]
            ),
        },
    ]
    return build_filters(request, specs)


def venue_list_filters(request):
    specs = [
        {
            'name': 'q',
            'label': 'Search',
            'type': 'search',
            'placeholder': 'Name, city, country, id…',
        },
        {
            'name': 'country',
            'label': 'Country',
            'type': 'select',
            'options': _venue_country_options(),
        },
        {
            'name': 'city',
            'label': 'City',
            'type': 'select',
            'options': _venue_city_options(),
        },
        {
            'name': 'ordering',
            'label': 'Sort',
            'type': 'select',
            'options': _ordering_options(
                [
                    ('name', 'Name A–Z'),
                    ('-name', 'Name Z–A'),
                    ('city_name', 'City A–Z'),
                    ('country_name', 'Country A–Z'),
                    ('-synced_at', 'Recently synced'),
                ]
            ),
        },
    ]
    return build_filters(request, specs)


def performer_list_filters(request):
    specs = [
        {
            'name': 'q',
            'label': 'Search',
            'type': 'search',
            'placeholder': 'Name or performer id…',
        },
        {
            'name': 'ordering',
            'label': 'Sort',
            'type': 'select',
            'options': _ordering_options(
                [
                    ('name', 'Name A–Z'),
                    ('-name', 'Name Z–A'),
                    ('-synced_at', 'Recently synced'),
                ]
            ),
        },
    ]
    return build_filters(request, specs)


def apply_category_list_filters(queryset, request):
    from dashboard.query import apply_ordering, apply_search, query_value

    queryset = apply_search(queryset, request, ['name', 'slug', 'external_id', 'encrypted_id'])
    type_filter = query_value(request, 'type')
    if type_filter == 'parent':
        queryset = queryset.filter(parent__isnull=True)
    elif type_filter == 'sub':
        queryset = queryset.filter(parent__isnull=False)
    parent = integer_filter_value(request, 'parent')
    if query_value(request, 'parent') and parent is None:
        return queryset.none()
    if parent:
        queryset = queryset.filter(parent_id=parent)
    return apply_ordering(
        queryset,
        request,
        {'name', 'synced_at'},
        'name',
    )


def apply_tournament_list_filters(queryset, request):
    from dashboard.query import apply_ordering, apply_search, query_value

    queryset = apply_search(
        queryset,
        request,
        ['tournament_name', 'category_name', 'parent_category_name', 'tournament_id'],
    )
    category = integer_filter_value(request, 'category')
    if query_value(request, 'category') and category is None:
        return queryset.none()
    if category:
        queryset = queryset.filter(category_id=category)
    parent = query_value(request, 'parent_category')
    if parent:
        queryset = queryset.filter(parent_category_name=parent)
    return apply_ordering(
        queryset,
        request,
        {'tournament_name', 'total_match', 'synced_at'},
        'tournament_name',
    )


def apply_event_list_filters(queryset, request):
    from django.db.models import Q

    from dashboard.query import apply_date_range, apply_ordering, apply_search, query_value

    queryset = apply_search(
        queryset,
        request,
        [
            'match_name',
            'team_name_a',
            'team_name_b',
            'tournament_name',
            'stadium_name',
            'city_name',
            'country_name',
            'category_name',
            'parent_category_name',
            'event_id',
        ],
    )
    tournament = query_value(request, 'tournament')
    if tournament:
        queryset = queryset.filter(tournament_id=tournament)
    category = integer_filter_value(request, 'category')
    if query_value(request, 'category') and category is None:
        return queryset.none()
    if category:
        queryset = queryset.filter(Q(category_id=category) | Q(category__parent_id=category))
    event_type = query_value(request, 'event_type')
    if event_type:
        queryset = queryset.filter(event_type=event_type)
    country = query_value(request, 'country')
    if country:
        queryset = queryset.filter(country_name=country)
    city = query_value(request, 'city')
    if city:
        queryset = queryset.filter(city_name=city)
    venue = query_value(request, 'venue')
    if venue:
        queryset = queryset.filter(venue_id=venue)
    queryset = apply_date_range(queryset, request, 'match_date', 'match_after', 'match_before')
    return apply_ordering(
        queryset,
        request,
        {'match_date', 'match_name', 'price_start_from', 'synced_at'},
        'match_date',
    )


def apply_venue_list_filters(queryset, request):
    from dashboard.query import apply_exact, apply_ordering, apply_search

    queryset = apply_search(
        queryset,
        request,
        ['name', 'city_name', 'country_name', 'address', 'venue_id'],
    )
    queryset = apply_exact(
        queryset,
        request,
        {'country': 'country_name', 'city': 'city_name'},
    )
    return apply_ordering(
        queryset,
        request,
        {'name', 'city_name', 'country_name', 'synced_at'},
        'name',
    )


def apply_performer_list_filters(queryset, request):
    from dashboard.query import apply_ordering, apply_search

    queryset = apply_search(queryset, request, ['name', 'performer_id'])
    return apply_ordering(
        queryset,
        request,
        {'name', 'synced_at'},
        'name',
    )


def user_list_filters(request):
    specs = [
        {
            'name': 'q',
            'label': 'Search',
            'type': 'search',
            'placeholder': 'Email or name…',
        },
        {
            'name': 'role',
            'label': 'Role',
            'type': 'select',
            'options': [
                {'value': '', 'label': 'All'},
                {'value': str(User.ROLE_USER), 'label': 'Customer'},
            ],
        },
        {
            'name': 'status',
            'label': 'Status',
            'type': 'select',
            'options': [
                {'value': '', 'label': 'All'},
                {'value': 'active', 'label': 'Active'},
                {'value': 'inactive', 'label': 'Inactive'},
            ],
        },
        {
            'name': 'order',
            'label': 'Sort',
            'type': 'select',
            'options': _ordering_options(
                [
                    ('email', 'Email A–Z'),
                    ('-email', 'Email Z–A'),
                    ('-created_at', 'Newest first'),
                    ('created_at', 'Oldest first'),
                    ('name', 'Name A–Z'),
                ]
            ),
        },
    ]
    return build_filters(request, specs)


def backend_user_list_filters(request):
    specs = [
        {
            'name': 'q',
            'label': 'Search',
            'type': 'search',
            'placeholder': 'Email or name…',
        },
        {
            'name': 'role',
            'label': 'Role',
            'type': 'select',
            'options': [
                {'value': '', 'label': 'All roles'},
                {'value': str(User.ROLE_ADMIN), 'label': 'Admin'},
                {'value': str(User.ROLE_MARKETING), 'label': 'Marketing'},
                {'value': str(User.ROLE_SUPPORT), 'label': 'Customer Support'},
            ],
        },
        {
            'name': 'status',
            'label': 'Status',
            'type': 'select',
            'options': [
                {'value': '', 'label': 'All'},
                {'value': 'active', 'label': 'Active'},
                {'value': 'inactive', 'label': 'Inactive'},
            ],
        },
        {
            'name': 'order',
            'label': 'Sort',
            'type': 'select',
            'options': _ordering_options(
                [
                    ('email', 'Email A–Z'),
                    ('-email', 'Email Z–A'),
                    ('-created_at', 'Newest first'),
                    ('created_at', 'Oldest first'),
                    ('name', 'Name A–Z'),
                ]
            ),
        },
    ]
    return build_filters(request, specs)


def apply_backend_user_list_filters(queryset, request):
    from dashboard.query import apply_ordering, apply_search, query_value

    queryset = apply_search(queryset, request, ['email', 'name'])
    role = query_value(request, 'role')
    if role in {str(value) for value in User.BACKEND_ROLES}:
        queryset = queryset.filter(role=int(role))
    status = query_value(request, 'status')
    if status == 'active':
        queryset = queryset.filter(is_active=True)
    elif status == 'inactive':
        queryset = queryset.filter(is_active=False)
    return apply_ordering(
        queryset,
        request,
        {'email', 'name', 'created_at', 'role', 'is_active'},
        'email',
    )


def apply_user_list_filters(queryset, request):
    from dashboard.query import apply_ordering, apply_search, query_value

    queryset = apply_search(queryset, request, ['email', 'name'])
    role = query_value(request, 'role')
    if role == str(User.ROLE_USER):
        queryset = queryset.filter(role=User.ROLE_USER)
    status = query_value(request, 'status')
    if status == 'active':
        queryset = queryset.filter(is_active=True)
    elif status == 'inactive':
        queryset = queryset.filter(is_active=False)
    return apply_ordering(
        queryset,
        request,
        {'email', 'name', 'created_at', 'role', 'is_active'},
        'email',
    )
