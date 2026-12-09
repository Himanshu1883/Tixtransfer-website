from __future__ import annotations
from cms.event_lifecycle import upcoming_events as lifecycle_upcoming_events
from cms.catalog.music_hrefs import canonical_music_href


import re
import json
from copy import deepcopy
from contextvars import ContextVar

from collections import defaultdict
from typing import Any

from django.db.models import Prefetch, Q
from django.utils import timezone
from django.utils.text import slugify

from django.urls import reverse
from urllib.parse import quote

from api.models import Category, Event, Performer, Tournament
from cms.models import NavItem
from cms.pages.event_slug import event_page_slug, event_public_href

_href_index_only = ContextVar('cms_navigation_href_index_only', default=False)
_menu_only = ContextVar('cms_navigation_menu_only', default=False)
_cards_only = ContextVar('cms_tournament_cards_only', default=False)

MAX_TOURNAMENTS = None  # Public menus include every eligible, visible tournament.
MAX_TEAMS_PER_TOURNAMENT = 10
MAX_EVENTS_PER_TEAM = 10
MAX_PERFORMERS = 20
MAX_EVENTS_PER_PERFORMER = 10
MAX_MUSIC_CATEGORIES = 16
MAX_PERFORMERS_PER_MUSIC_CATEGORY = 12
MAX_CATEGORY_LINKS = 16

# Smaller trees for dashboard topbar preview (public API keeps full limits above).
ADMIN_MAX_TOURNAMENTS = 6
ADMIN_MAX_TEAMS_PER_TOURNAMENT = 4
ADMIN_MAX_EVENTS_PER_TEAM = 3
ADMIN_MAX_MUSIC_CATEGORIES = 6
ADMIN_MAX_PERFORMERS_PER_MUSIC_CATEGORY = 4


def _event_nav_slug_and_href(
    event: Event,
    slug_registry: set[str] | None = None,
) -> tuple[str, str]:
    """Match homepage catalog links: /<tournament>-<match>-tickets/event/<event_id>."""
    slug = event_page_slug(event, existing=slug_registry)
    return slug, event_public_href(event)


def _event_catalog_node(
    event: Event,
    event_index: int,
    slug_registry: set[str],
    *,
    node_extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    slug, href = _event_nav_slug_and_href(event, slug_registry)
    if _href_index_only.get() or _menu_only.get():
        return _catalog_node(label=_event_label(event), slug=slug, href=href,
                             entity_type='event', entity_id=event.event_id, sort_order=event_index * 10)
    from cms.catalog.event_cards import event_card_extra_fields

    extra = {
        'is_group_match': _is_group_stage_event(event),
        **event_card_extra_fields(event),
    }
    if node_extra:
        extra.update(node_extra)
    return _catalog_node(
        label=_event_label(event),
        slug=slug,
        href=href,
        entity_type='event',
        entity_id=event.event_id,
        sort_order=event_index * 10,
        extra=extra,
    )


FOOTBALL_CATEGORY_FILTER = Q(parent_category_name__icontains='football') | Q(
    category_name__icontains='football'
)


def football_events_filter() -> Q:
    """Use tournament taxonomy when the event feed only identifies Sports."""
    return (FOOTBALL_CATEGORY_FILTER | Q(subcategory_name__iexact='Football')
            | Q(category_name__iexact='Soccer') | Q(subcategory_name__iexact='Soccer')
            | Q(tournament__category_name__iexact='Football')
            | Q(tournament__parent_category_name__iexact='Football')
            # SeatsBrokers /api/tournaments identifies Football as group 1.
            # This ID survives older event imports that replaced its label
            # with Sports, so deployed databases need no destructive reset.
            | Q(tournament__category_group_id=1))


MUSIC_CATEGORY_FILTER = Q()
for _marker in ('music', 'concert', 'comedy', 'theatre', 'theater', 'festival', 'show'):
    MUSIC_CATEGORY_FILTER |= Q(parent_category_name__icontains=_marker)
    MUSIC_CATEGORY_FILTER |= Q(category_name__icontains=_marker)
    MUSIC_CATEGORY_FILTER |= Q(subcategory_name__icontains=_marker)

# Applied when CMS rows pre-date mega config (merged with stored item.extra).
PRIMARY_NAV_MEGA_DEFAULTS: dict[str, dict[str, Any]] = {
    'football-tickets': {
        'mega': 'tournament_cascade',
        'mega_columns': ['tournaments', 'teams', 'events'],
        'catalog_parent_category': 'Football',
        'href_prefix': '/football-tickets',
    },
    'music-show-tickets': {
        'mega': 'music_category_cascade',
        'mega_columns': ['categories', 'performers', 'events'],
        'catalog_parent_category': 'Music',
        'href_prefix': '/music-tickets',
        'merge_catalog_performers': True,
    },
    'sports-tickets': {
        'mega': 'category_tournament_cascade',
        'mega_columns': ['categories', 'tournaments', 'events'],
        'catalog_parent_category': 'Sports',
        'catalog_exclude_parent': 'Football',
        'href_prefix': '/sports-tickets',
    },
    'more-tickets': {
        'mega': 'column_mega',
        'mega_columns': ['browse_by', 'help', 'marketplace'],
        'href_prefix': '/categories/more',
    },
}

MEGA_COLUMN_LABEL_DEFAULTS: dict[str, dict[str, str]] = {
    'category_tournament_cascade': {'categories': 'Categories', 'tournaments': 'Tournaments', 'teams': 'Teams & competitions', 'events': 'Events'},
    'tournament_cascade': {
        'tournaments': 'Tournaments',
        'teams': 'Teams',
        'events': 'Events',
    },
    'football_cascade': {
        'tournaments': 'Tournaments',
        'teams': 'Teams',
        'events': 'Events',
    },
    'music_category_cascade': {
        'categories': 'Categories',
        'performers': 'Performers',
        'events': 'Events',
    },
    'performer_cascade': {
        'performers': 'Performers',
        'events': 'Events',
    },
}


def resolved_mega_column_labels(extra: dict[str, Any]) -> dict[str, str]:
    mega = (extra.get('mega') or '').strip()
    defaults = dict(MEGA_COLUMN_LABEL_DEFAULTS.get(mega, {}))
    stored = extra.get('mega_column_labels') or {}
    if not isinstance(stored, dict):
        stored = {}
    merged = {**defaults, **{str(key): str(value) for key, value in stored.items() if value}}
    return merged


def effective_nav_extra(item: NavItem) -> dict[str, Any]:
    defaults = dict(PRIMARY_NAV_MEGA_DEFAULTS.get(item.slug or '', {}))
    stored = dict(item.extra or {})
    merged = {**defaults, **stored}
    if item.slug == 'sports-tickets':
        merged.update(mega='category_tournament_cascade', mega_columns=['categories', 'tournaments', 'events'], sports_participants=False)
    merged['mega_column_labels'] = resolved_mega_column_labels(merged)
    return merged


def effective_nav_href(item: NavItem) -> str:
    """Storefront path for a nav row (mega roots use href_prefix like the topbar)."""
    extra = effective_nav_extra(item)
    prefix = (extra.get('href_prefix') or '').strip()
    mega = (extra.get('mega') or '').strip()
    if mega and prefix:
        return prefix if prefix.startswith('/') else f'/{prefix}'
    href = (item.href or '').strip()
    return canonical_music_href(href) or '/'


# Footer column labels → same paths as the More Tickets / utility nav (when not in catalog).
FOOTER_NAV_STATIC_ALIASES: dict[str, str] = {
    'venues': '/venues',
    'cities': '/cities',
    'countries': '/countries',
    'seating plans': '/venues',
    'stadium seating plans': '/venues',
    'track order': '/track-order',
    'faqs': '/faqs',
    'contact us': '/contact',
    'whatsapp support': '/whatsapp-support',
    'sell tickets': '/sell-tickets',
    'buyer guarantee': '/buyer-guarantee',
    'about us': '/about',
    'about 1boxoffice': '/about',
    'blog': '/blog',
    'all sports': '/sports-tickets',
    'festivals': '/music-tickets/festivals',
    'concert': '/concert-tickets',
    'concert tickets': '/concert-tickets',
    'concerts': '/concert-tickets',
}


def _label_lookup_keys(label: str) -> list[str]:
    text = (label or '').strip()
    if not text:
        return []
    lower = text.lower()
    keys = [lower]
    if lower.endswith(' tickets'):
        keys.append(lower[: -len(' tickets')].strip())
    else:
        keys.append(f'{lower} tickets')
    return keys


def _register_nav_href(index: dict[str, str], label: str, href: str) -> None:
    href = (href or '').strip()
    if not href:
        return
    for key in _label_lookup_keys(label):
        index.setdefault(key, href)


def _walk_catalog_href_index(index: dict[str, str], nodes: list[dict[str, Any]] | None) -> None:
    for node in nodes or []:
        _register_nav_href(index, str(node.get('label') or ''), str(node.get('href') or ''))
        _walk_catalog_href_index(index, node.get('children'))


def build_navigation_href_index(*, lite: bool = False) -> dict[str, str]:
    token = _href_index_only.set(True)
    try:
        return _build_navigation_href_index(lite=lite)
    finally:
        _href_index_only.reset(token)


def _build_navigation_href_index(*, lite: bool = False) -> dict[str, str]:
    """Label → href from topbar primary nav (CMS rows + live catalog mega trees)."""
    from cms.models import NavMenu, SitePage

    index: dict[str, str] = {key: href for key, href in FOOTER_NAV_STATIC_ALIASES.items()}

    topbar = SitePage.objects.filter(page_type=SitePage.TYPE_TOPBAR).first()
    if topbar is None:
        return index
    primary = NavMenu.objects.filter(page=topbar, key='primary').first()
    if primary is None:
        return index

    items = list(NavItem.objects.filter(menu=primary).order_by('sort_order', 'id'))
    children_map: dict[int, list[NavItem]] = defaultdict(list)
    roots: list[NavItem] = []
    for row in items:
        if row.parent_id:
            children_map[row.parent_id].append(row)
        else:
            roots.append(row)

    def walk_nav_item(nav_item: NavItem) -> None:
        _register_nav_href(index, nav_item.label, effective_nav_href(nav_item))
        for child in children_map.get(nav_item.pk, []):
            walk_nav_item(child)

    for root in roots:
        walk_nav_item(root)
        extra = effective_nav_extra(root)
        if (extra.get('mega') or '').strip():
            catalog_children = build_catalog_mega_children(
                root,
                extra,
                include_hidden=True,
                lite=lite,
            )
            _walk_catalog_href_index(index, catalog_children)

    return index


from cms.public_cache import memoize_catalog_rows


@memoize_catalog_rows
def navigation_href_index(*, lite: bool = False) -> dict[str, str]:
    from django.core.cache import cache

    from cms.public_cache import content_cache_version, catalog_index_ttl

    # This index contains labels and URLs, never stock or prices. Inventory
    # refreshes must not rebuild the entire catalogue just to resolve a link.
    cache_key = f'cms:nav:href_index:content-v1:{content_cache_version()}:lite={int(lite)}'
    cached = cache.get(cache_key)
    if isinstance(cached, dict):
        return cached
    built = build_navigation_href_index(lite=lite)
    from cms.api.base import _catalogue_ttl
    ttl = _catalogue_ttl(catalog_index_ttl())
    if ttl > 0:
        cache.set(cache_key, built, ttl)
    return built


def lookup_navigation_href(label: str, *, lite: bool = False) -> str | None:
    index = navigation_href_index(lite=lite)
    for key in _label_lookup_keys(label):
        hit = index.get(key)
        if hit:
            return hit
    return None


def public_nav_href(item: NavItem, *, admin_preview: bool = False) -> str:
    """API href: footer columns align with topbar navigation; other pages unchanged."""
    from cms.models import SitePage

    menu = item.menu
    page = menu.page
    if page.page_type != SitePage.TYPE_FOOTER:
        return effective_nav_href(item)
    if menu.key == 'social':
        return (item.href or '').strip() or '/'
    if menu.key == 'quick-links':
        return effective_nav_href(item)

    mapped = lookup_navigation_href(item.label, lite=admin_preview)
    if mapped:
        return canonical_music_href(mapped)
    return canonical_music_href((item.href or '').strip()) or '/'


def sync_footer_nav_hrefs(*, dry_run: bool = False) -> int:
    """Persist navigation-aligned hrefs on footer column NavItems (not quick-links / social)."""
    from cms.models import NavMenu, SitePage

    page = SitePage.objects.filter(page_type=SitePage.TYPE_FOOTER).first()
    if page is None:
        return 0
    index = navigation_href_index(lite=False)
    updated = 0
    for menu in NavMenu.objects.filter(page=page).exclude(key__in=('quick-links', 'social')):
        for item in NavItem.objects.filter(menu=menu):
            mapped = None
            for key in _label_lookup_keys(item.label):
                mapped = index.get(key)
                if mapped:
                    break
            if not mapped or mapped == (item.href or '').strip():
                continue
            if dry_run:
                updated += 1
                continue
            item.href = mapped
            item.save(update_fields=['href', 'updated_at'])
            updated += 1
    return updated


def _is_sports_tickets_catalog_extra(extra: dict) -> bool:
    parent = (extra.get('catalog_parent_category') or '').strip().lower()
    exclude = (extra.get('catalog_exclude_parent') or '').strip().lower()
    return parent == 'sports' and exclude == 'football'


@memoize_catalog_rows
def _sports_subtree_event_filter() -> Q:
    """Build the category adjacency map once, rather than query every child."""
    rows = list(Category.objects.values('id', 'parent_id', 'name'))
    children = defaultdict(list)
    for row in rows:
        children[row['parent_id']].append(row)
    roots = [row for row in children[None] if row['name'].strip().lower() == 'sports']
    if not roots:
        return (
            Q(parent_category_name__icontains='Sports') | Q(category_name__icontains='Sports')
        ) & ~Q(parent_category_name__icontains='Football') & ~Q(category_name__icontains='Football')
    names, seen = set(), set()
    pending = list(roots)
    while pending:
        row = pending.pop()
        if row['id'] in seen or row['name'].strip().lower() == 'football':
            continue
        seen.add(row['id'])
        names.add(row['name'])
        pending.extend(children[row['id']])

    combined = Q()
    for name in sorted(names):
        needle = name.strip()
        if not needle:
            continue
        combined |= (
            Q(parent_category_name__iexact=needle)
            | Q(category_name__iexact=needle)
            | Q(subcategory_name__iexact=needle)
        )
    if not combined:
        return Q(pk__in=[])
    return combined


def category_filter_from_extra(extra: dict) -> Q:
    if _is_sports_tickets_catalog_extra(extra):
        return _sports_subtree_event_filter()

    combined = Q()
    parent = (extra.get('catalog_parent_category') or '').strip()
    if parent.lower() == 'music':
        combined &= MUSIC_CATEGORY_FILTER
    elif parent.lower() == 'football':
        combined &= football_events_filter()
    elif parent:
        combined &= Q(parent_category_name__icontains=parent) | Q(category_name__icontains=parent)
    category = (extra.get('catalog_category') or '').strip()
    if category:
        combined &= Q(category_name__icontains=category) | Q(subcategory_name__icontains=category)
    exclude_parent = (extra.get('catalog_exclude_parent') or '').strip()
    if exclude_parent:
        combined &= ~Q(parent_category_name__icontains=exclude_parent) & ~Q(
            category_name__icontains=exclude_parent
        ) & ~Q(subcategory_name__icontains=exclude_parent)
    return combined


def _category_filter_from_extra(extra: dict) -> Q:
    return category_filter_from_extra(extra)


def _upcoming_events() -> Any:
    now = timezone.now()
    return lifecycle_upcoming_events(now=now)


def _category_href(category: Category) -> str:
    """A Sports sub-category links to its category page (/sports-tickets/basketball-tickets,
    /sports-tickets/f1-tickets); any other category to /categories/<slug>."""
    from cms.pages.sports_category_pages import EXCLUDED_CATEGORY_SLUGS, SPORTS_ROOT_NAME, page_slug_for_category
    from cms.slugs import replace_restricted_slug_terms

    slug = category.slug or slugify(category.name)
    if str(category.pk).startswith('sport-'):
        aliases = {'formula-1': 'f1-tickets', 'summer-games': 'la-2028-tickets',
                   'football': 'football-tickets', 'fight': 'ufc-tickets',
                   'other-sports': 'sports-tickets'}
        return '/' + aliases.get(slug, page_slug_for_category(category))
    parent = category.parent
    if (
        parent is not None
        and parent.parent_id is None
        and parent.name.strip().lower() == SPORTS_ROOT_NAME.lower()
        and slug not in EXCLUDED_CATEGORY_SLUGS
    ):
        return f'/{page_slug_for_category(category)}'
    return f'/categories/{replace_restricted_slug_terms(slug)}'


def _tournament_slug(name: str) -> str:
    from cms.slugs import replace_restricted_slug_terms, storefront_slugify

    base = replace_restricted_slug_terms(storefront_slugify((name or '').replace(' Tickets', ''))[:72])
    if not base:
        return 'tournament'
    return base


def _slug_from_storefront_href(href: str, fallback: str = 'tournament') -> str:
    from cms.pages.entity_storefront_href import normalize_storefront_href

    path = normalize_storefront_href((href or '').strip().rstrip('/'))
    if not path or path == '/':
        return fallback
    segment = path.rsplit('/', 1)[-1]
    return segment or fallback


def _team_slug(name: str) -> str:
    from cms.slugs import storefront_slugify

    return storefront_slugify((name or '').replace(' Tickets', ''))[:80] or 'team'


def music_performer_href(href='', *, performer=None, slug=''):
    """Flatten legacy music performer paths while retaining explicit admin destinations."""
    from urllib.parse import urlsplit, urlunsplit
    value = (getattr(performer, 'storefront_href', '') or href or '').strip()
    if performer is not None:
        # Music CMS pages are catalog tournaments; use their admin-edited URL.
        from api.models import Tournament
        paths = list(Tournament.objects.filter(tournament_name__iexact=performer.name).exclude(storefront_href='').values_list('storefront_href', flat=True)[:2])
        if len(paths) == 1:
            value = paths[0]
    if not value:
        from cms.catalog.music_hrefs import performer_ticket_slug
        stem = slug or (_performer_slug(performer) if performer is not None else '')
        return '/' + performer_ticket_slug(stem) if stem else ''
    parts = urlsplit(value)
    if parts.netloc and parts.hostname not in {'localhost','127.0.0.1','1boxoffice.com','www.1boxoffice.com','sandbox.1boxoffice.com'}:
        return value
    path = parts.path
    locale = ''
    for lang in ('en','ar'):
        if path.startswith('/'+lang+'/'):
            locale='/'+lang;path=path[len(locale):];break
    if path.startswith(('/music-tickets/','/music-and-show-tickets/','/music-show-tickets/')):
        path = '/' + path.rstrip('/').rsplit('/',1)[-1]
    from cms.catalog.music_hrefs import performer_ticket_slug
    path = '/' + performer_ticket_slug(path)
    return urlunsplit(('', '', locale+path, parts.query, parts.fragment))


def _performer_slug(performer: Performer) -> str:
    from cms.slugs import storefront_slugify

    if performer.name:
        return storefront_slugify(performer.name)[:80] or performer.performer_id
    return performer.performer_id


def _display_label(name: str, fallback: str) -> str:
    text = (name or '').strip() or fallback
    return text if text.endswith(' Tickets') else f'{text} Tickets'


def _event_label(event: Event) -> str:
    label = (event.match_name or '').strip()
    if not label and event.team_name_a and event.team_name_b:
        label = f'{event.team_name_a} vs {event.team_name_b}'
    return _display_label(label, event.event_id)


def _is_group_stage_event(event: Event) -> bool:
    blob = ' '.join(
        (
            event.match_name or '',
            event.subcategory_name or '',
            event.event_type or '',
            event.tournament_name or '',
        )
    ).lower()
    return 'group' in blob


def _event_sort_key(event: Event) -> tuple:
    """Group-stage matches first, then soonest kickoff."""
    date = event.match_date
    return (0 if _is_group_stage_event(event) else 1, date is None, date or timezone.now())


def _sort_tree_nodes(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted(nodes, key=lambda node: (node.get('sort_order') or 0, node.get('slug') or ''))
    for node in ordered:
        kids = node.get('children')
        if kids:
            node['children'] = _sort_tree_nodes(kids)
    return ordered


def _admin_edit_url(entity_type: str, entity_id: str, label: str = '') -> str:
    """Dashboard URL to edit the underlying catalog row (not CMS nav)."""
    if not entity_id:
        return ''
    try:
        if entity_type == 'tournament':
            return reverse('dashboard:tournament-edit', kwargs={'pk': entity_id})
        if entity_type == 'event':
            return reverse('dashboard:event-detail', kwargs={'pk': entity_id})
        if entity_type == 'performer':
            return reverse('dashboard:performer-edit', kwargs={'pk': entity_id})
        if entity_type == 'category':
            return reverse('dashboard:category-edit', kwargs={'pk': entity_id})
        if entity_type == 'team':
            from cms.pages.entity_storefront_href import navigation_performer
            if navigation_performer(entity_id) is not None:
                return reverse('dashboard:performer-edit', kwargs={'pk': entity_id})
            query = quote((label or '').replace(' Tickets', '').strip())
            if query:
                return f"{reverse('dashboard:events')}?q={query}"
    except Exception:
        return ''
    return ''


def _catalog_node(
    *,
    label: str,
    slug: str,
    href: str,
    entity_type: str,
    entity_id: str,
    sort_order: int,
    children: list[dict[str, Any]] | None = None,
    image_url: str = '',
    extra: dict[str, Any] | None = None,
    cms_id: int | None = None,
) -> dict[str, Any]:
    if entity_type == 'performer':
        href = music_performer_href(href, slug=slug)
        from urllib.parse import urlsplit
        slug = urlsplit(href).path.rstrip('/').rsplit('/',1)[-1]
    payload_extra = {
        'entity_type': entity_type,
        'entity_id': entity_id,
        'source': 'catalog',
        'admin_edit_url': _admin_edit_url(entity_type, entity_id, label),
    }
    if extra:
        payload_extra.update(extra)
    from cms.catalog.icons import catalog_icon
    # Catalog-built nodes have no NavItem row; use stable catalog entity_id for clients.
    node_id = cms_id if cms_id is not None else entity_id
    return {
        'id': node_id,
        'label': label,
        'slug': slug,
        'href': canonical_music_href(href),
        'description': '',
        'icon': catalog_icon(entity_type, label),
        'badge': '',
        'image_url': image_url,
        'open_in_new_tab': False,
        'is_visible': True,
        'sort_order': sort_order,
        'extra': payload_extra,
        'children': children or [],
    }


def _team_key(name: str, team_id: str) -> str:
    return team_id or slugify(name) or name


def _event_has_team(event: Event, team_key: str, team_name: str) -> bool:
    return (
        event.team_id_a == team_key
        or event.team_id_b == team_key
        or event.team_name_a == team_name
        or event.team_name_b == team_name
    )


def _sports_participant_pairs(event: Event) -> list[tuple[str, str]]:
    """Side labels for sports mega menu when catalog team fields are sparse."""
    pairs: list[tuple[str, str]] = []
    for name, tid in ((event.team_name_a, event.team_id_a), (event.team_name_b, event.team_id_b)):
        if name:
            pairs.append((_team_key(name, tid), name))
    if pairs:
        return pairs
    for performer in (event.performer_a, event.performer_b):
        if performer is not None and performer.name:
            pairs.append((performer.performer_id, performer.name))
    if pairs:
        return pairs
    match = (event.match_name or '').strip()
    if match and re.search(r'\s+vs\s+', match, re.I):
        for part in re.split(r'\s+vs\s+', match, maxsplit=1, flags=re.I):
            side = part.strip()
            if side:
                pairs.append((_team_key(side, ''), side))
    return pairs


def _sports_category_team(event: Event) -> tuple[str, str]:
    label = (
        (event.subcategory_name or '').strip()
        or (event.category_name or '').strip()
        or (event.tournament_name or '').strip()
        or 'Events'
    )
    return _team_key(label, ''), label


def _sports_team_counts(t_events: list[Event]) -> dict[str, tuple[str, int]]:
    counts: dict[str, tuple[str, int]] = {}

    def bump(key: str, name: str) -> None:
        prev = counts.get(key)
        counts[key] = (name, prev[1] + 1) if prev else (name, 1)

    for event in t_events:
        pairs = _sports_participant_pairs(event)
        if pairs:
            for key, name in pairs:
                bump(key, name)
        else:
            key, name = _sports_category_team(event)
            bump(key, name)
    return counts


def _sports_events_for_team(t_events: list[Event], team_key: str, team_name: str) -> list[Event]:
    matched: list[Event] = []
    for event in t_events:
        pairs = _sports_participant_pairs(event)
        if pairs:
            if any(key == team_key or name == team_name for key, name in pairs):
                matched.append(event)
            continue
        key, name = _sports_category_team(event)
        if key == team_key or name == team_name:
            matched.append(event)
    return matched


def _build_team_nodes(
    t_events: list[Event],
    *,
    tournament_href: str,
    prefix: str,
    t_slug: str,
    sports_mode: bool,
    max_teams: int = MAX_TEAMS_PER_TOURNAMENT,
    max_events: int = MAX_EVENTS_PER_TEAM,
) -> list[dict[str, Any]]:
    if sports_mode:
        team_counts = _sports_team_counts(t_events)
    else:
        team_counts = {}
        for event in t_events:
            for name, tid in ((event.team_name_a, event.team_id_a), (event.team_name_b, event.team_id_b)):
                if not name:
                    continue
                key = _team_key(name, tid)
                prev = team_counts.get(key)
                if prev is None:
                    team_counts[key] = (name, 1)
                else:
                    team_counts[key] = (prev[0], prev[1] + 1)

    team_order = sorted(
        team_counts.items(),
        key=lambda row: (-row[1][1], row[1][0].lower()),
    )[:max_teams]

    team_nodes: list[dict[str, Any]] = []
    for team_index, (team_key, (team_name, _count)) in enumerate(team_order):
        if sports_mode:
            team_events = _sports_events_for_team(t_events, team_key, team_name)
        else:
            team_events = [event for event in t_events if _event_has_team(event, team_key, team_name)]
        team_events.sort(key=lambda row: (_event_sort_key(row), row.match_name or '', row.event_id))
        event_nodes: list[dict[str, Any]] = []
        slug_registry: set[str] = set()
        for event_index, event in enumerate(team_events[:max_events]):
            event_nodes.append(_event_catalog_node(event, event_index, slug_registry))

        if sports_mode:
            from cms.pages.entity_storefront_href import normalize_storefront_href

            tour_base = normalize_storefront_href(tournament_href).rstrip('/') or f'{prefix}/{t_slug}'
            team_href = f'{tour_base}/{_team_slug(team_name)}'
        else:
            from cms.pages.entity_storefront_href import resolve_team_storefront_href

            team_href = resolve_team_storefront_href(
                team_id=team_key if team_key != _team_slug(team_name) else '',
                team_name=team_name,
                slug=_team_slug(team_name),
            )
        team_nodes.append(
            _catalog_node(
                label=_display_label(team_name, 'Team'),
                slug=_team_slug(team_name),
                href=team_href,
                entity_type='team',
                entity_id=team_key,
                sort_order=team_index * 10,
                children=event_nodes,
                extra={'is_default': team_index == 0},
            )
        )

    if sports_mode and not team_nodes and t_events:
        sorted_events = sorted(t_events, key=lambda row: (_event_sort_key(row), row.match_name or '', row.event_id))
        event_nodes = []
        slug_registry = set()
        for event_index, event in enumerate(sorted_events[:max_events]):
            event_nodes.append(_event_catalog_node(event, event_index, slug_registry))
        from cms.pages.entity_storefront_href import normalize_storefront_href

        tour_base = normalize_storefront_href(tournament_href).rstrip('/') or f'{prefix}/{t_slug}'
        team_nodes.append(
            _catalog_node(
                label='All Events Tickets',
                slug='all-events',
                href=tour_base,
                entity_type='team',
                entity_id='all-events',
                sort_order=0,
                children=event_nodes,
                extra={'is_default': True},
            )
        )

    return team_nodes


def _navigation_label_key(label):
    return re.sub(r'-tickets?$', '', slugify(label or ''))


def build_tournament_cascade(
    category_filter: Q,
    href_prefix: str,
    extra: dict[str, Any] | None = None,
    *,
    lite: bool = False,
) -> list[dict[str, Any]]:
    extra = extra or {}
    from cms.public_cache import get_cached_catalog_blob, set_cached_catalog_blob

    cache_name = (
        f'tourney_cascade:v6:cards={int(_cards_only.get())}:menu={int(_menu_only.get())}:config={json.dumps(extra, sort_keys=True)}:href_only={int(_href_index_only.get())}:'
        f'lite={int(lite)}:prefix={href_prefix}:'
        f"p={extra.get('catalog_parent_category') or ''}:"
        f"c={extra.get('catalog_category') or ''}:"
        f"x={extra.get('catalog_exclude_parent') or ''}"
    )
    cached = get_cached_catalog_blob(cache_name)
    if isinstance(cached, list):
        return cached

    def _store(tree: list[dict[str, Any]]) -> list[dict[str, Any]]:
        set_cached_catalog_blob(cache_name, tree)
        return tree

    max_tournaments = ADMIN_MAX_TOURNAMENTS if lite else MAX_TOURNAMENTS
    max_teams = ADMIN_MAX_TEAMS_PER_TOURNAMENT if lite else MAX_TEAMS_PER_TOURNAMENT
    max_events = 0 if _menu_only.get() else (ADMIN_MAX_EVENTS_PER_TEAM if lite else MAX_EVENTS_PER_TEAM)
    sports_mode = _is_sports_tickets_catalog_extra(extra)
    if not category_filter:
        return _store([])

    events_qs = _upcoming_events().filter(category_filter).exclude(tournament_id__isnull=True)
    tournament_ids = list(events_qs.values_list('tournament_id', flat=True).distinct())
    if not tournament_ids:
        return _store([])

    from cms.catalog.tournament_order import sort_tournaments

    all_tournaments = list(Tournament.objects.filter(tournament_id__in=tournament_ids))
    tournaments = sort_tournaments(all_tournaments, extra, limit=max_tournaments)
    # Explicit catalogue selections must work even outside a configured limit.
    selected = {str(v.get('entity_id')) for v in
                (extra.get('sports_navigation', {}).get('custom') or {}).values()
                if v.get('entity_type') == 'tournament' and v.get('entity_id')}
    custom_tournaments = [v for v in (extra.get('sports_navigation', {}).get('custom') or {}).values()
                          if v.get('entity_type') == 'tournament' and not v.get('entity_id')]
    for value in custom_tournaments:
        matches = [t for t in all_tournaments if
                   (t.storefront_href and t.storefront_href.rstrip('/') == value.get('href', '').rstrip('/'))
                   or _navigation_label_key(t.tournament_name) == _navigation_label_key(value.get('label'))]
        if len(matches) == 1:
            selected.add(matches[0].pk)
    included = {t.pk for t in tournaments}
    tournaments.extend(t for t in all_tournaments if t.pk in selected and t.pk not in included)
    if not tournaments:
        return _store([])

    scoped_ids = [t.tournament_id for t in tournaments]
    from cms.pages.entity_storefront_href import (
        batch_tournament_storefront_hrefs,
        normalize_storefront_href,
    )

    tournament_hrefs = batch_tournament_storefront_hrefs(scoped_ids)
    selected_events = events_qs.filter(tournament_id__in=scoped_ids)
    if _menu_only.get():
        # The first menu needs team identities/counts, not full event relations.
        selected_events = selected_events.select_related(None).only(
            'event_id', 'tournament_id', 'match_name', 'match_date', 'subcategory_name',
            'event_type', 'tournament_name', 'team_id_a', 'team_id_b', 'team_name_a', 'team_name_b')
    else:
        selected_events = selected_events.select_related(
            'performer_a', 'performer_b', 'category__parent', 'tournament__category__parent',
        ).prefetch_related(*([] if _href_index_only.get() else ['venue']))
    events = [] if _cards_only.get() else list(selected_events)
    from cms.public_cache import _request_memo
    memo = _request_memo.get()
    if memo is not None and not _href_index_only.get() and not _menu_only.get():
        memo.setdefault('event_card_records', {}).update((row.event_id, row) for row in events)
    events.sort(key=lambda row: (_event_sort_key(row), row.match_name or '', row.event_id))

    events_by_tournament: dict[str, list[Event]] = defaultdict(list)
    for event in events:
        if event.tournament_id:
            events_by_tournament[event.tournament_id].append(event)

    prefix = href_prefix.rstrip('/')
    tree: list[dict[str, Any]] = []
    for t_index, tournament in enumerate(tournaments):
        t_events = events_by_tournament.get(tournament.tournament_id, [])
        if not t_events and not _cards_only.get():
            continue

        t_name = tournament.tournament_name or tournament.tournament_id
        t_slug = _tournament_slug(t_name)
        t_href = normalize_storefront_href(
            tournament_hrefs.get(tournament.tournament_id) or f'{prefix}/{t_slug}'
        )
        t_slug = _slug_from_storefront_href(t_href, fallback=t_slug)
        team_nodes = [] if _cards_only.get() else _build_team_nodes(
            t_events,
            tournament_href=t_href,
            prefix=prefix,
            t_slug=t_slug,
            sports_mode=sports_mode,
            max_teams=max_teams,
            max_events=max_events,
        )
        if not team_nodes and not _cards_only.get():
            continue

        default_team = team_nodes[0] if team_nodes else None
        from cms.catalog.tournament_cards import tournament_bg_image

        bg = tournament_bg_image(tournament)
        t_extra = {
            'is_default': t_index == 0,
            'default_team_entity_id': (default_team or {}).get('extra', {}).get('entity_id'),
            'default_team_slug': default_team.get('slug') if default_team else '',
        }
        if bg:
            t_extra['bg_image'] = bg
        node = _catalog_node(
            label=_display_label(t_name, 'Tournament'),
            slug=t_slug,
            href=t_href,
            entity_type='tournament',
            entity_id=tournament.tournament_id,
            sort_order=t_index * 10,
            children=team_nodes,
            image_url=tournament.tournament_image or '',
            extra=t_extra,
        )
        if bg:
            node['bg_image'] = bg
        tree.append(node)

    return _store(_sort_tree_nodes(tree))


def _music_category_event_filter(base_filter: Q, category_label: str, category_extra: dict[str, Any]) -> Q:
    from cms.catalog.event_filters import music_kind_filter_q
    kind = category_extra.get('music_kind') or slugify(category_extra.get('catalog_category') or category_label).removesuffix('-tickets')
    aliases = {'concerts':'concert', 'stand-up-comedy':'stand-up-comedy', 'stand-up-comedy-tickets':'stand-up-comedy'}
    kind = aliases.get(kind, kind)
    if kind in ('concert','sightseeing','stand-up-comedy','award-show','festivals','ballet-and-dance','alternative-indie'):
        return music_kind_filter_q(kind)
    needle = (
        (category_extra.get('catalog_category') or category_extra.get('catalog_subcategory') or category_label or '')
        .strip()
    )
    if not needle:
        return base_filter
    return base_filter & (
        Q(parent_category_name__icontains=needle)
        | Q(subcategory_name__icontains=needle) | Q(category_name__icontains=needle)
    )


def _catalog_performer_nodes_for_column(
    category_filter: Q,
    href_prefix: str,
    *,
    exclude_performer_ids: set[str],
    sort_offset: int = 0,
) -> list[dict[str, Any]]:
    upcoming = list(
        _upcoming_events()
        .filter(category_filter)
        .select_related('performer_a', 'performer_b')
    )
    performers: dict[str, dict[str, Any]] = {}
    for event in sorted(upcoming, key=lambda row: (_event_sort_key(row), row.match_name or '', row.event_id)):
        for performer in (event.performer_a, event.performer_b):
            if performer is None or performer.performer_id in exclude_performer_ids:
                continue
            bucket = performers.setdefault(
                performer.performer_id,
                {'performer': performer, 'events': []},
            )
            if len(bucket['events']) >= MAX_EVENTS_PER_PERFORMER:
                continue
            bucket['events'].append(event)

    prefix = href_prefix.rstrip('/')
    nodes: list[dict[str, Any]] = []
    for index, (performer_id, payload) in enumerate(
        sorted(performers.items(), key=lambda row: (row[1]['performer'].name or row[0]).lower())[
            :MAX_PERFORMERS_PER_MUSIC_CATEGORY
        ]
    ):
        performer = payload['performer']
        slug = _performer_slug(performer)
        event_nodes = []
        slug_registry = set()
        for event_index, event in enumerate(payload['events']):
            event_nodes.append(
                _event_catalog_node(
                    event,
                    event_index,
                    slug_registry,
                    node_extra={'source': 'catalog'},
                )
            )
        nodes.append(
            _catalog_node(
                label=_display_label(performer.name, performer.performer_id),
                slug=slug,
                href=music_performer_href(performer=performer, slug=slug),
                entity_type='performer',
                entity_id=performer_id,
                sort_order=(sort_offset + index) * 10,
                children=event_nodes,
                image_url=performer.bg_image or performer.image or '',
                extra={
                    'source': 'catalog',
                    'catalog_performer_id': performer_id,
                    'admin_edit_url': _admin_edit_url('performer', performer_id, performer.name),
                },
            )
        )
    return nodes


def _cms_linked_performer_ids(performer_nodes: list[dict[str, Any]]) -> set[str]:
    linked: set[str] = set()
    for node in performer_nodes:
        extra = node.get('extra') or {}
        performer_id = (extra.get('catalog_performer_id') or '').strip()
        if performer_id:
            linked.add(performer_id)
        elif extra.get('entity_type') == 'performer':
            entity_id = (extra.get('entity_id') or '').strip()
            if entity_id:
                linked.add(entity_id)
    return linked


def _merge_catalog_performers_into_column(
    performer_nodes: list[dict[str, Any]],
    category_filter: Q,
    href_prefix: str,
) -> list[dict[str, Any]]:
    linked = _cms_linked_performer_ids(performer_nodes)
    offset = max((node.get('sort_order') or 0 for node in performer_nodes), default=0)
    offset = (offset // 10 + 1) if performer_nodes else 0
    catalog_nodes = _catalog_performer_nodes_for_column(
        category_filter,
        href_prefix,
        exclude_performer_ids=linked,
        sort_offset=offset,
    )
    return _sort_tree_nodes(performer_nodes + catalog_nodes)


def _build_performers_for_music_category(
    category_filter: Q,
    href_prefix: str,
    *,
    include_overview: bool = False,
    overview_href: str = '',
    overview_slug: str = '',
) -> list[dict[str, Any]]:
    upcoming = list(
        _upcoming_events()
        .filter(category_filter)
        .select_related('performer_a', 'performer_b')
    )
    if not upcoming and not include_overview:
        return []

    prefix = href_prefix.rstrip('/')
    performers: dict[str, dict[str, Any]] = {}
    for event in sorted(upcoming, key=lambda row: (_event_sort_key(row), row.match_name or '', row.event_id)):
        for performer in (event.performer_a, event.performer_b):
            if performer is None:
                continue
            bucket = performers.setdefault(
                performer.performer_id,
                {'performer': performer, 'events': []},
            )
            if len(bucket['events']) >= MAX_EVENTS_PER_PERFORMER:
                continue
            bucket['events'].append(event)

    performer_nodes: list[dict[str, Any]] = []
    offset = 0
    if include_overview and overview_href:
        performer_nodes.append(
            _catalog_node(
                label='Subcategory overview',
                slug=overview_slug or 'overview',
                href=overview_href,
                entity_type='category_overview',
                entity_id=overview_slug or 'overview',
                sort_order=0,
                extra={'is_overview': True, 'is_default': True},
            )
        )
        offset = 1

    for index, (performer_id, payload) in enumerate(
        sorted(performers.items(), key=lambda row: (row[1]['performer'].name or row[0]).lower())[
            :MAX_PERFORMERS_PER_MUSIC_CATEGORY
        ]
    ):
        performer = payload['performer']
        slug = _performer_slug(performer)
        event_nodes = []
        slug_registry = set()
        for event_index, event in enumerate(payload['events']):
            event_nodes.append(_event_catalog_node(event, event_index, slug_registry))
        performer_nodes.append(
            _catalog_node(
                label=_display_label(performer.name, performer.performer_id),
                slug=slug,
                href=music_performer_href(performer=performer, slug=slug),
                entity_type='performer',
                entity_id=performer_id,
                sort_order=(index + offset) * 10,
                children=event_nodes,
                image_url=performer.bg_image or performer.image or '',
                extra={'is_default': index == 0 and not include_overview},
            )
        )

    return _sort_tree_nodes(performer_nodes)


def _catalog_events_for_performer(
    performer_id: str,
    category_filter: Q,
) -> list[dict[str, Any]]:
    upcoming = list(
        _upcoming_events()
        .filter(category_filter)
        .filter(Q(performer_a_id=performer_id) | Q(performer_b_id=performer_id))
        .order_by('match_date', 'match_name', 'event_id')
    )
    event_nodes: list[dict[str, Any]] = []
    slug_registry: set[str] = set()
    for event_index, event in enumerate(upcoming[:MAX_EVENTS_PER_PERFORMER]):
        event_nodes.append(
            _event_catalog_node(
                event,
                event_index,
                slug_registry,
                node_extra={'source': 'catalog'},
            )
        )
    return event_nodes


def _cms_event_nodes(parent: NavItem, *, include_hidden: bool) -> list[dict[str, Any]]:
    children = getattr(parent, '_music_event_children', None)
    if children is None:
        qs = parent.children.order_by('sort_order', 'id')
        if not include_hidden:
            qs = qs.filter(is_visible=True)
        children = qs
    nodes: list[dict[str, Any]] = []
    for index, child in enumerate(children):
        extra = dict(child.extra or {})
        entity_id = extra.get('catalog_event_id') or child.slug
        nodes.append(
            _catalog_node(
                label=child.label,
                slug=child.slug,
                href=child.href,
                entity_type='event',
                entity_id=str(entity_id),
                sort_order=child.sort_order or index * 10,
                cms_id=child.pk,
                extra={
                    'source': 'cms',
                    'nav_role': extra.get('nav_role', 'music_event'),
                    'catalog_event_id': extra.get('catalog_event_id', ''),
                },
            )
        )
    return nodes


def _build_music_performer_column_from_cms(
    category_item: NavItem,
    category_filter: Q,
    href_prefix: str,
    *,
    include_hidden: bool,
) -> list[dict[str, Any]]:
    qs = category_item.children.order_by('sort_order', 'id')
    event_children = NavItem.objects.order_by('sort_order', 'id')
    if not include_hidden:
        qs = qs.filter(is_visible=True)
        event_children = event_children.filter(is_visible=True)
    children = list(qs.prefetch_related(Prefetch('children', queryset=event_children, to_attr='_music_event_children')))
    performer_ids = {(child.extra.get('catalog_performer_id') or '').strip()
                     for child in children if isinstance(child.extra, dict)} - {''}
    performers = Performer.objects.in_bulk(performer_ids) if performer_ids else {}
    fallback_ids = {
        (child.extra.get('catalog_performer_id') or '').strip()
        for child in children
        if isinstance(child.extra, dict)
        and (child.extra.get('nav_role') or 'music_performer').strip() != 'music_event'
        and not child._music_event_children
        and (child.extra.get('catalog_performer_id') or '').strip()
    }
    events_by_performer: dict[str, list[Event]] = defaultdict(list)
    if fallback_ids:
        events = (_upcoming_events().filter(category_filter)
                  .filter(Q(performer_a_id__in=fallback_ids) | Q(performer_b_id__in=fallback_ids))
                  .order_by('match_date', 'match_name', 'event_id'))
        for event in events.iterator(chunk_size=512):
            for performer_id in {event.performer_a_id, event.performer_b_id} & fallback_ids:
                bucket = events_by_performer[performer_id]
                if len(bucket) < MAX_EVENTS_PER_PERFORMER:
                    bucket.append(event)
    nodes: list[dict[str, Any]] = []
    for index, child in enumerate(children):
        extra = dict(child.extra or {})
        role = (extra.get('nav_role') or 'music_performer').strip()
        if role == 'music_event':
            continue
        entity_type = 'category_overview' if role == 'category_overview' else 'performer'
        performer_id = (extra.get('catalog_performer_id') or '').strip()
        event_nodes = _cms_event_nodes(child, include_hidden=include_hidden)
        if not event_nodes and performer_id:
            slug_registry: set[str] = set()
            event_nodes = [_event_catalog_node(event, index, slug_registry, node_extra={'source': 'catalog'})
                           for index, event in enumerate(events_by_performer.get(performer_id, []))]
        nodes.append(
            _catalog_node(
                label=child.label,
                slug=child.slug,
                href=music_performer_href(child.href, performer=performers.get(performer_id), slug=child.slug) if entity_type == 'performer' else child.href,
                entity_type=entity_type,
                entity_id=performer_id or str(child.pk),
                sort_order=child.sort_order or index * 10,
                children=event_nodes,
                image_url=child.image_url or '',
                cms_id=child.pk,
                extra={
                    'source': 'cms',
                    'nav_role': role,
                    'catalog_performer_id': performer_id,
                    'is_overview': role == 'category_overview',
                    'is_default': index == 0,
                    'admin_edit_url': _admin_edit_url('performer', performer_id, child.label)
                    if performer_id
                    else '',
                },
            )
        )
    return _sort_tree_nodes(nodes)


def catalog_performers_for_music_category(category_filter: Q) -> list[tuple[str, str, str]]:
    """performer_id, display name, slug for import UI."""
    upcoming = list(
        Event.objects.all()
        .filter(category_filter)
        .select_related('performer_a', 'performer_b')
    )
    performers: dict[str, Performer] = {}
    for event in upcoming:
        for performer in (event.performer_a, event.performer_b):
            if performer is None:
                continue
            performers[performer.performer_id] = performer
    rows = [
        (performer_id, performer.name or performer_id, _performer_slug(performer))
        for performer_id, performer in performers.items()
    ]
    return sorted(rows, key=lambda row: row[1].lower())


def discover_music_category_labels(base_filter: Q) -> list[tuple[str, str]]:
    labels: set[str] = set()
    for subcategory_name, category_name in (
        Event.objects.all()
        .filter(base_filter)
        .values_list('subcategory_name', 'category_name')
        .distinct()
    ):
        label = (subcategory_name or category_name or '').strip()
        if label:
            labels.add(label)
    return sorted([(slugify(label)[:80] or 'category', label) for label in labels], key=lambda row: row[1].lower())


def _merge_music_cms_categories(item, tree, *, include_hidden=False):
    from cms.pages.music_category_pages import category_directory_items, KIND
    from cms.models import SitePage
    from cms.catalog.music_hrefs import canonical_music_href
    pages = list(SitePage.objects.filter(extra__entity_kind=KIND))
    unpublished = {'/' + p.extra['category_slug'] for p in pages if not p.is_published and p.extra.get('category_slug')}
    hidden = {canonical_music_href(n.href) for n in item.children.filter(is_visible=False)} if not include_hidden else set()
    tree = [n for n in tree if n.get('href') not in unpublished | hidden]
    seen = {n.get('href') for n in tree}
    for row in category_directory_items():
        if row['href'] in seen | hidden:
            continue
        tree.append(_catalog_node(label=row['title'], slug=row['slug'], href=row['href'],
            entity_type='music_category', entity_id=str(row['id']), sort_order=1000 + row['sort_order'],
            image_url=row['image_url'], children=[], extra={'source': 'cms', 'nav_role': 'music_category'}))
    return _sort_tree_nodes(tree)


def build_music_category_cascade(
    item: NavItem,
    category_filter: Q,
    href_prefix: str,
    *,
    include_hidden: bool = False,
    lite: bool = False,
) -> list[dict[str, Any]]:
    """CMS categories (or catalog discovery) → performers → events."""
    if not category_filter:
        return []

    max_categories = ADMIN_MAX_MUSIC_CATEGORIES if lite else MAX_MUSIC_CATEGORIES
    prefix = href_prefix.rstrip('/')
    merge_catalog_performers = bool(effective_nav_extra(item).get('merge_catalog_performers', True))
    category_qs = item.children.order_by('sort_order', 'id')
    if not include_hidden:
        category_qs = category_qs.filter(is_visible=True)
    cms_categories = list(category_qs[:max_categories])
    tree: list[dict[str, Any]] = []
    from types import SimpleNamespace
    class EmptyChildren:
        def order_by(self, *args): return self
        def filter(self, **kwargs): return self
        def exists(self): return False
    specs = [('sightseeing','Sightseeing'),('stand-up-comedy','Stand Up Comedy'),('concert','Concert'),
             ('award-show','Award Show'),('festivals','Festivals'),('ballet-and-dance','Ballet and Dance'),('alternative-indie','Alternative & Indie')]
    existing = {slugify((row.extra or {}).get('catalog_category') or row.label).removesuffix('-tickets') for row in cms_categories}
    for key, label in specs:
        if key in existing: continue
        from cms.catalog.event_filters import music_kind_filter_q
        if not Event.objects.filter(music_kind_filter_q(key)).exists():
            continue
        cms_categories.append(SimpleNamespace(pk='music-'+key, slug=key, label=label+' Tickets',
            href='/'+key+'-tickets', sort_order=len(cms_categories)*10, image_url='',
            extra={'music_kind':key,'catalog_category':label}, children=EmptyChildren()))

    if cms_categories:
        for index, category_item in enumerate(cms_categories):
            cat_extra = dict(category_item.extra or {})
            cat_slug = category_item.slug or slugify(category_item.label)
            scoped = _music_category_event_filter(category_filter, category_item.label, cat_extra)
            column_href_prefix = f'{prefix}/{cat_slug}'
            performer_qs = category_item.children.order_by('sort_order', 'id')
            if not include_hidden:
                performer_qs = performer_qs.filter(is_visible=True)
            if performer_qs.exists():
                performer_nodes = _build_music_performer_column_from_cms(
                    category_item,
                    scoped,
                    column_href_prefix,
                    include_hidden=include_hidden,
                )
                if merge_catalog_performers:
                    performer_nodes = _merge_catalog_performers_into_column(
                        performer_nodes,
                        scoped,
                        column_href_prefix,
                    )
            else:
                performer_nodes = _build_performers_for_music_category(
                    scoped,
                    column_href_prefix,
                    include_overview=True,
                    overview_href=category_item.href or column_href_prefix,
                    overview_slug=f'{cat_slug}-overview',
                )
            if cat_extra.get('music_kind') == 'sightseeing' or 'sightseeing' in cat_slug:
                rows = Event.objects.filter(scoped).filter(Q(match_date__gte=timezone.now()) | Q(match_date__isnull=True)).select_related('seo_lifecycle','tournament','performer_a','performer_b').prefetch_related('venue').order_by('match_date','event_id')[:MAX_EVENTS_PER_PERFORMER]
                performer_nodes = [_event_catalog_node(event, index, set()) for index, event in enumerate(rows)]
            else:
                performer_nodes = [row for row in performer_nodes if row.get('extra',{}).get('entity_type') != 'category_overview']
            tree.append(
                _catalog_node(
                    label=category_item.label,
                    slug=cat_slug,
                    href=category_item.href or f'{prefix}/{cat_slug}',
                    entity_type='music_category',
                    entity_id=str(category_item.pk),
                    sort_order=category_item.sort_order or index * 10,
                    children=performer_nodes,
                    image_url=category_item.image_url or '',
                    cms_id=category_item.pk if isinstance(category_item.pk, int) else None,
                    extra={
                        'source': 'cms' if isinstance(category_item.pk, int) else 'catalog',
                        'nav_role': cat_extra.get('nav_role', 'music_category'),
                        'catalog_category': cat_extra.get('catalog_category', category_item.label),
                        'is_default': index == 0,
                    },
                )
            )
        return _merge_music_cms_categories(item, tree, include_hidden=include_hidden)

    for index, (cat_slug, label) in enumerate(discover_music_category_labels(category_filter)[:max_categories]):
        scoped = _music_category_event_filter(category_filter, label, {'catalog_category': label})
        performer_nodes = _build_performers_for_music_category(
            scoped,
            f'{prefix}/{cat_slug}',
            include_overview=True,
            overview_href=f'{prefix}/{cat_slug}',
            overview_slug=f'{cat_slug}-overview',
        )
        tree.append(
            _catalog_node(
                label=label,
                slug=cat_slug,
                href=f'{prefix}/{cat_slug}',
                entity_type='music_category',
                entity_id=cat_slug,
                sort_order=index * 10,
                children=performer_nodes,
                extra={
                    'source': 'catalog',
                    'catalog_category': label,
                    'is_default': index == 0,
                },
            )
        )

    return _merge_music_cms_categories(item, tree, include_hidden=include_hidden)


def build_performer_cascade(
    category_filter: Q,
    href_prefix: str,
    *,
    lite: bool = False,
) -> list[dict[str, Any]]:
    """Backward-compatible flat performers → events (no category column)."""
    performers = _build_performers_for_music_category(category_filter, href_prefix)
    if lite:
        return performers[:ADMIN_MAX_PERFORMERS_PER_MUSIC_CATEGORY]
    return performers


def build_category_list(extra: dict) -> list[dict[str, Any]]:
    """Top-level catalog categories that have synced children (no static link list)."""
    parent_slug = (extra.get('catalog_parent_slug') or '').strip()
    qs = Category.objects.select_related('parent').order_by('name')
    if parent_slug:
        qs = qs.filter(parent__slug=parent_slug)
    else:
        qs = qs.filter(parent__isnull=True)

    tree: list[dict[str, Any]] = []
    for index, category in enumerate(qs[:MAX_CATEGORY_LINKS]):
        slug = category.slug or slugify(category.name)
        tree.append(
            _catalog_node(
                label=category.name,
                slug=slug,
                href=_category_href(category),
                entity_type='category',
                entity_id=str(category.pk),
                sort_order=index * 10,
            )
        )
    return tree


def build_catalog_mega_children(
    item: NavItem,
    extra: dict[str, Any] | None = None,
    *,
    include_hidden: bool = False,
    lite: bool = False,
) -> list[dict[str, Any]]:
    from api.services.event_listing_price import event_card_prices_catalog_only

    extra = extra if extra is not None else effective_nav_extra(item)
    mega = extra.get('mega')
    href_prefix = (extra.get('href_prefix') or item.href or '/').rstrip('/')

    with event_card_prices_catalog_only():
        tree = _build_catalog_mega_children_body(
            item,
            extra,
            mega=mega,
            href_prefix=href_prefix,
            include_hidden=include_hidden,
            lite=lite,
        )

        if mega != 'category_tournament_cascade':
            tree = merge_sports_navigation(tree, extra, include_hidden=include_hidden)
        if href_prefix == '/football-tickets' and not include_hidden:
            # Old CMS selections may still point to a non-football supplier tournament.
            # Keep them editable in admin, but never leak those branches into Football.
            ids = [str(row.get('extra', {}).get('entity_id', '')) for row in tree]
            known = {str(t.pk): t for t in Tournament.objects.filter(pk__in=ids)}
            football_ids = set(str(value) for value in Event.objects.filter(football_events_filter(), tournament_id__in=ids).values_list('tournament_id', flat=True).distinct())
            def football_row(row):
                tournament = known.get(str(row.get('extra', {}).get('entity_id', '')))
                if tournament is None:
                    return True
                return (str(tournament.pk) in football_ids or tournament.category_group_id == 1 or
                        'football' in ((tournament.category_name or '') + ' ' + (tournament.parent_category_name or '')).lower())
            tree = [row for row in tree if football_row(row)]
        return tree

def _build_catalog_mega_children_body(
    item: NavItem,
    extra: dict[str, Any],
    *,
    mega: str,
    href_prefix: str,
    include_hidden: bool,
    lite: bool,
) -> list[dict[str, Any]]:
    if mega == 'category_tournament_cascade':
        return build_category_tournament_cascade(extra, include_hidden=include_hidden)
    if mega in ('football_cascade', 'tournament_cascade'):
        category_filter = _category_filter_from_extra(extra)
        if mega == 'football_cascade' or href_prefix == '/football-tickets':
            category_filter &= football_events_filter()
        return build_tournament_cascade(category_filter, href_prefix, extra, lite=lite)

    if mega == 'music_category_cascade':
        return build_music_category_cascade(
            item,
            _category_filter_from_extra(extra),
            href_prefix,
            include_hidden=include_hidden,
            lite=lite,
        )

    if mega == 'performer_cascade':
        return build_performer_cascade(_category_filter_from_extra(extra), href_prefix, lite=lite)

    if mega == 'category_list':
        return build_category_list(extra)

    return []


def repair_nav_mega_roots(menu) -> None:
    """Persist mega config on catalog mega roots and drop obsolete flat CMS children."""
    from cms.models import NavItem
    from cms.preserve import is_cms_preserved, merge_seed_extra
    from cms.content.force import seed_force_enabled

    for slug, defaults in PRIMARY_NAV_MEGA_DEFAULTS.items():
        item = NavItem.objects.filter(menu=menu, slug=slug, parent__isnull=True).first()
        if item is None:
            continue
        if is_cms_preserved(item.extra) and not seed_force_enabled():
            continue
        if seed_force_enabled():
            merged = {**defaults, **(item.extra or {})}
            if slug == 'sports-tickets':
                for key in (
                    'mega',
                    'mega_columns',
                    'catalog_parent_category',
                    'catalog_exclude_parent',
                    'href_prefix',
                ):
                    merged[key] = defaults[key]
        else:
            merged = merge_seed_extra(item.extra, defaults)
        if item.extra != merged:
            item.extra = merged
            item.save(update_fields=['extra', 'updated_at'])
        if seed_force_enabled() and defaults.get('mega') in ('tournament_cascade', 'football_cascade'):
            NavItem.objects.filter(menu=menu, parent=item).delete()


def repair_primary_nav_mega(menu) -> None:
    """Backward-compatible alias for the primary navigation menu."""
    repair_nav_mega_roots(menu)


def build_football_mega_children() -> list[dict[str, Any]]:
    """Backward-compatible helper for admin stats/tests."""
    return build_tournament_cascade(FOOTBALL_CATEGORY_FILTER, '/football-tickets')


def football_catalog_stats(tree_tournament_count: int | None = None) -> dict[str, int]:
    now = timezone.now()
    upcoming = lifecycle_upcoming_events(now=now).exclude(
        tournament_id__isnull=True
    )
    tournament_ids = list(upcoming.values_list('tournament_id', flat=True).distinct())
    football_ids = (
        Tournament.objects.filter(tournament_id__in=tournament_ids)
        .filter(FOOTBALL_CATEGORY_FILTER)
        .values_list('tournament_id', flat=True)
        .distinct()
    )
    return {
        'upcoming_events': upcoming.count(),
        'tournaments_with_events': len(set(tournament_ids)),
        'football_tournaments': len(set(football_ids)),
        'tree_tournaments': tree_tournament_count
        if tree_tournament_count is not None
        else len(build_football_mega_children()),
    }


def build_category_tournament_cascade(extra, *, include_hidden=False):
    import json
    from copy import deepcopy
    return deepcopy(_category_tournament_cascade_rows(json.dumps(extra, sort_keys=True), include_hidden, _href_index_only.get() or _menu_only.get()))


@memoize_catalog_rows
def _category_tournament_cascade_rows(extra_json, include_hidden, href_only):
    """Catalog hierarchy with menu-only customization at each level."""
    import json
    extra = json.loads(extra_json)
    from cms.pages.entity_storefront_href import batch_tournament_storefront_hrefs
    categories = list(Category.objects.select_related('parent').order_by('name', 'pk'))
    parent_slug = extra.get('catalog_parent_slug')
    sports = next((c for c in categories if c.name.lower() == 'sports'), None)
    roots = [c for c in categories if (
        c.parent and c.parent.slug == parent_slug if parent_slug else
        c.parent_id == sports.pk if sports else c.parent_id is None
    ) and c.name.lower() not in ('football', 'football tickets')]
    # Production feeds can flatten every sport into one umbrella category.
    # Build a read-only taxonomy; never recreate deleted supplier rows or CMS pages.
    if not roots and sports is not None:
        from types import SimpleNamespace
        sport_names = ('Boxing', 'Cricket', 'Formula 1', 'Fight', 'Football', 'Golf',
                       'Summer Games', 'Rugby', 'Tennis', 'Basketball', 'Motorsports', 'NBA', 'NFL', 'Other sports')
        roots = [SimpleNamespace(pk='sport-' + slugify(name), name=name,
                 slug=slugify(name), parent=sports, parent_id=sports.pk)
                 for name in sport_names]
    owner = {}
    by_id = {c.pk: c for c in categories}
    root_ids = {c.pk for c in roots}
    for category in categories:
        cursor, seen = category, set()
        while cursor and cursor.pk not in seen:
            seen.add(cursor.pk)
            if cursor.pk in root_ids:
                owner[category.pk] = cursor.pk
                break
            cursor = by_id.get(cursor.parent_id)
    # Supplier imports may create duplicate categories outside the CMS sports tree.
    root_by_slug = {c.slug: c.pk for c in roots}
    for category in categories:
        cursor, seen = category, set()
        while cursor and cursor.pk not in seen:
            seen.add(cursor.pk)
            if cursor.slug in root_by_slug:
                owner[category.pk] = root_by_slug[cursor.slug]
                break
            cursor = by_id.get(cursor.parent_id)
    names = {c.name.lower(): owner[c.pk] for c in categories if c.pk in owner}
    tournaments = list(Tournament.objects.order_by('tournament_name', 'tournament_id'))
    grouped = defaultdict(list)
    sport_aliases = {
        'Formula 1': r'formula\s*1|grand prix|\bf1\b',
        'Tennis': r'tennis|wimbledon|roland.garros|us open|australian open',
        'Boxing': r'boxing', 'NFL': r'\bnfl\b|super bowl',
        'Rugby': r'rugby|six nations', 'Cricket': r'cricket|ashes',
        'Basketball': r'basketball', 'NBA': r'\bnba\b', 'Golf': r'golf',
        'Fight': r'\bufc\b|\bmma\b', 'Motorsports': r'motogp|motorsport|nascar',
        'Summer Games': r'summer games|olympic',
        'F1': r'formula\s*1|grand prix|\bf1\b',
        'UFC': r'\bufc\b|\bmma\b',
        'LA 2028': r'summer games|olympic',
    }
    for tournament in tournaments:
        football = str(tournament.category_group_id or '') == '1' or (tournament.category_name or '').lower() in ('football', 'soccer')
        category_id = root_by_slug.get('football') if football else owner.get(tournament.category_id)
        if 'summer games 2028' in (tournament.tournament_name or '').lower():
            category_id = root_by_slug.get('la-2028') or root_by_slug.get('summer-games') or category_id
        if category_id is None:
            category_id = names.get((getattr(tournament, 'subcategory_name', '') or '').lower()) or names.get((tournament.category_name or '').lower())
        if category_id is None and (tournament.category_name or '').strip().lower() == 'sports':
            # Some supplier tournaments carry only the umbrella Sports category.
            name = (tournament.tournament_name or '').strip().lower()
            category_id = names.get(name)
            if category_id is None and 'summer games 2028' in name:
                category_id = root_by_slug.get('la-2028') or root_by_slug.get('summer-games')
            if category_id is None:
                # Match a complete sport name, never arbitrary substrings (e.g. golf/football).
                candidates = sorted(roots, key=lambda c: len(c.name), reverse=True)
                for root in candidates:
                    if re.search(r'(?<!\w)' + re.escape(root.name.strip().lower()) + r'(?!\w)', name):
                        category_id = root.pk
                        break
        if category_id is None and (tournament.category_id == getattr(sports, 'pk', None) or
                                    (tournament.category_name or '').lower() == 'sports'):
            name = tournament.tournament_name or ''
            for root in roots:
                if root.name in sport_aliases and re.search(sport_aliases[root.name], name, re.I):
                    category_id = root.pk
                    break
            if category_id is None:
                category_id = next((r.pk for r in roots if r.name == 'Other sports'), None)
        if category_id:
            grouped[category_id].append(tournament)
    ids = [t.pk for rows in grouped.values() for t in rows]
    hrefs = batch_tournament_storefront_hrefs(ids)
    events = defaultdict(list)
    category_events = Event.objects.filter(tournament_id__in=ids).filter(
        Q(match_date__gte=timezone.now()) | Q(match_date__isnull=True)
    ).select_related(
        'seo_lifecycle',
        'tournament', 'tournament__category', 'tournament__category__parent',
        'category', 'category__parent', 'performer_a', 'performer_b',
    ).prefetch_related(*([] if _href_index_only.get() or _menu_only.get() else ['venue'])).order_by('match_date', 'event_id')
    for event in ([] if href_only else category_events):
        events[event.tournament_id].append(event)
    from cms.public_cache import _request_memo
    memo = _request_memo.get()
    if memo is not None and not _href_index_only.get() and not _menu_only.get():
        memo.setdefault('event_card_records', {}).update(
            (row.event_id, row) for rows in events.values() for row in rows)
    tree, registry = [], set()
    for i, category in enumerate(roots):
        children = []
        for j, tournament in enumerate(grouped[category.pk]):
            slug = _tournament_slug(tournament.tournament_name)
            children.append(_catalog_node(
                label=_display_label(tournament.tournament_name, 'Tournament'), slug=slug,
                href=hrefs.get(tournament.pk) or f'/sports-tickets/{slug}',
                entity_type='tournament', entity_id=tournament.pk, sort_order=j * 10,
                children=[] if href_only else [_event_catalog_node(event, k, registry) for k, event in enumerate(events[tournament.pk][:MAX_EVENTS_PER_TEAM])],
            ))
        synthetic = str(category.pk).startswith('sport-')
        if not children and synthetic:
            continue
        category_label = {'Summer Games': 'LA 2028', 'Formula 1': 'F1'}.get(category.name, category.name)
        tree.append(_catalog_node(label=_display_label(category_label, 'Category'), slug=category.slug,
            href=_category_href(category),
            entity_type='category', entity_id=str(category.pk), sort_order=i * 10, children=children))
    category_order = [str(value) for value in extra.get('catalog_category_order', [])]
    hidden = {str(value) for value in extra.get('catalog_category_hidden', [])}
    overrides = extra.get('catalog_category_overrides') or {}
    for row in tree:
        key = str(row['extra']['entity_id'])
        values = overrides.get(key) or {}
        for field in ('label', 'href'):
            if values.get(field):
                row[field] = values[field]
        row['is_visible'] = key not in hidden
    tree.sort(key=lambda row: category_order.index(str(row['id'])) if str(row['id']) in category_order else len(category_order))
    return default_category_priority(merge_sports_navigation(tree, extra, include_hidden=include_hidden), extra)


def default_category_priority(tree, extra):
    """Sports Tickets default order: categories that have visible tournaments come first.

    Within each group categories stay alphabetical. An order the admin saved in the menu editor
    (sports_navigation.orders['']) is used as it is, so a saved order always wins.
    """
    orders = ((extra or {}).get('sports_navigation') or {}).get('orders') or {}
    if orders.get(''):
        return tree

    def rank(row):
        has_tournaments = any(child.get('is_visible', True) for child in row.get('children') or [])
        return (0 if has_tournaments else 1, _navigation_label_key(row.get('label') or ''))

    ordered = sorted(tree, key=rank)
    for index, row in enumerate(ordered):
        row['sort_order'] = index * 10
    return ordered


def merge_sports_navigation(tree, extra, *, include_hidden=False):
    tree = deepcopy(tree)
    config = extra.get('sports_navigation') or {}
    custom = config.get('custom') or {}
    overrides = config.get('overrides') or {}
    orders = config.get('orders') or {}
    catalogue = {}
    def collect(rows):
        for row in rows:
            catalogue[(row['extra']['entity_type'], str(row['extra']['entity_id']))] = row
            collect(row['children'])
    collect(tree)

    def merge(rows, parent='', depth=0):
        keyed = []
        for row in rows:
            key = f"{parent + '/' if parent else ''}{row['extra']['entity_type']}:{row['extra']['entity_id']}"
            keyed.append((key, row))
        for key, value in custom.items():
            if value.get('parent', '') == parent:
                linked = catalogue.get((value['entity_type'], str(value.get('entity_id') or '')))
                if linked is None and value['entity_type'] == 'tournament' and not value.get('entity_id'):
                    matches = [n for (kind, _), n in catalogue.items() if kind == 'tournament' and
                               (n['href'].rstrip('/') == value['href'].rstrip('/') or
                                _navigation_label_key(n['label']) == _navigation_label_key(value['label']))]
                    if len(matches) == 1:
                        linked = matches[0]
                if linked is not None:
                    node = deepcopy(linked)
                    node.update(label=value['label'], href=value['href'])
                    # A linked selection replaces the default row, not its children.
                    keyed = [(k, n) for k, n in keyed if not (
                        n['extra']['entity_type'] == value['entity_type'] and
                        str(n['extra']['entity_id']) == str(linked['extra']['entity_id']))]
                else:
                    node = _catalog_node(label=value['label'], slug=slugify(value['label']),
                        href=value['href'], entity_type=value['entity_type'], entity_id=value.get('entity_id') or key,
                        sort_order=len(keyed) * 10, extra={'source': 'custom'})
                keyed.append((key, node))
        order = orders.get(parent, [])
        keyed.sort(key=lambda pair: order.index(pair[0]) if pair[0] in order else len(order))
        result = []
        for key, row in keyed:
            row.update({k: v for k, v in overrides.get(key, {}).items() if k in ('label', 'href', 'is_visible')})
            if not include_hidden and not row['is_visible']:
                continue
            if include_hidden:
                row['extra']['management_key'] = key
            row['children'] = merge(row['children'], key, depth + 1) if depth < 2 else []
            row['sort_order'] = len(result) * 10
            result.append(row)
        return result
    return merge(tree)
