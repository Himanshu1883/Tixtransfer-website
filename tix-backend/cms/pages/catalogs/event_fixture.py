"""Catalog-backed sections of an event's fixture page (/<tournament>-<match>-tickets).

The page mirrors the live storefront: this fixture's match card(s), each team's next fixtures,
the competitions they play in, and link lists of the home side's other home fixtures and the
away side's other away fixtures. Every list is an ordinary CMS section (``source: catalog``), so
admins can rename, hide, reorder and limit it like any other section; the items stay live.
"""
from __future__ import annotations

from typing import Any

from django.db import models

from api.models import Event, Tournament
from cms.models import PageSection, SitePage
from cms.pages.catalogs.homepage import _upcoming_events
from cms.pages.event_slug import resolve_event
from cms.pages.kinds import ENTITY_EVENT
from cms.public_cache import memoize_catalog_rows

# Section key -> default item limit (an admin's ``extra.limit`` wins).
EVENT_FIXTURE_SECTION_LIMITS = {
    'fixture-matches': 6,
    'team-a-fixtures': 20,
    'team-b-fixtures': 20,
    'related-competitions': 6,
    'team-a-home-fixtures': 24,
    'team-b-away-fixtures': 24,
}


# Seeded event sections (cms/pages/factory.py `_seed_event_detail_sections`): their original
# sort order, and where they belong on a fixture page (sort order, visible).
SEEDED_SORT_ORDER = {'event-facts': 15, 'related-events': 20, 'about': 30, 'how-to-buy': 40, 'faqs': 60}
SEEDED_DEFAULT_LAYOUT = {
    'event-facts': (16, False),
    'related-events': (21, False),
    'about': (100, True),
    'how-to-buy': (110, True),
    'faqs': (120, True),
}


@memoize_catalog_rows
def _resolve_page_event(event_id: str) -> Event | None:
    return resolve_event(event_id)


def page_event(page: SitePage) -> Event | None:
    extra = page.extra or {}
    if extra.get('entity_kind') != ENTITY_EVENT:
        return None
    event_id = str(extra.get('catalog_id') or extra.get('event_id') or '').strip()
    if not event_id:
        return None
    from django.db import connection
    # Admin transactions must see their own changes; public reads share the
    # fixture across sections only for the current response.
    return resolve_event(event_id) if connection.in_atomic_block else _resolve_page_event(event_id)


def _limit(section: PageSection | None, key: str) -> int:
    raw = (section.extra or {}).get('limit') if section is not None else None
    try:
        return max(1, int(raw or EVENT_FIXTURE_SECTION_LIMITS[key]))
    except (TypeError, ValueError):
        return EVENT_FIXTURE_SECTION_LIMITS[key]


def remember_event_records(rows):
    from cms.catalog.event_cards import remember_event_records as remember

    return remember(rows)


def _card(event: Event, index: int) -> dict[str, Any]:
    from cms.pages.catalogs.entity_detail import _event_item

    return _event_item(event, index)


def _team(event: Event, side: str) -> tuple[str, str]:
    return (getattr(event, f'team_id_{side}') or '').strip(), (getattr(event, f'team_name_{side}') or '').strip()


def _team_q(team_id: str, name: str, *, home: bool | None = None) -> models.Q:
    home_q = models.Q(team_id_a=team_id) if team_id else models.Q(team_name_a__iexact=name)
    away_q = models.Q(team_id_b=team_id) if team_id else models.Q(team_name_b__iexact=name)
    if home is True:
        return home_q
    if home is False:
        return away_q
    return home_q | away_q


def _same_competition(qs, event: Event):
    if event.tournament_id_external:
        return qs.filter(tournament_id_external=event.tournament_id_external)
    if event.tournament_id:
        return qs.filter(tournament_id=event.tournament_id)
    return qs.filter(tournament_name=event.tournament_name) if event.tournament_name else qs.none()


def fixture_matches(event: Event, limit: int) -> list[dict[str, Any]]:
    """This fixture's match card(s): the event itself, plus any other upcoming date of the same
    pairing (a replay, a second leg listed under the same name)."""
    others = _upcoming_events().filter(match_name=event.match_name).exclude(event_id=event.event_id) if event.match_name else []
    events = [event, *remember_event_records(list(others[: max(0, limit - 1)]))]
    return [_card(row, index) for index, row in enumerate(events)]


def team_fixtures(event: Event, side: str, limit: int) -> list[dict[str, Any]]:
    team_id, name = _team(event, side)
    if not team_id and not name:
        return []
    qs = _upcoming_events().filter(_team_q(team_id, name)).exclude(event_id=event.event_id).order_by('match_date')
    rows = remember_event_records(list(qs[:limit]))
    if not rows:
        # Knockout placeholders (1B, W47, …) only exist on this fixture. Live still lists
        # the same card under each side's heading.
        return [_card(event, 0)]
    return [_card(row, index) for index, row in enumerate(rows)]


def side_fixtures(event: Event, side: str, limit: int) -> list[dict[str, Any]]:
    """The home side's other home fixtures (side 'a') or the away side's other away fixtures
    (side 'b') in the same competition, as links."""
    team_id, name = _team(event, side)
    if not team_id and not name:
        return []
    qs = _same_competition(_upcoming_events().filter(_team_q(team_id, name, home=side == 'a')), event)
    rows = remember_event_records(list(qs.exclude(event_id=event.event_id).order_by('match_date')[:limit]))
    return [_card(row, index) for index, row in enumerate(rows)]


def related_competitions(event: Event, limit: int) -> list[dict[str, Any]]:
    """This fixture's competition first, then the other competitions either team plays in."""
    from cms.pages.tournament_slug import tournament_public_href

    tournaments: list[Tournament] = []
    if event.tournament_id:
        own = Tournament.objects.filter(pk=event.tournament_id).first()
        if own:
            tournaments.append(own)
    team_q = models.Q()
    for side in ('a', 'b'):
        team_id, name = _team(event, side)
        if team_id or name:
            team_q |= _team_q(team_id, name)
    if team_q:
        ids = (
            _upcoming_events().filter(team_q).exclude(tournament_id=None)
            .order_by().values_list('tournament_id', flat=True).distinct()
        )
        seen = {row.pk for row in tournaments}
        for row in Tournament.objects.filter(pk__in=list(ids)).order_by('tournament_name'):
            if row.pk not in seen:
                tournaments.append(row)
                seen.add(row.pk)
    items: list[dict[str, Any]] = []
    for index, tournament in enumerate(tournaments[:limit]):
        href = tournament_public_href(tournament)
        items.append({
            'id': f'competition-{tournament.pk}',
            'title': f'{tournament.tournament_name} Tickets',
            'subtitle': '',
            'body': '',
            'slug': href.strip('/'),
            'href': href,
            'image_url': '',
            'badge': '',
            'is_visible': True,
            'sort_order': (index + 1) * 10,
            'extra': {'source': 'catalog', 'entity_type': 'tournament', 'entity_id': str(tournament.pk)},
        })
    return items


def build_event_breadcrumbs(event: Event) -> list[dict[str, str]]:
    """Home › <competition's own trail> › <home team>, like the live fixture page (Sports ›
    Football › Premier League › Arsenal). Falls back to Home › Sports when the competition has
    no CMS page."""
    from cms.pages.catalogs.tournament_entity import build_tournament_breadcrumbs
    from cms.pages.kinds import ENTITY_TOURNAMENT

    crumbs: list[dict[str, str]] = []
    from cms.seo_routes import first_entity_page
    tournament_page = first_entity_page(
        (ENTITY_TOURNAMENT,), event.tournament_id, entity_id=False, page_type=SitePage.TYPE_ENTITY_DETAIL,
    ) if event.tournament_id else None
    if tournament_page is not None:
        crumbs = [dict(crumb) for crumb in build_tournament_breadcrumbs(tournament_page)]
    if not crumbs:
        crumbs = [{'href': '/', 'label': 'Home'}, {'href': '/sports-tickets', 'label': 'Sports'}]
    from cms.catalog.navigation import football_events_filter
    football = Event.objects.filter(pk=event.pk).filter(football_events_filter()).exists()
    if not football:
        # Imported rugby/F1/music pages may carry a legacy football trail. Team routes
        # refer to football performers, so do not link a rugby side into them.
        # The hub follows the event's category: a music show is never under Sports.
        from cms.pages.catalogs.tournament_entity import (
            MUSIC_MARKERS, NON_FOOTBALL_HUBS, music_genre_crumbs, music_tournament_label,
        )
        blob = ' '.join(str(value or '') for value in (event.parent_category_name, event.category_name, event.subcategory_name)).lower()
        hub_key = 'music' if any(marker in blob for marker in MUSIC_MARKERS) else 'sports'
        hub_label, hub_href = NON_FOOTBALL_HUBS[hub_key]
        crumbs = [{'href': '/', 'label': 'Home'}, {'href': hub_href, 'label': hub_label}]
        if hub_key == 'music':
            crumbs.extend(music_genre_crumbs(blob))
        if tournament_page is not None:
            from cms.seo_routes import page_path
            name = event.tournament_name or tournament_page.title
            crumbs.append({'href': page_path(tournament_page),
                           'label': music_tournament_label(name) if hub_key == 'music' else name})
        return crumbs
    if not crumbs or crumbs[0].get('href') not in ('/', '/en', '/ar'):
        crumbs.insert(0, {'href': '/', 'label': 'Home'})
    team_id, team_name = _team(event, 'a')
    href = team_page_href(team_id) if team_id else ''
    if href:
        crumbs.append({'href': href, 'label': team_name})
    return crumbs


def apply_shared_reviews(payload: dict[str, Any], page: SitePage, event: Event) -> None:
    """Football fixture pages show the same "What Football Fans Say About Us" reviews as team and
    tournament pages (the football hub's reviews section) instead of the single review event pages
    are seeded with. A reviews section an admin edited here is left as it is."""
    from cms.pages.catalogs.homepage import FOOTBALL_CATEGORY_FILTER
    from cms.pages.catalogs.team_entity import _hub_section_items, _hub_section_snapshot
    from cms.preserve import is_cms_preserved

    sections = [row for row in payload.get('sections') or [] if row.get('key') == 'reviews']
    if not sections or is_cms_preserved((page.sections.filter(key='reviews').values_list('extra', flat=True).first()) or {}):
        return
    if not Event.objects.filter(pk=event.pk).filter(FOOTBALL_CATEGORY_FILTER).exists():
        return
    hub, items = _hub_section_snapshot('reviews'), _hub_section_items('reviews')
    if not items:
        return
    for row in sections:
        for field in ('heading', 'subheading', 'body', 'cta_label', 'cta_href'):
            if hub.get(field):
                row[field] = hub[field]
        row['extra'] = {**(row.get('extra') or {}), **(hub.get('extra') or {})}
        row['items'] = items


def fixture_teams(event: Event) -> list[dict[str, str]]:
    """Both sides of the fixture, for the team-fixture sections' headers and "all tickets" links."""
    teams = []
    for side in ('a', 'b'):
        team_id, name = _team(event, side)
        if name:
            teams.append({
                'side': side,
                'team_id': team_id,
                'name': name,
                'href': team_page_href(team_id) if team_id else '',
                'image_url': (getattr(event, f'team_image_{side}') or '').strip(),
            })
    return teams


def team_page_href(team_id: str) -> str:
    """The team's public page. Some teams have more than one CMS page (e.g. `arsenal-tickets` and a
    later `arsenal`); the one carrying the storefront URL is the real one."""
    from cms.pages.kinds import ENTITY_TEAM

    from cms.seo_routes import entity_pages

    pages = entity_pages((ENTITY_TEAM,), team_id, entity_id=False, page_type=SitePage.TYPE_ENTITY_DETAIL)
    for page in pages:
        if (page.extra or {}).get('storefront_href'):
            return str(page.extra['storefront_href'])
    return f'/{pages[0].slug}' if pages else ''


def build_event_fixture_section_items(section_key: str, page: SitePage, section: PageSection | None = None) -> list[dict] | None:
    if section_key not in EVENT_FIXTURE_SECTION_LIMITS:
        return None
    event = page_event(page)
    if event is None:
        return []
    limit = _limit(section, section_key)
    if section_key == 'fixture-matches':
        return fixture_matches(event, limit)
    if section_key == 'team-a-fixtures':
        return team_fixtures(event, 'a', limit)
    if section_key == 'team-b-fixtures':
        return team_fixtures(event, 'b', limit)
    if section_key == 'related-competitions':
        return related_competitions(event, limit)
    if section_key == 'team-a-home-fixtures':
        return side_fixtures(event, 'a', limit)
    return side_fixtures(event, 'b', limit)


def event_fixture_section_specs(event: Event) -> list[dict[str, Any]]:
    """Default headings and order of the catalog-backed sections (sort orders leave room for the
    imported editorial sections between 100 and 800)."""
    match = (event.match_name or '').strip() or 'This fixture'
    _, team_a = _team(event, 'a')
    _, team_b = _team(event, 'b')
    specs = [{'key': 'fixture-matches', 'heading': f'{match} Matches', 'sort_order': 20}]
    if team_a:
        specs.append({'key': 'team-a-fixtures', 'heading': f'{team_a} Matches', 'sort_order': 30})
    if team_b:
        specs.append({'key': 'team-b-fixtures', 'heading': f'{team_b} Matches', 'sort_order': 40})
    specs.append({'key': 'related-competitions', 'heading': 'Related Competitions', 'sort_order': 900})
    if team_a:
        specs.append({'key': 'team-a-home-fixtures', 'heading': f'Other {team_a} Home Fixtures', 'sort_order': 910})
    if team_b:
        specs.append({'key': 'team-b-away-fixtures', 'heading': f'Other {team_b} Away Fixtures', 'sort_order': 920})
    return specs


def ensure_event_fixture_sections(page: SitePage, event: Event) -> None:
    """Add the catalog-backed sections a fixture page needs (existing rows, and admin edits, are
    left alone)."""
    from cms.preserve import is_cms_preserved

    for spec in event_fixture_section_specs(event):
        PageSection.objects.get_or_create(
            page=page,
            key=spec['key'],
            defaults={
                'heading': spec['heading'],
                'sort_order': spec['sort_order'],
                'is_visible': True,
                'extra': {'source': 'catalog', 'layout': 'event_fixtures', 'limit': EVENT_FIXTURE_SECTION_LIMITS[spec['key']]},
            },
        )
    # Seeded defaults still where seeding put them (never moved by an admin): the generic copy
    # goes below the match lists, and the two that repeat what the page now shows are hidden
    # ("Event details" = the summary card, "More events like this" = the team fixtures).
    for section in page.sections.filter(key__in=SEEDED_DEFAULT_LAYOUT):
        sort_order, visible = SEEDED_DEFAULT_LAYOUT[section.key]
        if is_cms_preserved(section.extra) or section.sort_order != SEEDED_SORT_ORDER[section.key]:
            continue
        section.sort_order = sort_order
        section.is_visible = section.is_visible and visible
        section.save(update_fields=['sort_order', 'is_visible', 'updated_at'])


def align_fixture_introduction(payload, event):
    """Keep an explicit current-fixture schedule aligned without changing historical prose."""
    import calendar
    import re
    from cms.event_lifecycle import effective_start
    from cms.module_copy import event_timezone
    start, zone = effective_start(event), event_timezone(event)
    if not start or not zone:
        return
    local = start.astimezone(zone)
    months = '|'.join(calendar.month_name[1:])
    weekdays = '|'.join(calendar.day_name)
    pattern = re.compile(
        rf'(fixture (?:is )?scheduled for )(?:(?:{weekdays}),?\s+)?'
        rf'\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{months})\s+20\d{{2}}'
        rf'\s+at\s+\d{{1,2}}:\d{{2}}\s*(?:AM|PM|GMT|BST|UTC|CET|CEST)\b', re.I)
    schedule = local.strftime('%A') + f' {local.day} {calendar.month_name[local.month]} {local.year} at ' + local.strftime('%H:%M %Z')
    def align(value):
        if isinstance(value, str):
            return pattern.sub(lambda match: match[1] + schedule, value)
        if isinstance(value, list):
            return [align(item) for item in value]
        if isinstance(value, dict):
            return {key: align(item) if key in ('text', 'html', 'body', 'content', 'children') else item for key, item in value.items()}
        return value
    for section in payload.get('sections', []):
        if section.get('key') in ('hero', 'intro', 'introduction', 'intro-marketplace'):
            section['body'] = align(section.get('body', ''))
            if (section.get('extra') or {}).get('blocks'):
                section['extra'] = {**section['extra'], 'blocks': align(section['extra']['blocks'])}
