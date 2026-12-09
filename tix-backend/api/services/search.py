from __future__ import annotations

from typing import Any

from cms.i18n import CATALOG_ENTITY_OBJECT_TYPES, fetch_catalog_name_map, fetch_translation_maps, localize_search_hit
from cms.locale import DEFAULT_LOCALE, text_direction

from django.db.models import Count, F, Q, QuerySet
from django.utils.text import slugify

from api.event_category import event_category_fields
from api.event_performers import event_side_display
from api.models import Category, Event, Performer, Tournament, Venue

DEFAULT_LIMIT_PER_TYPE = 10
MAX_LIMIT_PER_TYPE = 25
MIN_QUERY_LENGTH = 2

GROUP_KEYS = (
    'events',
    'performers',
    'teams',
    'venues',
    'cities',
    'tournaments',
    'categories',
)


def event_search_q(value: str) -> Q:
    value = (value or '').strip()
    if not value:
        return Q(pk__in=[])
    return (
        Q(match_name__icontains=value)
        | Q(team_name_a__icontains=value)
        | Q(team_name_b__icontains=value)
        | Q(stadium_name__icontains=value)
        | Q(tournament_name__icontains=value)
        | Q(city_name__icontains=value)
        | Q(country_name__icontains=value)
        | Q(category_name__icontains=value)
        | Q(subcategory_name__icontains=value)
        | Q(parent_category_name__icontains=value)
        | Q(performer_a__name__icontains=value)
        | Q(performer_b__name__icontains=value)
        | Q(venue__name__icontains=value)
    )


def _clamp_limit(limit: int | None) -> int:
    if limit is None:
        return DEFAULT_LIMIT_PER_TYPE
    try:
        parsed = int(limit)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT_PER_TYPE
    return max(1, min(parsed, MAX_LIMIT_PER_TYPE))


def _empty_payload(query: str, limit: int) -> dict[str, Any]:
    groups = {key: [] for key in GROUP_KEYS}
    return {
        'data': {'query': query, 'groups': groups, 'results': []},
        'meta': {
            'total': 0,
            'limit': limit,
            'counts': {key: 0 for key in GROUP_KEYS},
        },
    }


def _event_title(event: Event) -> str:
    if event.match_name:
        return event.match_name
    side_a = event_side_display(event, 'a')
    side_b = event_side_display(event, 'b')
    if side_a.name and side_b.name:
        return f'{side_a.name} vs {side_b.name}'
    return event.event_id


def _event_subtitle(event: Event) -> str:
    parts = [
        event.tournament_name,
        event.city_name or event.stadium_name,
        event.event_date_formatted,
    ]
    return ' · '.join(part for part in parts if part)


def _event_search_href(event: Event) -> str:
    from cms.pages.event_slug import event_public_href

    return event_public_href(event)


def _event_hit(event: Event, *, suggestions: bool = False) -> dict[str, Any]:
    side_a = event_side_display(event, 'a')
    side_b = event_side_display(event, 'b')
    image = event.stadium_image or side_a.image or side_b.image or ''
    venue_line = ', '.join(
        part for part in (event.stadium_name, event.city_name, event.country_name) if part
    )
    badge = (
        event.subcategory_name
        or event.category_name
        or event.tournament_name
        or event.parent_category_name
    )
    return {
        'type': 'event',
        'id': event.event_id,
        'title': _event_title(event),
        'subtitle': _event_subtitle(event),
        'image_url': image,
        'href': _event_search_href(event),
        'match_date': event.match_date.isoformat() if event.match_date else None,
        'badge': badge,
        'event_date_formatted': event.event_date_formatted,
        'venue': venue_line,
        'city_name': event.city_name,
        'price_with_symbol': event.price_with_symbol,
        'price_start_from': str(event.price_start_from) if event.price_start_from else '',
        'currency': event.currency,
        **event_category_fields(event),
        'seat_categories': [] if suggestions else _event_seat_categories(event),
    }


def _event_seat_categories(event: Event) -> list:
    from cms.catalog.event_cards import event_seat_categories

    return event_seat_categories(event)


# Only events link by catalog id (/<slug>/event/<id>). Every other result links to the page the
# rest of the site uses for it (menus, cards, directories), so search never opens an id URL.

def _performer_href(performer: Performer) -> str:
    """Admin-set URL, else the team page (most performers are clubs), else the music page."""
    from cms.catalog.navigation import music_performer_href
    from cms.pages.catalogs.event_fixture import team_page_href
    from cms.pages.entity_storefront_href import normalize_storefront_href

    custom = normalize_storefront_href(performer.storefront_href or '')
    if custom:
        return custom
    team_href = team_page_href(performer.performer_id)
    if team_href:
        return normalize_storefront_href(team_href)
    if Event.objects.filter(Q(team_id_a=performer.performer_id) | Q(team_id_b=performer.performer_id)).exists():
        return _team_href(performer.name, performer.performer_id)
    return music_performer_href(performer=performer) or _team_href(performer.name, performer.performer_id)


def _team_href(name: str, team_id: str) -> str:
    from cms.pages.entity_storefront_href import resolve_team_storefront_href

    return resolve_team_storefront_href(team_id=team_id, team_name=name)


def _venue_href(name: str, venue_id: str) -> str:
    from cms.pages.catalogs.places import _place_slug

    from cms.venue_pages import venue_ticket_href

    return venue_ticket_href(_place_slug(name, venue_id))


def _performer_hit(performer: Performer) -> dict[str, Any]:
    return {
        'type': 'performer',
        'id': performer.performer_id,
        'title': performer.name or performer.performer_id,
        'subtitle': '',
        'image_url': performer.image or '',
        'href': _performer_href(performer),
    }


def _venue_display_key(hit: dict[str, Any]) -> str:
    """Dedupe key for search — same stadium name/location must not appear twice."""
    title = ' '.join((hit.get('title') or '').split()).lower()
    subtitle = ' '.join((hit.get('subtitle') or '').split()).lower()
    return f'{title}|{subtitle}'


def _venue_hit(venue: Venue) -> dict[str, Any]:
    location = ', '.join(part for part in (venue.city_name, venue.country_name) if part)
    return {
        'type': 'venue',
        'id': venue.venue_id,
        'title': venue.name or venue.venue_id,
        'subtitle': location,
        'image_url': venue.image or '',
        'href': _venue_href(venue.name, venue.venue_id),
    }


def _stadium_hit_from_event(event: Event) -> dict[str, Any]:
    """Venue/stadium row derived from an event (for team → home stadium discovery)."""
    stadium = (event.stadium_name or '').strip()
    venue_fk = getattr(event, 'venue', None)
    venue_id = ''
    if venue_fk is not None:
        venue_id = str(getattr(venue_fk, 'venue_id', None) or getattr(venue_fk, 'pk', '') or '').strip()
    if not stadium and venue_fk is not None:
        stadium = (getattr(venue_fk, 'name', None) or '').strip()
    location = ', '.join(part for part in (event.city_name, event.country_name) if part)
    slug = slugify(stadium)[:80] or venue_id or 'venue'
    image = (event.stadium_image or '').strip()
    return {
        'type': 'venue',
        'id': venue_id or slug,
        'title': stadium or 'Venue',
        'subtitle': location,
        'image_url': image,
        'href': _venue_href(stadium, venue_id) if stadium else f'/events?venue={slug}',
    }


def _tournament_href(tournament: Tournament) -> str:
    from cms.pages.entity_storefront_href import resolve_tournament_storefront_href

    return resolve_tournament_storefront_href(tournament)


def _category_href(category: Category) -> str:
    """The category's CMS page (/concert-tickets, /basketball-tickets), as the menus link it."""
    from cms.catalog.picker import category_storefront_href
    from cms.pages.entity_storefront_href import normalize_storefront_href

    return normalize_storefront_href(category_storefront_href(category))


def _city_href(city: str) -> str:
    """The city's page when it has one, else the events listing filtered to the city."""
    from urllib.parse import urlencode

    from api.models import City

    # City pages are titled "London Events" with slug "london": match on the slug.
    slug = (
        City.objects.filter(is_published=True)
        .filter(Q(slug=slugify(city)) | Q(name__iexact=city))
        .values_list('slug', flat=True)
        .first()
    )
    from cms.pages.entity_storefront_href import normalize_storefront_href
    return normalize_storefront_href(f'/cities/{slug}') if slug else f"/events?{urlencode({'city_name': city})}"


def _tournament_hit(tournament: Tournament) -> dict[str, Any]:
    subtitle = tournament.category_name or tournament.parent_category_name
    return {
        'type': 'tournament',
        'id': tournament.tournament_id,
        'title': tournament.tournament_name or tournament.tournament_id,
        'subtitle': subtitle,
        'image_url': tournament.tournament_image or '',
        'href': _tournament_href(tournament),
    }


def _category_hit(category: Category) -> dict[str, Any]:
    parent = category.parent.name if category.parent_id else ''
    return {
        'type': 'category',
        'id': str(category.pk),
        'title': category.name,
        'subtitle': parent,
        'image_url': '',
        'href': _category_href(category),
    }


def _search_events(q: str, limit: int) -> QuerySet[Event]:
    from cms.event_lifecycle import current_and_future_events
    return (
        current_and_future_events(Event.objects.filter(event_search_q(q)))
        .select_related(
            'performer_a',
            'performer_b',
            'venue',
            'category',
            'category__parent',
            'tournament',
            'tournament__category',
            'tournament__category__parent',
        )
        .order_by('lifecycle_start', 'pk')[:limit]
    )


def _search_performers(q: str, limit: int) -> QuerySet[Performer]:
    return Performer.objects.filter(
        Q(name__icontains=q) | Q(performer_id__icontains=q)
    ).order_by('name')[:limit]


def _search_venues(q: str, limit: int) -> list[dict[str, Any]]:
    needle = (q or '').strip().lower()
    if not needle:
        return []
    hits: list[dict[str, Any]] = []
    seen_display: set[str] = set()
    seen_ids: set[str] = set()

    def _add(hit: dict[str, Any]) -> None:
        display_key = _venue_display_key(hit)
        id_key = (hit.get('id') or '').strip().lower()
        if not display_key.strip('|'):
            return
        if display_key in seen_display:
            return
        if id_key and id_key in seen_ids:
            return
        seen_display.add(display_key)
        if id_key:
            seen_ids.add(id_key)
        hits.append(hit)

    for row in (
        Venue.objects.filter(
            Q(name__icontains=q)
            | Q(city_name__icontains=q)
            | Q(country_name__icontains=q)
            | Q(venue_id__icontains=q)
        )
        .only('venue_id', 'name', 'city_name', 'country_name', 'image')
        .annotate(fixture_count=Count('events'))
        .order_by('-fixture_count', 'name')[: limit * 3]
    ):
        _add(_venue_hit(row))
        if len(hits) >= limit:
            return hits[:limit]

    for event in (
        Event.objects.filter(Q(stadium_name__icontains=q) | Q(venue__name__icontains=q))
        .select_related('venue').defer('venue__blocks', 'venue__block_categories', 'venue__seat_categories')
        .exclude(stadium_name='')
        .order_by('stadium_name')[:limit]
    ):
        _add(_stadium_hit_from_event(event))
        if len(hits) >= limit:
            return hits[:limit]

    matched_teams: dict[str, str] = {}
    for name_a, name_b in Event.objects.filter(
        Q(team_name_a__icontains=q) | Q(team_name_b__icontains=q)
    ).values_list('team_name_a', 'team_name_b')[:300]:
        for name in (name_a, name_b):
            trimmed = (name or '').strip()
            if trimmed and needle in trimmed.lower():
                matched_teams[trimmed.lower()] = trimmed

    for team_name in sorted(matched_teams.values(), key=str.lower):
        fixtures = Event.objects.filter(Q(team_name_a__iexact=team_name) | Q(team_name_b__iexact=team_name)).exclude(stadium_name='')
        home = fixtures.values('stadium_name').annotate(fixture_count=Count('pk')).order_by('-fixture_count', 'stadium_name').first()
        if not home:
            continue
        names = [home['stadium_name']]
        away = fixtures.filter(team_name_b__iexact=team_name).exclude(stadium_name=names[0])
        names.extend(away.values('stadium_name').annotate(fixture_count=Count('pk')).order_by('-fixture_count', 'stadium_name').values_list('stadium_name', flat=True)[:3])
        for name in names:
            event = fixtures.filter(stadium_name=name).select_related('venue').defer('venue__blocks', 'venue__block_categories', 'venue__seat_categories').first()
            if event:
                _add(_stadium_hit_from_event(event))
        if len(hits) >= limit:
            break

    return hits[:limit]


def _search_tournaments(q: str, limit: int) -> QuerySet[Tournament]:
    return Tournament.objects.filter(
        Q(tournament_name__icontains=q)
        | Q(category_name__icontains=q)
        | Q(parent_category_name__icontains=q)
        | Q(tournament_id__icontains=q)
    ).order_by('tournament_name')[:limit]


def _team_hit(name: str, team_id: str) -> dict[str, Any]:
    slug = slugify(name) or team_id or slugify('team')
    return {
        'type': 'team',
        'id': team_id or slug,
        'title': name,
        'subtitle': '',
        'image_url': '',
        'href': _team_href(name, team_id),
    }


def _city_hit(city: str, country: str) -> dict[str, Any]:
    slug = slugify(city) or 'city'
    subtitle = country or ''
    return {
        'type': 'city',
        'id': slug,
        'title': city,
        'subtitle': subtitle,
        'image_url': '',
        'href': _city_href(city),
    }


def _search_teams(q: str, limit: int) -> list[dict[str, Any]]:
    needle = q.lower()
    teams: dict[str, dict[str, Any]] = {}
    rows = Event.objects.filter(
        Q(team_name_a__icontains=q) | Q(team_name_b__icontains=q)
    ).values_list('team_name_a', 'team_id_a', 'team_name_b', 'team_id_b')[:200]
    for name_a, id_a, name_b, id_b in rows:
        for name, team_id in ((name_a, id_a), (name_b, id_b)):
            if not name or needle not in name.lower():
                continue
            key = team_id or slugify(name) or name.lower()
            if key not in teams:
                teams[key] = _team_hit(name, team_id)
            if len(teams) >= limit:
                break
        if len(teams) >= limit:
            break
    return sorted(teams.values(), key=lambda row: row['title'].lower())[:limit]


def _search_cities(q: str, limit: int) -> list[dict[str, Any]]:
    cities: dict[str, dict[str, Any]] = {}
    for city, country in (
        Event.objects.filter(city_name__icontains=q)
        .exclude(city_name='')
        .values_list('city_name', 'country_name')
        .distinct()[:limit]
    ):
        key = city.lower()
        cities[key] = _city_hit(city, country or '')
    for city, country in (
        Venue.objects.filter(city_name__icontains=q)
        .exclude(city_name='')
        .values_list('city_name', 'country_name')
        .distinct()[:limit]
    ):
        key = city.lower()
        if key not in cities:
            cities[key] = _city_hit(city, country or '')
        if len(cities) >= limit:
            break
    return sorted(cities.values(), key=lambda row: row['title'].lower())[:limit]


def _search_categories(q: str, limit: int) -> QuerySet[Category]:
    return (
        Category.objects.filter(
            Q(name__icontains=q) | Q(slug__icontains=q) | Q(parent__name__icontains=q)
        )
        .select_related('parent')
        .order_by('name')[:limit]
    )


def _localize_groups(groups: dict[str, list[dict[str, Any]]], locale: str) -> dict[str, list[dict[str, Any]]]:
    if locale == DEFAULT_LOCALE:
        return groups
    specs: dict[str, list[str]] = {}
    for hits in groups.values():
        for hit in hits:
            entity_type = hit.get('type')
            object_type = CATALOG_ENTITY_OBJECT_TYPES.get(str(entity_type or ''))
            object_id = hit.get('id')
            if object_type and object_id:
                specs.setdefault(object_type, []).append(str(object_id))
    translations = fetch_translation_maps(specs, locale)
    catalog_name_map = fetch_catalog_name_map(locale)
    return {
        key: [localize_search_hit(hit, locale, translations, catalog_name_map=catalog_name_map) for hit in hits]
        for key, hits in groups.items()
    }


def search_catalog(
    query: str,
    *,
    limit_per_type: int | None = None,
    locale: str = DEFAULT_LOCALE,
    suggestions: bool = False,
) -> dict[str, Any]:
    q = (query or '').strip()
    limit = _clamp_limit(limit_per_type)
    if len(q) < MIN_QUERY_LENGTH:
        return _empty_payload(q, limit)

    event_rows = _search_events(q, limit)
    if suggestions:
        event_rows = event_rows.defer('venue__blocks', 'venue__block_categories', 'venue__seat_categories')
    events = [_event_hit(row, suggestions=suggestions) for row in event_rows]
    performers = [_performer_hit(row) for row in _search_performers(q, limit)]
    teams = _search_teams(q, limit)
    venues = _search_venues(q, limit)
    cities = _search_cities(q, limit)
    tournaments = [_tournament_hit(row) for row in _search_tournaments(q, limit)]
    categories = [_category_hit(row) for row in _search_categories(q, limit)]

    groups = _localize_groups(
        {
            'events': events,
            'performers': performers,
            'teams': teams,
            'venues': venues,
            'cities': cities,
            'tournaments': tournaments,
            'categories': categories,
        },
        locale,
    )
    from cms.catalog.catalog_entity_bg import enrich_catalog_backgrounds
    groups = enrich_catalog_backgrounds(groups)
    results: list[dict[str, Any]] = []
    for key in GROUP_KEYS:
        results.extend(groups[key])

    counts = {key: len(groups[key]) for key in GROUP_KEYS}
    total = sum(counts.values())

    return {
        'data': {'query': q, 'groups': groups, 'results': results},
        'meta': {
            'total': total,
            'limit': limit,
            'counts': counts,
            'locale': locale,
            'direction': text_direction(locale),
        },
    }
