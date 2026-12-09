"""Sports category pages (/sports-tickets/<slug>, e.g. basketball-tickets).

A category page is an ``entity_detail`` SitePage with ``extra.entity_kind = 'sports_category'``.
Its sections use the same keys and shapes as the /sports-tickets hub, so the storefront maps both
the same way. Four sections are filled from the catalog for the page's categories
(``extra.category_ids``, children included); everything else is editor content.
"""

from __future__ import annotations

from typing import Any

from django.db.models import Q

from api.models import Category, Tournament
from cms.models import PageSection, SitePage
from cms.pages.catalogs.homepage import (
    _section_limit,
    _team_keys_from_events,
    _tournament_to_section_item,
    _upcoming_events,
    _years_experience_value,
    build_catalog_stats_items,
)
from cms.pages.kinds import ENTITY_SPORTS_CATEGORY

SPORTS_CATEGORY_CATALOG_SECTION_KEYS = frozenset(
    {
        'upcoming-fixtures',
        'popular-competitions',
        'stats',
        'major-tournaments',
    }
)


def is_sports_category_page(page: SitePage | None) -> bool:
    return page is not None and (page.extra or {}).get('entity_kind') == ENTITY_SPORTS_CATEGORY


def sports_category_name(page: SitePage) -> str:
    return str((page.extra or {}).get('title') or page.title or 'Sports').strip()


def _page_category_ids(page: SitePage) -> list[int]:
    ids: list[int] = []
    for raw in (page.extra or {}).get('category_ids') or []:
        try:
            ids.append(int(raw))
        except (TypeError, ValueError):
            continue
    return ids


def category_subtree_ids(category_ids: list[int]) -> set[int]:
    """The given categories and all their descendants."""
    found: set[int] = set()
    frontier = set(category_ids)
    while frontier:
        found |= frontier
        frontier = set(
            Category.objects.filter(parent_id__in=frontier).exclude(pk__in=found).values_list('pk', flat=True)
        )
    return found


def _flat_catalog_tournament_ids(page: SitePage):
    """Use the same read-only taxonomy as navigation after a flattened supplier reset."""
    if not is_sports_category_page(page):
        return None
    from cms.catalog.navigation import _category_tournament_cascade_rows
    for row in _category_tournament_cascade_rows('{}', False, True):
        if row['href'] == '/' + page.slug:
            return [child['extra']['entity_id'] for child in row['children']]
    return None


def sports_category_events_qs(page: SitePage):
    """Upcoming events in the page's categories; none for a CMS-only category."""
    if (page.extra or {}).get('entity_kind') == 'music_show_category':
        from django.utils.text import slugify
        from cms.catalog.event_filters import music_kind_filter_q
        kind = slugify((page.extra or {}).get('category_slug') or page.slug).removesuffix('-tickets')
        if kind in ('concert', 'sightseeing', 'stand-up-comedy', 'award-show', 'festivals', 'ballet-and-dance', 'alternative-indie'):
            return _upcoming_events().filter(music_kind_filter_q(kind))
    tournament_ids = _flat_catalog_tournament_ids(page)
    ids = category_subtree_ids(_page_category_ids(page))
    if not ids and not tournament_ids:
        return _upcoming_events().none()
    names = list(Category.objects.filter(pk__in=ids).values_list('name', flat=True))
    # Events carry both the category FK and denormalised names; older rows may only have names.
    return _upcoming_events().filter(
        Q(category_id__in=ids) | Q(category_name__in=names) | Q(subcategory_name__in=names)
        | Q(tournament_id__in=tournament_ids or [])
    )


def sports_category_tournaments(page: SitePage) -> list[Tournament]:
    tournament_ids = _flat_catalog_tournament_ids(page)
    ids = category_subtree_ids(_page_category_ids(page))
    if not ids and not tournament_ids:
        return []
    # Supplier rows can arrive without a name; they would show as a raw id on the cards.
    return list(
        Tournament.objects.filter(Q(category_id__in=ids) | Q(pk__in=tournament_ids or []))
        .exclude(tournament_name__regex=r'^\s*$')
        .order_by('-total_match', 'tournament_name')
    )


def _tournament_card(tournament: Tournament, tab: str, sort_order: int) -> dict[str, Any]:
    """Tournament card linking to the tournament's own storefront page."""
    from cms.pages.tournament_slug import tournament_page_slug

    item = _tournament_to_section_item(tournament, tab, sort_order)
    item['href'] = (tournament.storefront_href or '').strip() or f'/{tournament_page_slug(tournament)}'
    return item


def build_category_upcoming_items(page: SitePage, section_extra: dict[str, Any]) -> list[dict[str, Any]]:
    from cms.catalog.event_cards import event_to_cms_section_item

    try:
        limit = max(1, min(int(section_extra.get('limit') or 24), 100))
    except (TypeError, ValueError):
        limit = 30
    events = sports_category_events_qs(page).order_by('match_date', 'match_name')[:limit]
    return [event_to_cms_section_item(event, '', (index + 1) * 10) for index, event in enumerate(events)]


def build_category_popular_items(page: SitePage, section_extra: dict[str, Any]) -> list[dict[str, Any]]:
    """The category's tournaments as one tab named after the category (the section's first tab)."""
    tabs = section_extra.get('tabs') if isinstance(section_extra.get('tabs'), list) else []
    tab = str(tabs[0]).strip() if tabs else sports_category_name(page)
    limit = _section_limit(section_extra, 12)
    return [
        _tournament_card(tournament, tab, (index + 1) * 10)
        for index, tournament in enumerate(sports_category_tournaments(page)[:limit])
    ]


def build_category_browse_items(page: SitePage, section_extra: dict[str, Any]) -> list[dict[str, Any]]:
    limit = _section_limit(section_extra, 24)
    return [
        _tournament_card(tournament, '', (index + 1) * 10)
        for index, tournament in enumerate(sports_category_tournaments(page)[:limit])
    ]


def build_category_stats_items(page: SitePage) -> list[dict[str, Any]]:
    qs = sports_category_events_qs(page)
    event_count = qs.count()
    if not event_count:
        # Nothing on sale in this sport yet: show the sports-wide figures rather than a row of zeros.
        from cms.pages.catalogs.sports import build_sports_stats_items

        return build_sports_stats_items({}, _sports_hub_filter_extra())
    tournament_count = len(sports_category_tournaments(page))
    team_count = len(_team_keys_from_events(qs))
    rows = [
        ('Tournaments', str(tournament_count), ''),
        ('Teams', f'{team_count}+', ''),
        ('Events', f'{event_count}+', ''),
        ('Years Experience', _years_experience_value(), ''),
    ]
    # Some sports have no teams (F1 sessions, boxing cards): skip a tile that would read "0+".
    rows = [row for row in rows if row[1].rstrip('+') != '0']
    return build_catalog_stats_items(
        qs,
        stat_rows=rows,
        tournament_total=tournament_count,
        team_total=team_count,
        event_total=event_count,
    )


def sports_category_uses_catalog(section: PageSection, page: SitePage) -> bool:
    if not is_sports_category_page(page):
        return False
    extra = section.extra or {}
    if extra.get('source') == 'cms':
        return False
    return section.key in SPORTS_CATEGORY_CATALOG_SECTION_KEYS


def build_sports_category_section_items(
    section_key: str,
    page: SitePage,
    section: PageSection | None = None,
) -> list[dict[str, Any]] | None:
    """Catalog items for a category page section; ``None`` = use the section's stored items."""
    if section is None:
        section = page.sections.filter(key=section_key).first()
    if section is None or not sports_category_uses_catalog(section, page):
        return None
    section_extra = dict(section.extra or {})
    if section_key == 'upcoming-fixtures':
        return build_category_upcoming_items(page, section_extra)
    if section_key == 'popular-competitions':
        return build_category_popular_items(page, section_extra)
    if section_key == 'major-tournaments':
        return build_category_browse_items(page, section_extra)
    if section_key == 'stats':
        return build_category_stats_items(page)
    return None


def apply_sports_category_section_content(payload: dict[str, Any], section: PageSection, page: SitePage) -> dict[str, Any]:
    """`why-us` carries the site-wide sports stats row, the same as on the hub."""
    if not is_sports_category_page(page) or section.key != 'why-us':
        return payload
    from cms.pages.catalogs.sports import build_sports_stats_items

    extra = dict(payload.get('extra') or {})
    if 'stats' not in (section.extra or {}):
        extra['stats'] = build_sports_stats_items({}, _sports_hub_filter_extra())
    extra.setdefault('layout', 'benefits_with_stats')
    payload['extra'] = extra
    return payload


def _sports_hub_filter_extra() -> dict[str, Any]:
    """The /sports-tickets hub's catalog filter (the whole Sports tree minus football)."""
    hub = SitePage.objects.filter(slug='sports-tickets', page_type=SitePage.TYPE_CATEGORY_HUB).first()
    if hub is None:
        return {}
    from cms.pages.catalogs.category_hub import resolve_category_hub_catalog_extra

    return resolve_category_hub_catalog_extra(hub)
