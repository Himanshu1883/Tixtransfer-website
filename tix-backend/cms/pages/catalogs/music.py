from __future__ import annotations

from typing import Any

from django.utils.text import slugify

from api.models import Event, Performer
from cms.catalog.curation import apply_catalog_hidden
from cms.pages.catalogs.category_hub import resolve_category_hub_catalog_extra
from cms.pages.catalogs.homepage import (
    _category_blob,
    _event_to_section_item,
    _limit_per_tab,
    _section_limit,
    _tournament_to_section_item,
    _upcoming_events,
)
from cms.models import PageSection, SitePage
from cms.catalog.navigation import MUSIC_CATEGORY_FILTER, category_filter_from_extra

MUSIC_HUB_SLUG = 'music-show-tickets'
MUSIC_HREF_PREFIX = '/music-tickets'

MUSIC_CATALOG_SECTION_KEYS = frozenset(
    {
        'upcoming-fixtures',
        'featured-fixtures',
        'popular-competitions',
        'teams',
        'stats',
        'major-leagues',
    }
)

def section_uses_music_catalog(section: PageSection, page: SitePage) -> bool:
    if page.page_type == SitePage.TYPE_DIRECTORY:
        from cms.pages.catalogs.directory_hub import directory_uses_music_catalog

        return directory_uses_music_catalog(section, page)
    if page.page_type != SitePage.TYPE_CATEGORY_HUB:
        return False
    nav_slug = (page.extra or {}).get('catalog_nav_slug') or page.slug
    if nav_slug != MUSIC_HUB_SLUG:
        return False
    extra = section.extra or {}
    if extra.get('source') == 'cms':
        return False
    if extra.get('source') == 'catalog':
        return True
    return section.key in MUSIC_CATALOG_SECTION_KEYS


def _music_filter(extra: dict[str, Any]):
    return category_filter_from_extra(extra) or MUSIC_CATEGORY_FILTER


def _music_events(limit: int, extra: dict[str, Any]) -> list[Event]:
    return list(
        _upcoming_events()
        .filter(_music_filter(extra))
        .order_by('match_date', 'match_name')[:limit]
    )


def _music_tournaments(limit: int, extra: dict[str, Any]):
    from api.models import Tournament
    from cms.catalog.tournament_order import sort_tournaments

    category_filter = _music_filter(extra)
    events_qs = _upcoming_events().filter(category_filter).exclude(tournament_id__isnull=True)
    tournament_ids = list(events_qs.values_list('tournament_id', flat=True).distinct())
    if not tournament_ids:
        rows = list(Tournament.objects.filter(category_filter).order_by('-total_match')[:limit])
    else:
        rows = list(Tournament.objects.filter(tournament_id__in=tournament_ids))
        rows = sort_tournaments(rows, extra, limit=limit)
    return rows[:limit]


def _performer_slug(performer: Performer) -> str:
    return slugify(performer.name or performer.performer_id)[:80] or performer.performer_id


def build_upcoming_shows_items(section_extra: dict[str, Any], extra: dict[str, Any]) -> list[dict[str, Any]]:
    limit = _section_limit(section_extra, 12)
    items: list[dict[str, Any]] = []
    for index, event in enumerate(_music_events(limit, extra)):
        items.append(_event_to_section_item(event, '', (index + 1) * 10))
    return items


def build_featured_shows_items(section_extra: dict[str, Any], extra: dict[str, Any]) -> list[dict[str, Any]]:
    limit = _section_limit(section_extra, 8)
    items: list[dict[str, Any]] = []
    for index, event in enumerate(_music_events(limit, extra)):
        items.append(_event_to_section_item(event, section_extra.get('badge', ''), (index + 1) * 10))
    return items


def _tab_for_tournament(tournament) -> str:
    blob = _category_blob(tournament.parent_category_name, tournament.category_name, tournament.tournament_name)
    if 'festival' in blob:
        return 'Festivals'
    if any(marker in blob for marker in ('comedy', 'theatre', 'theater', 'stand-up', 'stand up')):
        return 'Comedy & theatre'
    return 'Concerts'


def _tab_for_event(event: Event) -> str:
    blob = _category_blob(
        event.parent_category_name,
        event.category_name,
        event.subcategory_name,
        event.tournament_name,
    )
    if 'festival' in blob:
        return 'Festivals'
    if any(marker in blob for marker in ('comedy', 'theatre', 'theater', 'stand-up', 'stand up')):
        return 'Comedy & theatre'
    return 'Concerts'


def build_music_popular_competitions_items(section_extra: dict[str, Any], extra: dict[str, Any]) -> list[dict[str, Any]]:
    from cms.catalog.popular_competitions import build_shared_popular_competitions_catalog

    return build_shared_popular_competitions_catalog(section_extra)


def build_popular_artists_items(section_extra: dict[str, Any], extra: dict[str, Any]) -> list[dict[str, Any]]:
    limit = _section_limit(section_extra, 24)
    performers: dict[str, Performer] = {}
    for event in _music_events(200, extra):
        for performer in (event.performer_a, event.performer_b):
            if performer is None:
                continue
            performers[performer.performer_id] = performer
    rows = sorted(performers.values(), key=lambda p: (p.name or '').casefold())
    items: list[dict[str, Any]] = []
    for index, performer in enumerate(rows[:limit]):
        slug = _performer_slug(performer)
        name_key = (performer.name or '').strip().lower()
        blurb = ''
        items.append(
            {
                'id': performer.performer_id,
                'title': performer.name or performer.performer_id,
                'subtitle': '',
                'body': blurb,
                'slug': slug,
                'href': f'{MUSIC_HREF_PREFIX}/concert/{slug}',
                'image_url': performer.image or '',
                'badge': '',
                'is_visible': True,
                'sort_order': (index + 1) * 10,
                'extra': {
                    'source': 'catalog',
                    'entity_type': 'performer',
                    'entity_id': performer.performer_id,
                },
            }
        )
    return items


def build_music_major_leagues_items(section_extra: dict[str, Any], extra: dict[str, Any]) -> list[dict[str, Any]]:
    from cms.pages.music_category_pages import category_directory_items
    return category_directory_items()


def build_music_category_hub_section_items(
    section_key: str,
    page: SitePage,
    section: PageSection,
    *,
    apply_hidden: bool = True,
    admin_preview: bool = False,
) -> list[dict[str, Any]] | None:
    if not section_uses_music_catalog(section, page):
        return None
    merged = resolve_category_hub_catalog_extra(page, section)
    section_extra = dict(section.extra or {})
    builders = {
        'upcoming-fixtures': lambda: build_upcoming_shows_items(section_extra, merged),
        'featured-fixtures': lambda: build_featured_shows_items(section_extra, merged),
        'popular-competitions': lambda: build_music_popular_competitions_items(section_extra, merged),
        'teams': lambda: build_popular_artists_items(section_extra, merged),
        'major-leagues': lambda: build_music_major_leagues_items(section_extra, merged),
    }
    builder = builders.get(section_key)
    if not builder:
        return None
    items = builder()
    return apply_catalog_hidden(items, section_extra) if apply_hidden else items
