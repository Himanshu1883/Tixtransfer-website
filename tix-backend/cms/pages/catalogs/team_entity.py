from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal
from typing import Any

from api.models import Event
from cms.models import PageSection, SitePage
from cms.public_cache import memoize_catalog_rows
from cms.pages.catalogs.entity_detail import (
    _event_item,
    _is_home_event,
    _team_events_qs,
    build_browse_other_teams_items,
    build_team_club_info_items,
    enrich_team_page_extra,
    entity_upcoming_events,
    team_display_context,
)
from cms.pages.catalogs.homepage import _event_price_line
from cms.pages.kinds import DIRECTORY_FOOTBALL_TEAMS, ENTITY_TEAM
FOOTBALL_HUB_SLUG = 'football-tickets'

TEAM_ENTITY_SECTION_KEYS = [
    'hero',
    'upcoming-events',
    'browse-other-teams',
    'no-membership',
    'ticket-prices',
    'ticket-demand',
    'home-tickets',
    'away-tickets',
    'ticket-guide',
    'hospitality',
    'how-to-buy',
    'delivery-entry',
    'club-story',
    'club-info',
    'faqs',
    'trust-banner',
    'reviews',
    'why-us',
]


def team_section_template_key(section: PageSection) -> str:
    """Stable catalog role; API `key` may be renamed in the CMS."""
    extra = section.extra or {}
    return str(extra.get('template_key') or section.key or '').strip()


def team_template_keys_on_page(page: SitePage) -> set[str]:
    return {team_section_template_key(section) for section in page.sections.all()}


def find_team_section_by_template(page: SitePage, template_key: str) -> PageSection | None:
    for section in page.sections.all():
        if team_section_template_key(section) == template_key:
            return section
    return None


def dedupe_team_template_sections(page: SitePage) -> int:
    """Remove duplicate sections that share the same template_key (keep customized row)."""
    if (page.extra or {}).get('entity_kind') != ENTITY_TEAM:
        return 0
    buckets: dict[str, list[PageSection]] = defaultdict(list)
    for section in page.sections.all():
        buckets[team_section_template_key(section)].append(section)
    removed = 0
    for template_key, sections in buckets.items():
        if len(sections) <= 1:
            continue
        sections.sort(key=lambda row: (row.key == template_key, -row.updated_at.timestamp(), -row.pk))
        for duplicate in sections[1:]:
            duplicate.delete()
            removed += 1
    return removed


@memoize_catalog_rows
def _football_hub_page() -> SitePage | None:
    return SitePage.objects.filter(
        slug=FOOTBALL_HUB_SLUG,
        page_type=SitePage.TYPE_CATEGORY_HUB,
        is_published=True,
    ).first()


@memoize_catalog_rows
def _football_teams_directory_section(key: str) -> PageSection | None:
    page = SitePage.objects.filter(
        slug=DIRECTORY_FOOTBALL_TEAMS,
        page_type=SitePage.TYPE_DIRECTORY,
        is_published=True,
    ).first()
    if page is None:
        return None
    return page.sections.filter(key=key, is_visible=True).first()


@memoize_catalog_rows
def _football_hub_section(key: str) -> PageSection | None:
    hub = _football_hub_page()
    if hub is None:
        return None
    return hub.sections.filter(key=key, is_visible=True).first()


def _hub_section_items(key: str) -> list[dict]:
    section = _football_hub_section(key)
    if section is None:
        return []
    return [
        {
            'id': f'hub-{key}-{item.pk}',
            'title': item.title,
            'subtitle': item.subtitle,
            'body': item.body,
            'slug': item.slug,
            'href': item.href,
            'image_url': item.image_url,
            'badge': item.badge,
            'is_visible': item.is_visible,
            'sort_order': item.sort_order,
            'extra': {**(item.extra or {}), 'source': 'catalog', 'content_ref': FOOTBALL_HUB_SLUG},
        }
        for item in section.items.filter(is_visible=True).order_by('sort_order', 'id')
    ]


def _hub_section_snapshot(key: str) -> dict[str, Any]:
    section = _football_hub_section(key)
    if section is None:
        return {}
    return {
        'heading': section.heading,
        'subheading': section.subheading,
        'body': section.body,
        'cta_label': section.cta_label,
        'cta_href': section.cta_href,
        'background_image_url': section.background_image_url,
        'extra': dict(section.extra or {}),
    }


def _substitute(text: str, ctx: dict[str, str]) -> str:
    if not text:
        return text
    out = text
    for key, value in ctx.items():
        out = out.replace(f'{{{key}}}', value or '')
    return out


def _team_name_and_id(page: SitePage) -> tuple[str, str]:
    extra = page.extra or {}
    return (
        str(extra.get('title') or page.title or '').strip(),
        str(extra.get('catalog_id') or extra.get('entity_id') or '').strip(),
    )


def _event_price_value(event: Event) -> Decimal | None:
    if event.price_start_from and event.price_start_from > 0:
        return event.price_start_from
    return None


def _format_price_range(events: list[Event]) -> str:
    priced = [e for e in events if _event_price_value(e) is not None]
    if not priced:
        sample = next((e for e in events if e.price_with_symbol), None)
        return sample.price_with_symbol if sample else ''
    values = [_event_price_value(e) for e in priced]
    assert values
    mn = min(values)  # type: ignore[type-var]
    mx = max(values)  # type: ignore[type-var]
    symbol = priced[0].currency or '£'
    if mn == mx:
        return f'From {symbol}{mn}'
    return f'{symbol}{mn}–{symbol}{mx}'


def collect_team_event_stats(page: SitePage) -> dict[str, Any]:
    """The team's fixture statistics. Every team section of a page uses them, so within one page
    render (the request memo) they're computed once instead of once per section. Read-only."""
    from cms.public_cache import _request_memo

    memo = _request_memo.get()
    key = f'team-event-stats:{page.pk}'
    if memo is not None and page.pk and key in memo:
        return memo[key]
    stats = _collect_team_event_stats(page)
    if memo is not None and page.pk:
        memo[key] = stats
    return stats


def _collect_team_event_stats(page: SitePage) -> dict[str, Any]:
    team_name, catalog_id = _team_name_and_id(page)
    events = list(_team_events_qs(page).order_by('match_date'))
    home: list[Event] = []
    away: list[Event] = []
    by_tournament: dict[str, list[Event]] = defaultdict(list)
    home_stadiums: Counter[str] = Counter()
    countries: Counter[str] = Counter()
    leagues: Counter[str] = Counter()

    for event in events:
        comp = (event.tournament_name or event.parent_category_name or event.category_name or '').strip()
        if comp:
            by_tournament[comp].append(event)
            leagues[comp] += 1
        if event.country_name:
            countries[event.country_name] += 1
        if _is_home_event(event, team_name, catalog_id):
            home.append(event)
            if event.stadium_name:
                home_stadiums[event.stadium_name] += 1
        else:
            away.append(event)

    primary_stadium = home_stadiums.most_common(1)[0][0] if home_stadiums else ''
    primary_country = countries.most_common(1)[0][0] if countries else ''
    primary_league = leagues.most_common(1)[0][0] if leagues else ''

    return {
        'events': events,
        'home_events': home,
        'away_events': away,
        'by_tournament': dict(by_tournament),
        'event_count': len(events),
        'home_count': len(home),
        'away_count': len(away),
        'primary_stadium': primary_stadium,
        'primary_country': primary_country,
        'primary_league': primary_league,
        'price_range_all': _format_price_range(events),
    }


def _team_page_href(page: SitePage) -> str:
    extra = page.extra or {}
    href = extra.get('storefront_href')
    if isinstance(href, str) and href.strip():
        from cms.pages.entity_storefront_href import normalize_storefront_href
        return normalize_storefront_href(href)
    slug = extra.get('storefront_slug') or page.slug
    return f'/{str(slug).lstrip("/")}'


def build_team_breadcrumbs(page: SitePage) -> list[dict[str, str]]:
    """SEO task 19. A club: Home > Football Tournaments > [its domestic league] > Club. A national
    team (or a club whose league has no page): Home > Football Tickets > Team."""
    ctx = team_display_context(page)
    league = _league_page(ctx['league'])
    if league is not None:
        return [
            {'label': 'Home', 'href': '/'},
            {'label': 'Football Tournaments', 'href': '/football-tournaments'},
            {'label': str((league.extra or {}).get('title') or league.title).removesuffix(' Tickets'), 'href': f'/{league.slug}'},
            {'label': ctx['name'], 'href': _team_page_href(page)},
        ]
    hub = _football_hub_page()
    hub_label = hub.title if hub else 'Football Tickets'
    hub_href = f'/{hub.slug}' if hub else f'/{FOOTBALL_HUB_SLUG}'
    return [
        {'label': 'Home', 'href': '/'},
        {'label': hub_label, 'href': hub_href},
        {'label': ctx['name'], 'href': _team_page_href(page)},
    ]


def _league_page(league_name: str) -> SitePage | None:
    """The published tournament page for a team's league name ("Premier League" ->
    premier-league-tickets), or None (national teams, or a stadium in the subtitle)."""
    from django.utils.text import slugify
    base = slugify((league_name or '').removesuffix(' Tickets'))
    if not base:
        return None
    return (SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, is_published=True,
                                    extra__entity_kind='tournament', slug__in=[f'{base}-tickets', base])
            .order_by('pk').first())


def build_team_entity_section_items(
    section_key: str,
    page: SitePage,
    *,
    section: PageSection | None = None,
) -> list[dict] | None:
    if (page.extra or {}).get('entity_kind') != ENTITY_TEAM:
        return None
    template_key = section_key
    if section is not None:
        template_key = team_section_template_key(section)
    if template_key not in TEAM_ENTITY_SECTION_KEYS:
        return None
    section_key = template_key

    stats = collect_team_event_stats(page)
    ctx = team_display_context(page)
    template_ctx = {
        'name': ctx['name'],
        'team': ctx['name'],
        'stadium': ctx['stadium'],
        'city': ctx['city'],
        'league': ctx['league'],
        'country': stats['primary_country'] or ctx.get('country', ''),
    }

    if section_key in {'upcoming-events', 'upcoming-fixtures', 'featured-fixtures'}:
        try:
            limit = int((page.extra or {}).get('fixtures_limit') or 24)
        except (TypeError, ValueError):
            limit = 24
        return entity_upcoming_events(page, limit=limit)

    if section_key == 'browse-other-teams':
        sec = section or find_team_section_by_template(page, 'browse-other-teams')
        raw_limit = (sec.extra or {}).get('limit') if sec else None
        try:
            limit = int(raw_limit or 28)
        except (TypeError, ValueError):
            limit = 28
        return build_browse_other_teams_items(page, limit=limit)

    if section_key == 'club-info':
        return build_team_club_info_items(page)

    if section_key == 'home-tickets':
        return [_event_item(event, i) for i, event in enumerate(stats['home_events'][:24])]

    if section_key == 'away-tickets':
        return [_event_item(event, i) for i, event in enumerate(stats['away_events'][:24])]

    if section_key == 'ticket-demand':
        items: list[dict] = []
        rows = [
            (
                'Upcoming fixtures',
                str(stats['event_count']),
                'Listed on the marketplace for this team',
            ),
            (
                'Home fixtures',
                str(stats['home_count']),
                stats['primary_stadium'] or ctx['stadium'],
            ),
            (
                'Away fixtures',
                str(stats['away_count']),
                stats['primary_country'] or ctx['city'],
            ),
        ]
        if stats['price_range_all']:
            rows.append(('From price', stats['price_range_all'], 'Across current listings'))
        for index, (title, value, body) in enumerate(rows, start=1):
            items.append(
                {
                    'id': f'demand-{index}',
                    'title': title,
                    'subtitle': value,
                    'body': body,
                    'slug': f'demand-{index}',
                    'href': '',
                    'image_url': '',
                    'badge': value,
                    'is_visible': True,
                    'sort_order': index * 10,
                    'extra': {'source': 'catalog', 'entity_type': 'stat', 'entity_id': str(index)},
                }
            )
        return items

    if section_key == 'ticket-guide':
        items = []
        for index, event in enumerate(stats['events'][:4], start=1):
            items.append(_event_item(event, index - 1))
        return items

    if section_key in {'how-to-buy', 'delivery-entry', 'faqs', 'reviews', 'why-us'}:
        hub_items = _hub_section_items(section_key)
        if hub_items:
            for item in hub_items:
                item['title'] = _substitute(item['title'], template_ctx)
                item['body'] = _substitute(item['body'], template_ctx)
            return hub_items
        return []

    return []


def _team_section_content_locked(section: PageSection) -> bool:
    return (section.extra or {}).get('source') == 'cms'


def _section_field_has_copy(section: PageSection, field: str) -> bool:
    return bool(str(getattr(section, field, '') or '').strip())


def _apply_section_copy(payload: dict, section: PageSection, field: str, value: str) -> None:
    # Blank admin fields stay blank on the site; this text is only saved by the one-time backfill
    # (cms/generated_copy.py).
    from cms.generated_copy import COPY_FIELDS, filling_generated_copy

    if (field in COPY_FIELDS and not filling_generated_copy()) or _team_section_content_locked(section):
        return
    if _section_field_has_copy(section, field):
        return
    if value is not None and str(value).strip():
        payload[field] = value


def apply_team_entity_section_content(
    payload: dict,
    section: PageSection,
    page: SitePage,
    *,
    admin_preview: bool = False,
) -> dict:
    if (page.extra or {}).get('entity_kind') != ENTITY_TEAM:
        return payload
    if _team_section_content_locked(section):
        return payload
    template_key = team_section_template_key(section)
    if template_key not in TEAM_ENTITY_SECTION_KEYS:
        return payload

    enrich_team_page_extra(page, persist=not admin_preview)
    ctx = team_display_context(page)
    stats = (
        {
            'events': [],
            'home_events': [],
            'away_events': [],
            'by_tournament': {},
            'event_count': 0,
            'home_count': 0,
            'away_count': 0,
            'primary_stadium': '',
            'primary_country': '',
            'primary_league': '',
            'price_range_all': '',
        }
        if admin_preview
        else collect_team_event_stats(page)
    )
    template_ctx = {
        'name': ctx['name'],
        'team': ctx['name'],
        'stadium': ctx['stadium'],
        'city': ctx['city'],
        'league': ctx['league'],
        'country': stats['primary_country'],
    }
    extra = dict(payload.get('extra') or {})
    extra.setdefault('source', 'catalog')

    key = template_key
    if key == 'hero':
        _apply_section_copy(payload, section, 'heading', f'{ctx["name"]} Tickets')
        _apply_section_copy(payload, section, 'subheading', ctx['league'] or stats['primary_league'])
        if not _team_section_content_locked(section):
            extra.update(
                {
                    'heading_tag': extra.get('heading_tag') or 'h1',
                    'subheading_tag': extra.get('subheading_tag') or 'p',
                    'search_placeholder': extra.get('search_placeholder') or f'Search {ctx["name"]} fixtures…',
                    'image_url': extra.get('image_url') or ctx['image_url'],
                }
            )
    elif key == 'upcoming-events':
        _apply_section_copy(payload, section, 'heading', f'Upcoming {ctx["name"]} matches')
        _apply_section_copy(payload, section, 'subheading', 'Live availability')
        extra['layout'] = extra.get('layout') or 'fixtures_with_filters'
    elif key == 'browse-other-teams':
        hub = _football_hub_page()
        _apply_section_copy(payload, section, 'heading', 'Browse Other Teams')
        _apply_section_copy(payload, section, 'subheading', 'Explore More')
        _apply_section_copy(
            payload,
            section,
            'body',
            'Jump to verified ticket listings for more clubs and national teams across Europe.',
        )
        _apply_section_copy(payload, section, 'cta_href', f'/{hub.slug}' if hub else f'/{FOOTBALL_HUB_SLUG}')
        _apply_section_copy(payload, section, 'cta_label', 'View football hub')
    elif key == 'no-membership':
        _apply_section_copy(payload, section, 'heading', f'Buy {ctx["name"]} tickets with more flexibility')
        _apply_section_copy(payload, section, 'subheading', f'{ctx["name"]} tickets, your way')
        stadium = ctx['stadium'] or stats['primary_stadium']
        location = ', '.join(part for part in (ctx['city'], stats['primary_country']) if part)
        extra['layout'] = 'confidence_with_sidecards'
        extra['bullets'] = [part for part in (
            f'{stats["event_count"]} upcoming fixtures' if stats['event_count'] else '',
            stadium,
            f'{stats["home_count"]} home · {stats["away_count"]} away' if stats['event_count'] else '',
            stats['price_range_all'],
        ) if part]
        extra['sidecards'] = [
            {
                'key': 'venue',
                'subheading': stadium,
                'heading': stadium or ctx['name'],
                'body': location,
                'image_url': ctx['image_url'],
                'image_alt': location or stadium,
                'facts': [part for part in (location, stats['price_range_all']) if part],
            }
        ]
    elif key == 'ticket-prices':
        # The live fixture table comes from cms/dynamic_pricing.py ("Show only my text" turns it off).
        _apply_section_copy(payload, section, 'heading', f'{ctx["name"]} ticket prices')
    elif key == 'ticket-demand':
        _apply_section_copy(payload, section, 'heading', f'{ctx["name"]} ticket availability')
    elif key == 'home-tickets':
        stadium = ctx['stadium'] or stats['primary_stadium']
        _apply_section_copy(
            payload,
            section,
            'heading',
            f'{ctx["name"]} home tickets at {stadium}' if stadium else f'{ctx["name"]} home tickets',
        )
    elif key == 'away-tickets':
        _apply_section_copy(payload, section, 'heading', f'{ctx["name"]} away tickets')
    elif key == 'ticket-guide':
        _apply_section_copy(payload, section, 'heading', f'Choose a {ctx["name"]} fixture')
    elif key == 'hospitality':
        hub = _hub_section_snapshot('hospitality')
        if hub:
            _apply_section_copy(
                payload,
                section,
                'heading',
                _substitute(hub.get('heading', ''), template_ctx) or f'{ctx["name"]} hospitality',
            )
            _apply_section_copy(payload, section, 'body', hub.get('body', ''))
            if not _team_section_content_locked(section):
                extra.update(hub.get('extra') or {})
        priced = sorted(
            [e for e in stats['events'] if _event_price_value(e)],
            key=lambda e: _event_price_value(e) or Decimal(0),
            reverse=True,
        )[:5]
        if priced:
            extra['pricing_table'] = {
                'columns': ['Fixture', 'From price'],
                'rows': [
                    [e.match_name or e.event_id, _event_price_line(e) or str(_event_price_value(e))]
                    for e in priced
                ],
            }
    elif key == 'club-story':
        _apply_section_copy(payload, section, 'heading', ctx['name'])
        _apply_section_copy(payload, section, 'subheading', ctx['league'] or stats['primary_league'])
    elif key == 'club-info':
        _apply_section_copy(payload, section, 'heading', f'{ctx["name"]} at a glance')
    elif key == 'faqs':
        hub = _hub_section_snapshot('faqs')
        default_heading = (
            _substitute(hub.get('heading', ''), template_ctx) if hub else f'FAQs about {ctx["name"]} tickets'
        )
        _apply_section_copy(payload, section, 'heading', default_heading or f'FAQs about {ctx["name"]} tickets')
    elif key in {'how-to-buy', 'delivery-entry', 'reviews', 'why-us', 'trust-banner'}:
        hub = _hub_section_snapshot(key)
        if hub:
            for field in ('heading', 'subheading', 'body', 'cta_label', 'cta_href', 'background_image_url'):
                if hub.get(field):
                    _apply_section_copy(payload, section, field, _substitute(str(hub[field]), template_ctx))
            if not _team_section_content_locked(section):
                hub_extra = hub.get('extra') or {}
                extra = {**hub_extra, **extra}
        if key == 'trust-banner':
            _apply_section_copy(payload, section, 'cta_href', '#upcoming-events')
            _apply_section_copy(payload, section, 'cta_label', 'Browse matches')

    payload['extra'] = extra
    if (
        not admin_preview
        and key in {'how-to-buy', 'delivery-entry', 'faqs', 'reviews', 'why-us'}
        and not payload.get('items')
    ):
        payload['items'] = build_team_entity_section_items(key, page, section=section)
    return payload


def team_entity_uses_catalog(section: PageSection, page: SitePage) -> bool:
    if (page.extra or {}).get('entity_kind') != ENTITY_TEAM:
        return False
    extra = section.extra or {}
    if extra.get('source') == 'cms':
        return False
    if team_section_template_key(section) in TEAM_ENTITY_SECTION_KEYS:
        return True
    return False
