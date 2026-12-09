from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from django.db import models

from api.models import Event, Tournament
from cms.models import PageSection, SitePage
from cms.pages.catalogs.entity_detail import _catalog_team_grid_item, _event_item, entity_upcoming_events
from cms.pages.catalogs.homepage import _upcoming_events
from cms.catalog.event_filters import tournament_events_filter_q
from cms.pages.kinds import ENTITY_TOURNAMENT
from cms.public_cache import memoize_catalog_rows

FOOTBALL_HUB_SLUG = 'football-tickets'
FIXED_TOURNAMENT_SECTION_KEYS = ('hero', 'upcoming-events', 'featured-fixtures', 'browse-teams', 'related-competitions', 'popular-competitions')

TOURNAMENT_ENTITY_SECTION_KEYS = [
    'hero',
    'featured-fixtures',
    'upcoming-events',
    'browse-teams',
    'popular-competitions',
    'intro-marketplace',
    'ticket-prices-by-club',
    'average-prices',
    'no-membership',
    'when-on-sale',
    'sold-out-guide',
    'standout-matches',
    'hospitality',
    'seat-guide',
    'away-tickets',
    'delivery-entry',
    'how-to-buy',
    'value-tips',
    'international-buyers',
    'season-overview',
    'previous-season',
    'winners-table',
    'history',
    'format',
    'records',
    'faqs',
    'data-source',
    'related-competitions',
    'stats',
    'why-us',
]

TOURNAMENT_CATALOG_SECTION_KEYS = frozenset({'featured-fixtures', 'upcoming-events', 'browse-teams', 'popular-competitions', 'related-competitions'})


def tournament_section_template_key(section: PageSection) -> str:
    extra = section.extra or {}
    return str(extra.get('template_key') or section.key or '').strip()


def tournament_template_keys_on_page(page: SitePage) -> set[str]:
    return {tournament_section_template_key(section) for section in page.sections.all()}


def find_tournament_section_by_template(page: SitePage, template_key: str) -> PageSection | None:
    for section in page.sections.all():
        if tournament_section_template_key(section) == template_key:
            return section
    return None


@memoize_catalog_rows
def _resolved_tournament_id(catalog_id: str, title: str) -> str:
    # Several sections use the same scope. Resolve it once per render, while
    # still checking current catalogue identity again on the next request.
    if catalog_id and not Tournament.objects.filter(pk=catalog_id).exists():
        # Imported editorial pages retain placeholder/old supplier IDs after a reset.
        # Rebind read-time only when the exact title identifies one live tournament.
        matches = list(Tournament.objects.filter(tournament_name__iexact=title).values_list('pk', flat=True)[:2]) if title else []
        if len(matches) == 1:
            catalog_id = str(matches[0])
    return catalog_id


def _tournament_events_qs(page: SitePage, *, now=None):
    extra = page.extra or {}
    catalog_id = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
    title = str(extra.get('title') or page.title or '').strip()
    if not catalog_id and not title:
        return _upcoming_events(now=now).none()
    catalog_id = _resolved_tournament_id(catalog_id, title)
    if catalog_id:
        qs = _upcoming_events(now=now).filter(tournament_events_filter_q([catalog_id]))
    elif title:
        qs = _upcoming_events(now=now).filter(tournament_name__iexact=title)
    else:
        qs = _upcoming_events(now=now).none()
    from cms.editions import page_edition
    from cms.models import EditionEvent
    edition = page_edition(page)
    return qs.filter(pk__in=EditionEvent.objects.filter(edition=edition).values('event_id')) if edition else qs


def build_tournament_teams_items(page: SitePage, limit: int | None = 32) -> list[dict]:
    from django.core.cache import cache

    from cms.public_cache import catalog_index_ttl, cache_version

    extra = page.extra or {}
    catalog_id = str(extra.get('catalog_id') or extra.get('entity_id') or page.slug).strip()
    cache_key = f'cms:tournament:teams:home-venue:v{cache_version()}:{catalog_id}:{limit}'
    cached = cache.get(cache_key)
    if isinstance(cached, list):
        return cached

    buckets: dict[str, dict[str, Any]] = {}
    home_venues: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    event_rows = (
        _tournament_events_qs(page)
        .order_by('match_date')
        .values(
            'team_id_a',
            'team_name_a',
            'team_image_a',
            'team_id_b',
            'team_name_b',
            'team_image_b',
            'stadium_name',
            'city_name',
        )[:600]
    )
    for event in event_rows:
        for team_id_field, name_field, image_field in (
            ('team_id_a', 'team_name_a', 'team_image_a'),
            ('team_id_b', 'team_name_b', 'team_image_b'),
        ):
            name = (event.get(name_field) or '').strip()
            team_id = (event.get(team_id_field) or '').strip()
            if not name:
                continue
            key = team_id or name
            bucket = buckets.get(key)
            if bucket is None:
                from cms.pages.entity_catalog import _tickets_slug

                slug = _tickets_slug(name, key)
                bucket = {
                    'id': key,
                    'title': name,
                    'slug': slug,
                    'image_url': (event.get(image_field) or '').strip(),
                    'subtitle': '',
                    'event_count': 0,
                    'cms_page_slug': slug,
                    'href': f'/teams/{slug.replace("-tickets", "")}',
                }
                buckets[key] = bucket
            bucket['event_count'] += 1
            # An away appearance must never assign the opponent's ground to a club.
            # Prefer the most frequent home venue, rather than a one-off neutral game.
            stadium = (event.get('stadium_name') or '').strip()
            if team_id_field == 'team_id_a' and stadium:
                home_venues[key][stadium] += 1
    for key, bucket in buckets.items():
        venues = home_venues.get(key, {})
        if venues:
            bucket['subtitle'] = max(venues, key=venues.get)
    rows = sorted(buckets.values(), key=lambda row: (-row['event_count'], row['title'].lower()))
    payload = [_catalog_team_grid_item(row, index) for index, row in enumerate(rows[:limit])]
    cache.set(cache_key, payload, catalog_index_ttl())
    return payload


def build_tournament_fixture_sidebar(page: SitePage, extra: dict) -> dict:
    """Full tournament team catalogue, independent of the browse section's card limit."""
    from cms.pages.entity_storefront_href import resolve_team_storefront_href
    sidebar = dict(extra.get('fixture_sidebar') or {})
    sidebar['teams'] = [
        {'id': str((row.get('extra') or {}).get('entity_id') or row['id']),
         'name': row['title'],
         'href': resolve_team_storefront_href(
             team_id=str((row.get('extra') or {}).get('entity_id') or row['id']),
             team_name=row['title'])}
        for row in build_tournament_teams_items(page, limit=None)
    ]
    return sidebar


def build_tournament_entity_section_items(
    section_key: str,
    page: SitePage,
    *,
    section: PageSection | None = None,
) -> list[dict] | None:
    if (page.extra or {}).get('entity_kind') != ENTITY_TOURNAMENT:
        return None
    template_key = section_key
    if section is not None:
        if (section.extra or {}).get('source') == 'cms':
            return None
        template_key = tournament_section_template_key(section)
    if template_key not in TOURNAMENT_ENTITY_SECTION_KEYS:
        return None
    section_key = template_key

    if section_key == 'related-competitions':
        from api.models import Event, Tournament
        from cms.catalog.navigation import FOOTBALL_CATEGORY_FILTER
        from django.db.models import Q
        from cms.pages.catalogs.homepage import _tournament_to_section_item
        from cms.pages.tournament_slug import tournament_page_slug
        from cms.pages.entity_storefront_href import resolve_tournament_storefront_href
        from cms.catalog.curation import apply_catalog_hidden

        current_id = str((page.extra or {}).get('catalog_id') or (page.extra or {}).get('entity_id') or '')
        rows = Tournament.objects.filter(FOOTBALL_CATEGORY_FILTER | Q(tournament_id__in=Event.objects.filter(FOOTBALL_CATEGORY_FILTER).values("tournament_id"))).exclude(tournament_id=current_id).order_by('-total_match', 'tournament_id')
        items = []
        for tournament in rows:
            if tournament_page_slug(tournament) == page.slug:
                continue
            item = _tournament_to_section_item(tournament, '', (len(items) + 1) * 10)
            item['href'] = resolve_tournament_storefront_href(tournament)
            items.append(item)
            if len(items) == 12:
                break
        return apply_catalog_hidden(items, (section.extra or {}) if section else {})

    if section_key == 'popular-competitions':
        from cms.pages.catalogs.homepage import build_popular_competitions_items

        return build_popular_competitions_items((section.extra or {}) if section else {})

    if section_key == 'featured-fixtures':
        from cms.catalog.event_cards import event_to_cms_section_item

        sec = section or find_tournament_section_by_template(page, 'featured-fixtures')
        raw_limit = (sec.extra or {}).get('limit') if sec else None
        try:
            limit = int(raw_limit or 7)
        except (TypeError, ValueError):
            limit = 7
        events = list(_tournament_events_qs(page).order_by('match_date')[:limit])
        return [
            event_to_cms_section_item(
                event,
                '',
                (index + 1) * 10,
                badge='Featured',
            )
            for index, event in enumerate(events)
        ]

    if section_key == 'upcoming-events':
        from cms.event_pagination import initial_count
        return entity_upcoming_events(page, limit=initial_count(section, 20))

    if section_key == 'browse-teams':
        sec = section or find_tournament_section_by_template(page, 'browse-teams')
        raw_limit = (sec.extra or {}).get('limit') if sec else None
        try:
            limit = int(raw_limit or 32)
        except (TypeError, ValueError):
            limit = 32
        return build_tournament_teams_items(page, limit=limit)

    return []


# Hub label and link for a tournament's category that is not football.
NON_FOOTBALL_HUBS = {
    'music': ('Music & Show Tickets', '/music-and-show-tickets'),
    'sports': ('Sports Tickets', '/sports-tickets'),
}
MUSIC_MARKERS = ('music', 'concert', 'comedy', 'theatre', 'theater', 'festival', 'show')
# 'la 2028' and the Olympic names are sports (Summer Games 2028 is catalogued as "La 2028").
SPORTS_MARKERS = ('sport', 'olymp', 'la 2028', 'summer games', 'winter games')


SPORTS_NAME = re.compile(
    r'\b(rugby|basketball|cricket|tennis|formula 1|f1|nfl|nba|boxing|golf|ufc|olympic|olympics|summer games|'
    r'winter games|handball|volleyball|baseball|motogp|hockey)\b')


def _sports_by_name(page: SitePage) -> str | None:
    """A tournament without a catalogue record: only an obvious non-football sport is moved out of
    the football trail. Anything else keeps the football default."""
    extra = page.extra or {}
    name = f'{extra.get("title") or page.title or ""} {page.slug or ""}'.lower().replace('-', ' ')
    if 'football' in name or 'soccer' in name:
        return None
    return 'sports' if SPORTS_NAME.search(name) else None


def _tournament_category(page: SitePage) -> str | None:
    """'football', 'music', 'sports' or 'other' from the catalogue row; None when there is no row."""
    extra = page.extra or {}
    tournament_id = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
    if not tournament_id:
        return None
    row = Tournament.objects.filter(pk=tournament_id).first()
    if row is None:
        return _sports_by_name(page)
    blob = ' '.join(str(value or '') for value in (row.parent_category_name, row.category_name)).lower()
    if 'football' in blob or 'soccer' in blob:
        return 'football'
    if any(marker in blob for marker in MUSIC_MARKERS):
        return 'music'
    if any(marker in blob for marker in SPORTS_MARKERS):
        return 'sports'
    return 'other'


def tournament_entity_type(page: SitePage) -> str:
    """Schema.org type of a tournament page's entity. Football and sports series are
    SportsOrganization (league, F1, Summer Games); a music act or show is an Organization."""
    return 'Organization' if _tournament_category(page) == 'music' else 'SportsOrganization'


def music_genre_crumbs(category_blob: str) -> list[dict[str, str]]:
    """The genre step under Music & Show Tickets. Concerts link to /concert-tickets, as live:
    Home › Music & Show Tickets › Concerts › BTS Tickets."""
    if 'concert' in (category_blob or '').lower():
        return [{'label': 'Concerts', 'href': '/concert-tickets'}]
    return []


def music_tournament_label(name: str) -> str:
    """Live music pages end with the product name: 'BTS Tickets'."""
    name = (name or '').strip()
    return name if name.lower().endswith('tickets') else f'{name} Tickets'


def build_tournament_breadcrumbs(page: SitePage) -> list[dict[str, str]]:
    """Trail for a tournament page. A football league keeps the football trail. Any other tournament
    (BTS, F1, boxing...) gets its own hub, never 'Football Tournaments', and ignores any stored copy."""
    extra = page.extra or {}
    name = str(extra.get('title') or page.title or 'Tournament').strip()
    category = _tournament_category(page)
    if category is not None and category != 'football':
        crumbs = [{'label': 'Home', 'href': '/'}]
        hub = NON_FOOTBALL_HUBS.get(category)
        if hub:
            crumbs.append({'label': hub[0], 'href': hub[1]})
        if category == 'music':
            row = Tournament.objects.filter(pk=str(extra.get('catalog_id') or '').strip()).first()
            blob = ' '.join(str(value or '') for value in (row.parent_category_name, row.category_name)) if row else ''
            crumbs.extend(music_genre_crumbs(blob))
            name = music_tournament_label(name)
        crumbs.append({'label': name, 'href': f'/{page.slug}'})
        return crumbs
    breadcrumbs = extra.get('breadcrumbs')
    if isinstance(breadcrumbs, list) and breadcrumbs:
        return breadcrumbs
    return [
        {'label': 'Football', 'href': f'/{FOOTBALL_HUB_SLUG}'},
        {'label': 'Football Leagues', 'href': '/football-tournaments'},
        {'label': name, 'href': f'/{page.slug}'},
    ]


def _section_content_locked(section: PageSection) -> bool:
    return (section.extra or {}).get('source') == 'cms' and (section.extra or {}).get('content_source') in ('cms', 'storefront')


def apply_tournament_entity_section_content(
    payload: dict,
    section: PageSection,
    page: SitePage,
    *,
    admin_preview: bool = False,
) -> dict:
    if (page.extra or {}).get('entity_kind') != ENTITY_TOURNAMENT:
        return payload
    template_key = tournament_section_template_key(section)
    if template_key not in TOURNAMENT_ENTITY_SECTION_KEYS:
        return payload
    from cms.generated_copy import filling_generated_copy
    from cms.preserve import is_cms_preserved
    from cms.content.tournament_shared_copy import tournament_shared_items

    if (page.extra or {}).get('strict_tournament_content') and template_key not in FIXED_TOURNAMENT_SECTION_KEYS:
        return payload

    # Saved admin content is authoritative, including deliberately empty lists.
    if is_cms_preserved(section.extra) or (template_key in TOURNAMENT_CATALOG_SECTION_KEYS and (section.extra or {}).get('source') == 'cms'):
        return payload

    if template_key != 'related-competitions' and not is_cms_preserved(section.extra) and not payload.get('items'):
        stored_items = list(section.items.all()) if section.pk else []
        if not stored_items:
            payload['items'] = tournament_shared_items(template_key, payload.get('extra') or {}, page_slug=page.slug)
    if not is_cms_preserved(section.extra) and template_key in (
        'popular-competitions', 'reviews', 'related-competitions', 'why-us', 'average-prices',
    ):
        from cms.content.tournament_page_copy import generic_tournament_section_defaults

        defaults = generic_tournament_section_defaults(page.title).get(template_key, {})
        # Text only fills blank fields during the one-time backfill (cms/generated_copy.py); the
        # admin's own heading is never replaced.
        for field in ('heading', 'subheading', 'cta_label', 'cta_href'):
            if filling_generated_copy() and not payload.get(field) and defaults.get(field):
                payload[field] = defaults[field]
        for field, value in (defaults.get('extra') or {}).items():
            payload.setdefault('extra', {}).setdefault(field, value)
    if _section_content_locked(section):
        if template_key in TOURNAMENT_CATALOG_SECTION_KEYS and not payload.get('items'):
            payload['items'] = build_tournament_entity_section_items(template_key, page, section=section) or []
        return payload

    from cms.content.tournament_page_copy import generic_tournament_section_defaults

    name = str((page.extra or {}).get('title') or page.title or 'Tournament').strip()
    defaults = generic_tournament_section_defaults(name).get(template_key, {})
    for field in ('heading', 'subheading', 'body', 'cta_label', 'cta_href'):
        if filling_generated_copy() and defaults.get(field) and not str(payload.get(field) or '').strip():
            payload[field] = defaults[field]
    extra = dict(payload.get('extra') or {})
    extra.update(defaults.get('extra') or {})
    payload['extra'] = extra
    if template_key in TOURNAMENT_CATALOG_SECTION_KEYS and not payload.get('items'):
        payload['items'] = build_tournament_entity_section_items(template_key, page, section=section) or []
    return payload


def tournament_entity_catalog_admin_enabled(section: PageSection, page: SitePage) -> bool:
    """Bounded live catalog in CMS admin/preview (featured fixtures, upcoming, teams)."""
    if page.page_type != SitePage.TYPE_ENTITY_DETAIL:
        return False
    if (page.extra or {}).get('entity_kind') != ENTITY_TOURNAMENT:
        return False
    template_key = tournament_section_template_key(section)
    if template_key not in TOURNAMENT_CATALOG_SECTION_KEYS:
        return False
    return tournament_entity_uses_catalog(section, page)


def tournament_entity_uses_catalog(section: PageSection, page: SitePage) -> bool:
    if (page.extra or {}).get('entity_kind') != ENTITY_TOURNAMENT:
        return False
    extra = section.extra or {}
    template_key = tournament_section_template_key(section)
    if extra.get('source') == 'cms':
        return False
    if template_key in TOURNAMENT_CATALOG_SECTION_KEYS:
        return True
    if extra.get('source') == 'catalog':
        return True
    return template_key in TOURNAMENT_ENTITY_SECTION_KEYS and extra.get('source') != 'cms'
