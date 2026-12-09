from __future__ import annotations

from typing import Any

from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify

from api.models import Event, Performer, Tournament
from cms.catalog.navigation import FOOTBALL_CATEGORY_FILTER
from cms.section_tabs import section_tab_labels
from cms.public_cache import memoize_catalog_rows
from cms.catalog.curation import apply_catalog_hidden, merge_catalog_with_cms_items

DEFAULT_LIMIT_PER_TAB = 24
HERO_CHIP_LIMIT = 5
TEAMS_LIMIT = 24
# Cap full-table event scans when building dashboard live previews (not public API).
ADMIN_PREVIEW_EVENT_SCAN_CAP = 80
# Public homepage/hubs never scan the full events table.
PUBLIC_EVENT_SCAN_CAP = 80

# Homepage blocks whose `items` are built from synced catalog tables at API time.
CATALOG_ITEM_SECTION_KEYS = frozenset(
    {
        'hero',
        'featured-events',
        'big-events',
        'popular-competitions',
        'teams',
        'trending-teams',
        'stats',
    }
)

MUSIC_MARKERS = ('music', 'concert', 'comedy', 'theatre', 'theater', 'show')

# Short filters for ``/api/cms/events/?q=music`` (same bucket as homepage Concerts tab).
MUSIC_CATEGORY_ALIASES = frozenset(
    {
        'music',
        'music-show',
        'music-show-tickets',
        'concerts',
        'concert',
        'shows',
        'show',
    }
)


def music_events_filter_q() -> Q:
    """Upcoming events that belong to music / concerts / comedy / theatre (homepage logic)."""
    marker_q = Q()
    for marker in MUSIC_MARKERS:
        marker_q |= (
            Q(parent_category_name__icontains=marker)
            | Q(category_name__icontains=marker)
            | Q(subcategory_name__icontains=marker)
            | Q(tournament_name__icontains=marker)
        )
    return marker_q

CMS_ONLY_SECTION_KEYS = frozenset(
    {
        'reviews',
        'brand-story',
        'why-us',
        'seo-content',
        'marketplace',
        'guides',
        'newsletter',
    }
)


def section_uses_catalog(section_key: str, extra: dict[str, Any] | None) -> bool:
    payload = extra or {}
    if payload.get('source') == 'cms':
        return False
    if payload.get('source') == 'catalog':
        return True
    if section_key in CMS_ONLY_SECTION_KEYS:
        return False
    return section_key in CATALOG_ITEM_SECTION_KEYS


def _upcoming_events(*, now=None):
    from cms.event_lifecycle import upcoming_events
    return (
        upcoming_events(now=now)
        .select_related(
            'seo_lifecycle',
            'tournament',
            'tournament__category',
            'tournament__category__parent',
            'performer_a',
            'performer_b',
            'category',
            'category__parent',
        )
        .prefetch_related('venue')
        .order_by('lifecycle_start', 'match_name', 'event_id')
    )


@memoize_catalog_rows
def upcoming_events_list_cached() -> list[Event]:
    """Materialized upcoming events for catalog builders (shared across sections)."""
    from cms.public_cache import get_stable_catalog_blob, set_stable_catalog_blob

    cache_name = 'upcoming_events:v3'
    cached = get_stable_catalog_blob(cache_name)
    if isinstance(cached, list) and cached and isinstance(cached[0], str):
        return list(_upcoming_events().filter(event_id__in=cached))

    events = list(_upcoming_events()[:PUBLIC_EVENT_SCAN_CAP])
    set_stable_catalog_blob(cache_name, [event.event_id for event in events])
    return events


def _category_blob(*parts: str) -> str:
    return ' '.join((part or '').strip().lower() for part in parts if (part or '').strip())


def _is_concert_event(event: Event) -> bool:
    from cms.catalog.event_filters import is_concert_event

    return is_concert_event(event)


def _is_concert_tournament(tournament: Tournament) -> bool:
    blob = _category_blob(tournament.parent_category_name, tournament.category_name)
    return any(marker in blob for marker in MUSIC_MARKERS)


def _event_title(event: Event) -> str:
    if event.match_name:
        return event.match_name
    if event.team_name_a and event.team_name_b:
        return f'{event.team_name_a} vs {event.team_name_b}'
    return event.event_id


def _event_subtitle(event: Event) -> str:
    return (
        event.tournament_name
        or event.subcategory_name
        or event.category_name
        or event.parent_category_name
        or ''
    )


def _event_image(event: Event) -> str:
    if event.stadium_image:
        return event.stadium_image
    if event.team_image_a:
        return event.team_image_a
    if event.team_image_b:
        return event.team_image_b
    if event.tournament and event.tournament.tournament_image:
        return event.tournament.tournament_image
    return ''


def _event_venue_line(event: Event) -> str:
    return ', '.join(part for part in (event.stadium_name, event.city_name, event.country_name) if part)


def _event_date_line(event: Event) -> str:
    from cms.module_copy import event_timezone
    from cms.event_lifecycle import effective_start
    start, zone = effective_start(event), event_timezone(event)
    if start and zone:
        return start.astimezone(zone).strftime('%d %b · %H:%M').lstrip('0')
    if event.event_date_formatted:
        return event.event_date_formatted
    if event.match_date:
        return event.match_date.strftime('%d %b · %H:%M').lstrip('0')
    if event.match_time:
        return event.match_time
    return ''


def _event_price_line(event: Event) -> str:
    from api.services.event_listing_price import catalog_event_card_price

    return catalog_event_card_price(event)


def _catalog_item_extra(entity_type: str, entity_id: str, **fields: Any) -> dict[str, Any]:
    payload = {
        'source': 'catalog',
        'entity_type': entity_type,
        'entity_id': entity_id,
    }
    payload.update(fields)
    return payload


def _event_to_section_item(event: Event, tab: str, sort_order: int) -> dict[str, Any]:
    from cms.catalog.event_cards import event_to_cms_section_item

    return event_to_cms_section_item(event, tab, sort_order)


def _tournament_slug(name: str) -> str:
    from cms.slugs import replace_restricted_slug_terms

    return replace_restricted_slug_terms(slugify((name or '').replace(' Tickets', ''))[:72]) or 'tournament'


def _tournament_to_section_item(tournament: Tournament, tab: str, sort_order: int, *, event_counts=None) -> dict[str, Any]:
    from cms.catalog.event_counts import batch_tournament_event_counts, format_upcoming_events_label
    from cms.catalog.tournament_cards import tournament_bg_image, tournament_section_item_extra

    slug = _tournament_slug(tournament.tournament_name or tournament.tournament_id)
    counts = event_counts if event_counts is not None else batch_tournament_event_counts([tournament.tournament_id])
    event_count = counts.get(tournament.tournament_id, 0 if event_counts is not None else tournament.total_match or 0)
    body = format_upcoming_events_label(event_count, unit='match')
    bg = tournament_bg_image(tournament)
    item: dict[str, Any] = {
        'id': tournament.tournament_id,
        'title': tournament.tournament_name or tournament.tournament_id,
        'subtitle': tournament.category_name or tournament.parent_category_name or '',
        'body': body,
        'slug': slug,
        'href': f'/competitions/{slug}',
        'image_url': tournament.tournament_image or '',
        'badge': tab,
        'is_visible': True,
        'sort_order': sort_order,
        'event_count': event_count,
        'extra': tournament_section_item_extra(
            tournament,
            tab=tab,
            event_count=event_count,
            total_match=event_count,
        ),
    }
    if bg:
        item['bg_image'] = bg
    return item


def _limit_per_tab(extra: dict[str, Any]) -> int:
    try:
        value = int(extra.get('limit_per_tab') or DEFAULT_LIMIT_PER_TAB)
    except (TypeError, ValueError):
        value = DEFAULT_LIMIT_PER_TAB
    return max(1, min(value, 100))


def _section_limit(extra: dict[str, Any], default: int, *, max_limit: int = 24) -> int:
    try:
        value = int(extra.get('limit') or default)
    except (TypeError, ValueError):
        value = default
    return max(1, min(value, 100 if extra.get('event_display') else max_limit))


def select_hero_badges(items: list[dict[str, Any]], section_extra: dict[str, Any]) -> list[dict[str, Any]]:
    """Respect the editor's badge order and keep the All events link within the cap."""
    selected_ids = section_extra.get('hero_badge_ids')
    if isinstance(selected_ids, list):
        by_id = {str(item.get('id')): item for item in items}
        seen = set()
        selected = []
        for value in selected_ids:
            key = str(value)
            if key in by_id and key not in seen:
                selected.append(by_id[key])
                seen.add(key)
    else:
        selected = list(items)
    selected = [item for item in selected if (item.get('extra') or {}).get('event_count', item.get('event_count')) not in (0, '0')]
    preferred = section_extra.get('hero_badge_order')
    if not isinstance(preferred, list):
        preferred = ['Premier League', 'Champions League', 'La Liga', 'Football Summer Games 2028', 'Basketball Summer Games 2028', 'Serie A']
    ranks = {str(title).casefold().removesuffix(' tickets'): index for index, title in enumerate(preferred)}
    selected.sort(key=lambda item: ranks.get(str(item.get('title', '')).casefold().removesuffix(' tickets'), len(ranks)))
    selected = [dict(item, sort_order=index * 10) for index, item in enumerate(selected)]
    if len(selected) <= 8:
        return selected
    all_events = next((item for item in selected if item.get('href') == '/events'), None)
    if all_events and all_events not in selected[:8]:
        return selected[:7] + [all_events]
    return selected[:8]


def build_hero_chip_items(section_extra: dict[str, Any]) -> list[dict[str, Any]]:
    if section_extra.get('chip_source') == 'categories':
        from cms.pages.catalogs.home_reference import hero_categories
        return hero_categories(section_extra)
    limit = _section_limit(section_extra, HERO_CHIP_LIMIT)
    tournaments = list(
        Tournament.objects.filter(total_match__gt=0).order_by('-total_match', 'tournament_name')[:limit]
    )
    from cms.catalog.event_counts import batch_tournament_event_counts, format_upcoming_events_label
    from cms.catalog.tournament_cards import tournament_bg_image, tournament_section_item_extra

    event_counts = batch_tournament_event_counts([row.tournament_id for row in tournaments])
    items: list[dict[str, Any]] = []
    for index, tournament in enumerate(tournaments):
        slug = _tournament_slug(tournament.tournament_name or tournament.tournament_id)
        bg = tournament_bg_image(tournament)
        event_count = event_counts.get(tournament.tournament_id, tournament.total_match or 0)
        chip: dict[str, Any] = {
            'id': tournament.tournament_id,
            'title': tournament.tournament_name or tournament.tournament_id,
            'subtitle': '',
            'body': format_upcoming_events_label(event_count, unit='match'),
            'slug': f'hero-{slug}',
            'href': f'/competitions/{slug}',
            'image_url': tournament.tournament_image or '',
            'badge': '',
            'is_visible': True,
            'sort_order': (index + 1) * 10,
            'event_count': event_count,
            'extra': tournament_section_item_extra(
                tournament,
                event_count=event_count,
                total_match=event_count,
            ),
        }
        if bg:
            chip['bg_image'] = bg
        items.append(chip)
    return items


def _append_unique_event(
    bucket: list[dict[str, Any]],
    seen: set[str],
    event: Event,
    tab: str,
    limit: int,
    *,
    seen_performers: set[str] | None = None,
    require_new_performer: bool = False,
) -> None:
    if len(bucket) >= limit or event.event_id in seen:
        return
    performer_key = (
        (event.performer_a_id or event.team_id_a or event.team_name_a or event.event_id) or ''
    )
    performer_key = str(performer_key).casefold()
    if require_new_performer and seen_performers is not None and performer_key in seen_performers:
        return
    seen.add(event.event_id)
    if seen_performers is not None:
        seen_performers.add(performer_key)
    bucket.append(_event_to_section_item(event, tab, len(bucket) * 10 + 10))


def build_featured_events_items(
    section_extra: dict[str, Any],
    *,
    event_scan_cap: int | None = None,
) -> list[dict[str, Any]]:
    tabs = section_tab_labels(section_extra)
    if not tabs:
        return []
    limit = _limit_per_tab(section_extra)
    sports: list[dict[str, Any]] = []
    concerts: list[dict[str, Any]] = []
    trending: list[dict[str, Any]] = []
    seen_sports: set[str] = set()
    seen_concerts: set[str] = set()
    seen_trending: set[str] = set()
    seen_concert_performers: set[str] = set()

    if event_scan_cap is None:
        event_scan_cap = PUBLIC_EVENT_SCAN_CAP
    source_events = upcoming_events_list_cached()
    for index, event in enumerate(source_events[:event_scan_cap]):
        if event_scan_cap is not None and index >= event_scan_cap:
            break
        _append_unique_event(trending, seen_trending, event, 'Trending', limit)
        if _is_concert_event(event):
            _append_unique_event(
                concerts, seen_concerts, event, 'Concerts', limit,
                seen_performers=seen_concert_performers, require_new_performer=True,
            )
        else:
            _append_unique_event(sports, seen_sports, event, 'Sports', limit)
        if (
            event_scan_cap is not None
            and len(trending) >= limit
            and len(concerts) >= limit
            and len(sports) >= limit
        ):
            break

    if len(concerts) < limit:
        from cms.catalog.event_filters import concert_events_filter_q

        extra_concerts = list(
            _upcoming_events().filter(concert_events_filter_q()).order_by('match_date', 'match_name')[
                : max(limit * 8, 48)
            ]
        )
        for event in extra_concerts:
            _append_unique_event(
                concerts, seen_concerts, event, 'Concerts', limit,
                seen_performers=seen_concert_performers, require_new_performer=True,
            )
            if len(concerts) >= limit:
                break
        if len(concerts) < limit:
            for event in extra_concerts:
                _append_unique_event(concerts, seen_concerts, event, 'Concerts', limit)
                if len(concerts) >= limit:
                    break

    by_tab = {
        'Trending': trending,
        'Sports': sports,
        'Concerts': concerts,
    }
    items: list[dict[str, Any]] = []
    for tab in tabs:
        items.extend(by_tab.get(tab, []))
    return items


def build_popular_competitions_items(section_extra: dict[str, Any]) -> list[dict[str, Any]]:
    from cms.catalog.popular_competitions import build_shared_popular_competitions_catalog

    return build_shared_popular_competitions_catalog(section_extra)


def build_teams_section_items(
    section_extra: dict[str, Any],
    *,
    event_scan_cap: int | None = None,
) -> list[dict[str, Any]]:
    limit = _section_limit(section_extra, TEAMS_LIMIT, max_limit=100)
    buckets: dict[str, dict[str, Any]] = {}

    from api.event_performers import event_side_display

    def _is_football_event(event: Event) -> bool:
        blob = _category_blob(
            event.parent_category_name,
            event.category_name,
            event.subcategory_name,
        )
        return 'football' in blob or 'soccer' in blob

    if limit > TEAMS_LIMIT:
        # Larger homepage grids need more clubs than the shared 80-event preview contains.
        # Keep the query bounded and football-only rather than scanning the catalogue.
        event_scan_cap = event_scan_cap if event_scan_cap is not None else max(PUBLIC_EVENT_SCAN_CAP, limit * 8)
        football_events = list(_upcoming_events().filter(FOOTBALL_CATEGORY_FILTER)[:event_scan_cap])
    else:
        football_events = [event for event in upcoming_events_list_cached() if _is_football_event(event)]
        if event_scan_cap is None:
            event_scan_cap = PUBLIC_EVENT_SCAN_CAP
    for index, event in enumerate(football_events[:event_scan_cap]):
        if event_scan_cap is not None and index >= event_scan_cap:
            break
        for side in ('a', 'b'):
            display = event_side_display(event, side)
            name, team_id, image = display.name, display.performer_id, display.image
            if not name:
                continue
            key = team_id or slugify(name) or name
            row = buckets.get(key)
            if row is None:
                row = {
                    'name': name,
                    'team_id': key,
                    'image': image or '',
                    'count': 0,
                }
                buckets[key] = row
            row['count'] += 1
            if image and not row['image']:
                row['image'] = image
        if event_scan_cap is not None and len(buckets) >= limit:
            break

    from cms.catalog.event_counts import batch_team_event_counts, format_upcoming_events_label
    counts = batch_team_event_counts((row['team_id'], row['name']) for row in buckets.values())
    for row in buckets.values():
        row['count'] = counts.get(row['team_id'] or row['name'], 0)
    preferred = section_extra.get('preferred_teams') or []
    preferred = preferred if isinstance(preferred, list) else []
    priority = {str(name).casefold(): index for index, name in reversed(list(enumerate(preferred)))}
    ordered = sorted(buckets.values(), key=lambda row: (
        priority.get(row['name'].casefold(), len(priority)), -row['count'], row['name'].casefold()))[:limit]
    from cms.catalog.team_cards import batch_team_bg_images

    bg_by_key = batch_team_bg_images([(row['team_id'], row['name']) for row in ordered])
    items: list[dict[str, Any]] = []
    for index, row in enumerate(ordered):
        team_slug = slugify(row['name'])[:80] or row['team_id']
        card_key = row['team_id'] or team_slug or row['name']
        bg = bg_by_key.get(card_key, '')
        count = int(row['count'] or 0)
        body = format_upcoming_events_label(count, unit='match')
        items.append(
            {
                'id': row['team_id'],
                'title': row['name'],
                'subtitle': '',
                'body': body,
                'slug': team_slug,
                'href': f'/teams/{team_slug}',
                'image_url': row['image'],
                'bg_image': bg,
                'badge': '',
                'is_visible': True,
                'sort_order': (index + 1) * 10,
                'event_count': count,
                'extra': _catalog_item_extra(
                    'team',
                    row['team_id'],
                    event_count=count,
                    logo_url=row['image'],
                    bg_image=bg,
                ),
            }
        )
    return items


def _years_experience_value() -> str:
    years = max(1, timezone.now().year - 2006)
    return format_baseline_stat(years)


def format_baseline_stat(value) -> str:
    """Round a count for '+' display: 404+ → 400+, 93 → 100+, 20 → 20+."""
    raw = str(value).strip().replace(',', '')
    plus = raw.endswith('+')
    digits = raw[:-1] if plus else raw
    if not digits.isdigit():
        return str(value)
    n = int(digits)
    if n >= 100:
        rounded = (n // 100) * 100
    elif n >= 50:
        rounded = 100
    elif n >= 10:
        rounded = (n // 10) * 10
    else:
        return str(n)
    return f'{rounded}+'


def _team_keys_from_events(qs) -> set[str]:
    keys: set[str] = set()
    for team_id_a, team_id_b, name_a, name_b in qs.values_list(
        'team_id_a', 'team_id_b', 'team_name_a', 'team_name_b'
    ):
        for team_id, name in ((team_id_a, name_a), (team_id_b, name_b)):
            key = (team_id or '').strip() or (slugify(name) if name else '')
            if key:
                keys.add(key)
    return keys


def _tournament_keys_from_events(qs) -> set[str]:
    keys: set[str] = set()
    for tournament_id, tournament_id_external, tournament_name in qs.values_list(
        'tournament_id', 'tournament_id_external', 'tournament_name'
    ):
        key = tournament_id_external or tournament_id or tournament_name
        if key:
            keys.add(str(key))
    return keys


def build_catalog_stats_items(
    qs,
    *,
    stat_rows: list[tuple[str, str, str]] | None = None,
    tournament_total: int | None = None,
    team_total: int | None = None,
    event_total: int | None = None,
) -> list[dict[str, Any]]:
    if event_total is None:
        event_total = qs.count()
    tournament_count = tournament_total if tournament_total is not None else len(_tournament_keys_from_events(qs))
    teams = team_total if team_total is not None else len(_team_keys_from_events(qs))
    if team_total is None and not teams:
        teams = Performer.objects.count()

    rows = stat_rows or [
        ('Tournaments', format_baseline_stat(tournament_count), 'Competitions worldwide'),
        ('Teams', format_baseline_stat(teams), 'Clubs and national teams'),
        ('Live events', format_baseline_stat(event_total), 'Tickets available now'),
        ('Years of trust', _years_experience_value(), 'Serving fans globally'),
    ]
    items: list[dict[str, Any]] = []
    for index, (title, value, body) in enumerate(rows, start=1):
        items.append(
            {
                'id': f'stat-{slugify(title)}',
                'title': title,
                'subtitle': '',
                'body': body,
                'slug': slugify(title),
                'href': '',
                'image_url': '',
                'badge': '',
                'is_visible': True,
                'sort_order': index * 10,
                'extra': _catalog_item_extra(
                    'stat',
                    slugify(title),
                    value=value,
                    event_count=event_total,
                    tournament_count=tournament_count,
                    team_count=teams,
                ),
            }
        )
    return items


def build_stats_section_items(
    section_extra: dict[str, Any],
    *,
    admin_preview: bool = False,
) -> list[dict[str, Any]]:
    tournament_total = Tournament.objects.count()
    if admin_preview:
        upcoming = _upcoming_events()
        event_total = upcoming.count()
        return build_catalog_stats_items(
            upcoming,
            tournament_total=tournament_total,
            team_total=Performer.objects.count(),
            event_total=event_total,
        )
    upcoming = _upcoming_events()
    event_total = upcoming.count()
    team_total = Performer.objects.count()
    return build_catalog_stats_items(
        upcoming,
        tournament_total=tournament_total,
        team_total=team_total,
        event_total=event_total,
    )


def _homepage_catalog_blob_key(section_key: str, section_extra: dict[str, Any] | None = None) -> str:
    import hashlib
    import json

    # Hide/order flags are applied after the scan, so they must not force a new scan.
    volatile = {
        'catalog_hidden',
        'catalog_hidden_slots',
        'catalog_deleted',
        'catalog_order',
        'popular_competitions_card_order',
    }
    stable = {
        key: value
        for key, value in (section_extra or {}).items()
        if key not in volatile
    }
    digest = hashlib.sha1(
        json.dumps(stable, sort_keys=True, default=str).encode()
    ).hexdigest()[:12]
    return f'homepage-section:{section_key}:{digest}'


def build_big_events_items(section_extra: dict[str, Any]) -> list[dict[str, Any]]:
    """Bounded spotlight cards, respecting curation and public event lifecycle."""
    try:
        limit = max(1, min(12, int(section_extra.get('limit', 5))))
    except (TypeError, ValueError):
        limit = 5
    ids = section_extra.get('event_ids') or []
    if isinstance(ids, list) and ids:
        ids = list(dict.fromkeys(str(value) for value in ids))
        events = {event.event_id: event for event in _upcoming_events().filter(event_id__in=ids)}
        selected = [events[key] for key in ids if key in events][:limit]
    else:
        selected = list(_upcoming_events()[:limit])
    return [_event_to_section_item(event, '', index) for index, event in enumerate(selected)]


def build_homepage_catalog_section_items(
    section_key: str,
    section_extra: dict[str, Any],
    *,
    apply_hidden: bool = True,
    admin_preview: bool = False,
) -> list[dict[str, Any]] | None:
    if not section_uses_catalog(section_key, section_extra):
        return None
    if not admin_preview and section_key in CATALOG_ITEM_SECTION_KEYS:
        from cms.public_cache import get_stable_catalog_blob

        blob_key = _homepage_catalog_blob_key(section_key, section_extra)
        cached = get_stable_catalog_blob(blob_key)
        if isinstance(cached, list):
            items = cached
            return apply_catalog_hidden(items, section_extra) if apply_hidden else items
    scan_cap = ADMIN_PREVIEW_EVENT_SCAN_CAP if admin_preview else None
    builders = {
        'hero': build_hero_chip_items,
        'featured-events': build_featured_events_items,
        'big-events': build_big_events_items,
        'popular-competitions': build_popular_competitions_items,
        'teams': build_teams_section_items,
        'stats': build_stats_section_items,
    }
    builder = builders.get(section_key)
    if section_key == 'trending-teams':
        from cms.pages.catalogs.home_reference import league_team_items
        builder = league_team_items
    if builder:
        if section_key in ('featured-events', 'teams'):
            items = builder(section_extra, event_scan_cap=scan_cap)
        elif section_key == 'stats':
            items = builder(section_extra, admin_preview=admin_preview)
        else:
            items = builder(section_extra)
        if not admin_preview and section_key in CATALOG_ITEM_SECTION_KEYS:
            from cms.public_cache import set_stable_catalog_blob

            set_stable_catalog_blob(_homepage_catalog_blob_key(section_key, section_extra), items)
        return apply_catalog_hidden(items, section_extra) if apply_hidden else items
    if section_tab_labels(section_extra):
        items = build_featured_events_items(section_extra, event_scan_cap=scan_cap)
        return apply_catalog_hidden(items, section_extra) if apply_hidden else items
    return []


def finalize_homepage_catalog_items(
    items: list[dict[str, Any]],
    section: PageSection,
    *,
    include_hidden: bool,
) -> list[dict[str, Any]]:
    merged = merge_catalog_with_cms_items(items, section, include_hidden=include_hidden)
    if section.key == 'hero' and section.page.page_type == 'homepage':
        merged = select_hero_badges(merged, dict(section.extra or {}))
    if section.key == 'popular-competitions':
        from cms.catalog.popular_competitions_order import apply_popular_competitions_card_order

        merged = apply_popular_competitions_card_order(merged, dict(section.extra or {}))
    return merged
