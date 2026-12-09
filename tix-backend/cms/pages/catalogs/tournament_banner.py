"""Live facts for the tournament hero banner (season pill, trust badges and the stats panel).

The hero section's own extra holds what the admin sets (season label, badges, dates, note);
everything else comes from the catalogue: fixtures on sale, cheapest ticket, next match and
season span. Served as the hero section's `extra.banner`.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Max, Min
from django.utils import timezone

from cms.models import PageSection, SitePage

DEFAULT_TRUST_BADGES = (
    'Every order is 150% guaranteed',
    'Verified sellers',
    'Trusted since 2006',
    'Rated Great on Trustpilot',
)
DEFAULT_TRUST_BADGES_AR = (
    'كل طلب مضمون بنسبة 150%',
    'بائعون موثّقون',
    'موثوق منذ 2006',
    'تقييم ممتاز على Trustpilot',
)
DEFAULT_BANNER_COLOR = '#2d0f45'
# 'stats': the banner with live stats; 'classic': the earlier photo hero with search bar.
BANNER_STYLE_STATS = 'stats'
BANNER_STYLE_CLASSIC = 'classic'
BANNER_STYLES = (BANNER_STYLE_STATS, BANNER_STYLE_CLASSIC)
# Scanned (cheapest first) for a fixture that can still be bought.
PRICE_CANDIDATES = 10


def banner_trust_badges(extra: dict, locale: str = 'en') -> list[str]:
    """Saved badges, including a deliberately empty list; the defaults until the admin saves."""
    badges = extra.get('trust_badges')
    if not isinstance(badges, list):
        return list(DEFAULT_TRUST_BADGES_AR if locale == 'ar' else DEFAULT_TRUST_BADGES)
    return [str(badge).strip() for badge in badges if str(badge).strip()]


def banner_style(extra: dict) -> str:
    style = str(extra.get('banner_style') or '').strip()
    return style if style in BANNER_STYLES else BANNER_STYLE_STATS


def banner_color(extra: dict) -> str:
    color = str(extra.get('banner_color') or '').strip()
    return color if re.fullmatch(r'#[0-9a-fA-F]{6}', color) else DEFAULT_BANNER_COLOR


def _parse_date(value) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value or '').strip())
    except ValueError:
        return None


def _local_start(event):
    from cms.event_lifecycle import effective_start
    from cms.module_copy import event_timezone

    start = effective_start(event)
    if not start:
        return None
    return start.astimezone(event_timezone(event) or timezone.get_current_timezone())


def _price_label(event) -> str:
    label = (event.price_with_symbol or '').strip()
    if label.lower().startswith('from '):
        label = label[5:].strip()
    if label:
        # "£ 41.95" -> "£41.95"
        return re.sub(r'^(\D+?)\s+(?=\d)', r'\1', label)
    symbol = (event.currency or '£').strip() or '£'
    return f'{symbol}{Decimal(event.price_start_from):.2f}'


def _event_ref(event) -> dict:
    from cms.pages.catalogs.homepage import _event_title
    from cms.pages.event_slug import event_page_slug, event_public_href

    return {'title': _event_title(event), 'href': event_public_href(event, event_page_slug(event))}


def _cheapest(qs) -> dict | None:
    from cms.event_lifecycle import public_state

    for event in qs.filter(price_start_from__gt=0).order_by('price_start_from', 'lifecycle_start')[:PRICE_CANDIDATES]:
        if public_state(event)['can_purchase']:
            return {**_event_ref(event), 'label': _price_label(event), 'amount': str(event.price_start_from)}
    return None


def _next_match(qs) -> dict | None:
    event = qs.exclude(lifecycle_start__isnull=True).order_by('lifecycle_start', 'event_id').first()
    local = _local_start(event) if event else None
    if not local:
        return None
    return {**_event_ref(event), 'date': local.date().isoformat(), 'time': local.strftime('%H:%M')}


def _catalog_season_span(page: SitePage, last_upcoming) -> tuple[date | None, date | None]:
    """First and last fixture of the current season: the catalogue's fixtures up to a year
    before the last upcoming one (older rows belong to earlier seasons)."""
    from api.models import Event
    from cms.catalog.event_filters import tournament_events_filter_q

    extra = page.extra or {}
    catalog_id = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
    if not catalog_id or not last_upcoming:
        return None, None
    span = (
        (_team_events(page) if (page.extra or {}).get('entity_kind') == 'team' else Event.objects.filter(tournament_events_filter_q([catalog_id])))
        .filter(match_date__gte=last_upcoming - timedelta(days=365))
        .aggregate(first=Min('match_date'), last=Max('match_date'))
    )
    first, last = span['first'], span['last']
    return (first.date() if first else None), (last.date() if last else None)


def _season_total(page: SitePage, extra: dict) -> int | None:
    try:
        saved = int(extra.get('season_fixtures') or 0)
    except (TypeError, ValueError):
        saved = 0
    if saved > 0:
        return saved
    if (page.extra or {}).get('entity_kind') == 'team':
        return None
    from api.models import Tournament

    catalog_id = str((page.extra or {}).get('catalog_id') or (page.extra or {}).get('entity_id') or '').strip()
    total = Tournament.objects.filter(tournament_id=catalog_id).values_list('total_match', flat=True).first() if catalog_id else None
    return total if total and total > 0 else None


def _season_years(starts_on: date | None, ends_on: date | None) -> str:
    """"2026/27" for a season across two years, "2026" within one."""
    if not (starts_on and ends_on):
        return ''
    if starts_on.year == ends_on.year:
        return str(starts_on.year)
    return f'{starts_on.year}/{str(ends_on.year)[-2:]}'


def _team_events(page):
    from cms.dynamic_pricing import _scope_events
    return _scope_events(page)


def build_tournament_banner(page: SitePage, section: PageSection, *, locale: str = 'en') -> dict:
    from cms.editions import page_edition
    from cms.event_lifecycle import upcoming_events
    from cms.pages.catalogs.tournament_entity import _tournament_events_qs

    extra = section.extra or {}
    edition = page_edition(page)
    if (page.extra or {}).get('entity_kind') == 'team':
        qs = upcoming_events(_team_events(page)).select_related('category', 'tournament', 'performer_a', 'performer_b')
    else:
        qs = upcoming_events(_tournament_events_qs(page))
    on_sale = qs.count()
    next_match = _next_match(qs) if on_sale else None
    last = qs.aggregate(last=Max('lifecycle_start'))['last'] if on_sale else None

    starts_on = _parse_date(extra.get('season_starts_on'))
    ends_on = _parse_date(extra.get('season_ends_on'))
    if edition and not (starts_on and ends_on):
        starts_on, ends_on = starts_on or edition.starts_on, ends_on or edition.ends_on
    if not (starts_on and ends_on):
        first_fixture, last_fixture = _catalog_season_span(page, last)
        starts_on, ends_on = starts_on or first_fixture, ends_on or last_fixture

    season_label = str(extra.get('season_label') or '').strip()
    if not season_label and edition:
        season_label = (edition.name_ar if locale == 'ar' else edition.name) or ''
    note = str(extra.get('season_note') or '').strip()
    if not note and edition:
        note = (edition.stage_ar if locale == 'ar' else edition.stage) or ''

    now = timezone.now()
    return {
        'show_stats': extra.get('banner_show_stats') is not False,
        'show_search': extra.get('show_search') is True,
        'style': banner_style(extra),
        'color': banner_color(extra),
        'season_label': season_label,
        'trust_badges': banner_trust_badges(extra, locale),
        'on_sale_count': on_sale,
        'season_total': _season_total(page, extra),
        'from_price': _cheapest(qs) if on_sale else None,
        'next_match': next_match,
        'season': {
            'starts_on': starts_on.isoformat() if starts_on else None,
            'ends_on': ends_on.isoformat() if ends_on else None,
            'years': _season_years(starts_on, ends_on),
            'note': note,
            'matches_next_7_days': qs.filter(lifecycle_start__gte=now, lifecycle_start__lt=now + timedelta(days=7)).count() if on_sale else 0,
        },
    }
