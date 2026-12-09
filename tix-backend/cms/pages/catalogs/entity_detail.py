from __future__ import annotations

from django.db import models
from api.models import Event
from cms.pages.event_slug import resolve_event
from cms.pages.kinds import ENTITY_ARTIST, ENTITY_EVENT, ENTITY_TEAM, ENTITY_TOURNAMENT
from cms.catalog.event_filters import is_concert_event, tournament_events_filter_q
from cms.pages.catalogs.homepage import FOOTBALL_CATEGORY_FILTER, MUSIC_MARKERS, _category_blob, _upcoming_events
from cms.models import SitePage


def _team_events_qs(page: SitePage):
    extra = page.extra or {}
    catalog_id = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
    title = str(extra.get('title') or page.title or '').strip()
    if extra.get('sport') == 'unspecified' or (not catalog_id and not title):
        return _upcoming_events().none()
    qs = _upcoming_events().filter(FOOTBALL_CATEGORY_FILTER)
    identity = models.Q()
    if catalog_id:
        identity |= models.Q(team_id_a=catalog_id) | models.Q(team_id_b=catalog_id)
    if title:
        identity |= models.Q(team_name_a__iexact=title) | models.Q(team_name_b__iexact=title)
    qs = qs.filter(identity)
    from cms.catalog.event_filters import apply_team_competition_scope
    return apply_team_competition_scope(qs, extra)


def _is_home_event(event: Event, team_name: str, catalog_id: str) -> bool:
    if catalog_id and event.team_id_a == catalog_id:
        return True
    if team_name and event.team_name_a and event.team_name_a.lower() == team_name.lower():
        return True
    return False


def enrich_team_page_extra(page: SitePage, *, persist: bool = True) -> None:
    if getattr(page, '_team_extra_enriched', False):
        return
    extra = dict(page.extra or {})
    if extra.get('entity_kind') != ENTITY_TEAM:
        return
    title = str(extra.get('title') or page.title or '').strip()
    catalog_id = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
    qs = _team_events_qs(page).order_by('match_date')
    event = None
    for row in qs:
        if _is_home_event(row, title, catalog_id):
            event = row
            break
    if event is None:
        event = qs.first()
    if event:
        extra.setdefault('stadium_name', event.stadium_name or '')
        extra.setdefault('city_name', event.city_name or '')
        extra.setdefault('league_name', event.tournament_name or event.parent_category_name or '')
        extra.setdefault('country_name', event.country_name or '')
        if not extra.get('subtitle'):
            extra['subtitle'] = event.tournament_name or extra.get('subtitle') or ''
        if event.stadium_image and not extra.get('image_url'):
            extra['image_url'] = event.stadium_image
        elif event.team_image_a and not extra.get('image_url'):
            extra['image_url'] = event.team_image_a
    changed = extra != (page.extra or {})
    page.extra = extra
    page._team_extra_enriched = True
    if persist and changed:
        page.save(update_fields=['extra', 'updated_at'])


def team_display_context(page: SitePage) -> dict:
    extra = page.extra or {}
    name = str(extra.get('title') or page.title or 'Team').strip()
    stadium = str(extra.get('stadium_name') or '').strip()
    city = str(extra.get('city_name') or '').strip()
    league = str(extra.get('league_name') or extra.get('subtitle') or '').strip()
    image_url = str(extra.get('image_url') or '').strip()
    return {
        'name': name,
        'stadium': stadium,
        'city': city,
        'league': league,
        'image_url': image_url,
    }


def _catalog_team_grid_item(row: dict, index: int) -> dict:
    page_slug = row.get('cms_page_slug') or row.get('slug') or ''
    event_count = int(row.get('event_count') or 0)
    subtitle = row.get('subtitle') or ''
    if event_count and not subtitle:
        subtitle = f'{event_count} events'
    return {
        'id': row.get('id') or row.get('slug') or str(index),
        'title': row.get('title') or '',
        'subtitle': subtitle,
        'body': '',
        'slug': row.get('slug') or '',
        'href': f'/{page_slug}' if page_slug else (row.get('href') or ''),
        'image_url': row.get('image_url') or '',
        'badge': f'{event_count} events' if event_count else '',
        'is_visible': True,
        'sort_order': (index + 1) * 10,
        'extra': {
            'source': 'catalog',
            'entity_type': 'team',
            'entity_id': row.get('id') or '',
            'event_count': event_count,
            'api_href': row.get('api_href') or '',
        },
    }


def build_browse_other_teams_items(page: SitePage, limit: int = 28) -> list[dict]:
    from cms.pages.entity_catalog import build_teams_index

    extra = page.extra or {}
    catalog_id = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
    title = str(extra.get('title') or page.title or '').strip().lower()
    items: list[dict] = []
    for row in build_teams_index(limit=5000):
        row_id = str(row.get('id') or '').strip()
        row_title = str(row.get('title') or '').strip().lower()
        if catalog_id and row_id == catalog_id:
            continue
        if title and row_title == title:
            continue
        items.append(_catalog_team_grid_item(row, len(items)))
        if len(items) >= limit:
            break
    return items


def build_team_club_info_items(page: SitePage) -> list[dict]:
    extra = page.extra or {}
    ctx = team_display_context(page)
    country = str(extra.get('country_name') or '').strip()
    rows = [
        ('Club', ctx['name']),
        ('Stadium', f"{ctx['stadium']} ({ctx['city']})" if ctx['city'] and ctx['stadium'] else ctx['stadium']),
        ('League', ctx['league']),
        ('Home city', ctx['city']),
        ('Country', country),
    ]
    items: list[dict] = []
    for index, (label, value) in enumerate(rows, start=1):
        if not value or value == '—':
            continue
        items.append(
            {
                'id': f'club-info-{index}',
                'title': label,
                'subtitle': 'Info',
                'body': str(value),
                'slug': f'club-info-{index}',
                'href': '',
                'image_url': '',
                'badge': '',
                'is_visible': True,
                'sort_order': index * 10,
                'extra': {'source': 'catalog', 'entity_type': 'fact', 'entity_id': str(index)},
            }
        )
    return items


def _event_item(event: Event, index: int) -> dict:
    from cms.catalog.event_cards import event_to_cms_section_item

    return event_to_cms_section_item(
        event,
        '',
        (index + 1) * 10,
        badge=event.price_with_symbol or '',
        subtitle=event.tournament_name or '',
        body=event.stadium_name or event.city_name or '',
    )


def _page_event(page: SitePage) -> Event | None:
    extra = page.extra or {}
    if extra.get('entity_kind') != ENTITY_EVENT:
        return None
    event_id = str(extra.get('catalog_id') or extra.get('event_id') or '').strip()
    if not event_id:
        return None
    return resolve_event(event_id)


def event_related_events(page: SitePage, limit: int = 12) -> list[dict]:
    current = _page_event(page)
    if current is None:
        return []
    qs = _upcoming_events().exclude(event_id=current.event_id)
    if current.tournament_id_external:
        qs = qs.filter(tournament_id_external=current.tournament_id_external)
    elif current.tournament_id:
        qs = qs.filter(tournament_id=current.tournament_id)
    elif current.tournament_name:
        qs = qs.filter(tournament_name=current.tournament_name)
    else:
        qs = qs.filter(category_name=current.category_name) if current.category_name else qs.none()
    return [_event_item(event, i) for i, event in enumerate(qs[:limit])]


def build_event_facts_items(page: SitePage) -> list[dict]:
    event = _page_event(page)
    if event is None:
        return []
    rows = [
        ('Date', event.event_date_formatted or str(event.match_date or '')),
        ('Time', event.match_time or ''),
        ('Venue', event.stadium_name or ''),
        ('City', event.city_name or ''),
        ('Country', event.country_name or ''),
        ('Competition', event.tournament_name or ''),
        ('Category', event.category_name or event.parent_category_name or ''),
        ('From', event.price_with_symbol or str(event.price_start_from or '')),
    ]
    items: list[dict] = []
    for index, (label, value) in enumerate(rows, start=1):
        if not value:
            continue
        items.append(
            {
                'id': f'fact-{index}',
                'title': label,
                'subtitle': '',
                'body': str(value),
                'slug': f'fact-{index}',
                'href': '',
                'image_url': '',
                'badge': '',
                'is_visible': True,
                'sort_order': index * 10,
                'extra': {'source': 'catalog', 'entity_type': 'fact', 'entity_id': str(index)},
            }
        )
    return items


def entity_upcoming_events(page: SitePage, limit: int = 24) -> list[dict]:
    extra = page.extra or {}
    kind = extra.get('entity_kind') or ''
    if kind == 'music_show_category':
        from cms.pages.catalogs.sports_category import build_category_upcoming_items
        return build_category_upcoming_items(page, {'limit':limit})
    if kind == ENTITY_EVENT:
        return event_related_events(page, limit=limit)
    catalog_id = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
    title = str(extra.get('title') or page.title or '').strip()
    if not catalog_id and not title:
        return []

    if kind == ENTITY_ARTIST:
        matching = models.Q(match_name__icontains=title) if title else models.Q(pk__in=[])
        if catalog_id:
            matching |= models.Q(team_id_a=catalog_id) | models.Q(team_id_b=catalog_id)
        qs = _upcoming_events().filter(matching)
        filtered = list(qs[:limit])
        return [_event_item(event, i) for i, event in enumerate(filtered[:limit])]

    if kind == ENTITY_TEAM:
        qs = _team_events_qs(page)
    elif kind == 'city':
        names = [title, *(extra.get('catalog_city_names') or [])]
        matching = models.Q(pk__in=[])
        for name in names:
            if isinstance(name, str) and name.strip():
                matching |= models.Q(city_name__iexact=name.strip())
        qs = _upcoming_events().filter(matching).order_by('match_date')
    elif kind == 'country':
        names = [title, *(extra.get('catalog_country_names') or [])]
        matching = models.Q(pk__in=[])
        for name in names:
            if isinstance(name, str) and name.strip():
                matching |= models.Q(country_name__iexact=name.strip())
        qs = _upcoming_events().filter(matching).order_by('match_date')
    elif kind == 'venue':
        qs = _upcoming_events().filter(models.Q(stadium_id=catalog_id) | models.Q(stadium_name__iexact=title)).order_by('match_date')
    elif kind == ENTITY_TOURNAMENT:
        qs = _upcoming_events().filter(tournament_events_filter_q([catalog_id]))
    else:
        return []

    return [_event_item(event, i) for i, event in enumerate(qs[:limit])]


def build_entity_detail_section_items(
    section_key: str,
    page: SitePage,
    section: PageSection | None = None,
) -> list[dict] | None:
    from cms.pages.catalogs.sports_category import build_sports_category_section_items, is_sports_category_page
    from cms.pages.catalogs.team_entity import build_team_entity_section_items, team_section_template_key
    from cms.pages.catalogs.tournament_entity import (
        build_tournament_entity_section_items,
        tournament_section_template_key,
    )

    if (page.extra or {}).get('entity_kind') == 'music_show_category':
        from cms.pages.music_category_pages import section_items
        return section_items(section_key, page, section)
    if is_sports_category_page(page):
        return build_sports_category_section_items(section_key, page, section)
    if section is not None and (page.extra or {}).get('entity_kind') == ENTITY_TOURNAMENT and (section.extra or {}).get('source') == 'cms':
        return None

    effective_key = section_key
    if section is not None and (page.extra or {}).get('entity_kind') == ENTITY_TEAM:
        effective_key = team_section_template_key(section)
    elif section is not None and (page.extra or {}).get('entity_kind') == ENTITY_TOURNAMENT:
        effective_key = tournament_section_template_key(section)
    team_items = build_team_entity_section_items(effective_key, page, section=section)
    if team_items is not None:
        return team_items
    tournament_items = build_tournament_entity_section_items(effective_key, page, section=section)
    if tournament_items is not None:
        return tournament_items

    extra = page.extra or {}
    if extra.get('entity_kind') == ENTITY_EVENT:
        from cms.pages.catalogs.event_fixture import build_event_fixture_section_items

        fixture_items = build_event_fixture_section_items(section_key, page, section)
        if fixture_items is not None:
            return fixture_items
        if section_key == 'event-facts':
            return build_event_facts_items(page)
        if section_key in {'related-events', 'upcoming-events', 'upcoming-fixtures', 'featured-fixtures'}:
            try:
                limit = int(extra.get('fixtures_limit') or 12)
            except (TypeError, ValueError):
                limit = 12
            return event_related_events(page, limit=limit)
        return None
    if section_key == 'browse-other-teams':
        section = page.sections.filter(key='browse-other-teams').first()
        raw_limit = (section.extra or {}).get('limit') if section else None
        try:
            limit = int(raw_limit or 28)
        except (TypeError, ValueError):
            limit = 28
        return build_browse_other_teams_items(page, limit=limit)
    if section_key == 'club-info':
        return build_team_club_info_items(page)
    if section_key not in {'upcoming-events', 'upcoming-fixtures', 'featured-fixtures'}:
        return None
    extra = page.extra or {}
    try:
        limit = int(extra.get('fixtures_limit') or 12)
    except (TypeError, ValueError):
        limit = 12
    return entity_upcoming_events(page, limit=limit)
