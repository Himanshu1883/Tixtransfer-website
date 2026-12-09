"""Tournament hub (Premier League 3.1 layout): reviewed copy plus live catalogue data.

Reviewed copy and presentation settings are stored on the page (``page.extra['tournament_hub']``,
seeded by ``seed_tournament_hub``). Everything that changes with the market is computed here
per request, from one read of the catalogue and inventory snapshots, so the hero, fixtures,
price table, league table, cheapest list and FAQ answers can never disagree with each other:

* prices only come from successful, fee-inclusive inventory snapshots (never the catalogue's
  ``price_start_from``), and minima are never mixed across currencies;
* dates, "tomorrow / in N days", season progress, the next UK clock change and Gulf kick-off
  times are computed from the request time, not typed in;
* standings come from ``cms.league_standings`` (shared cache, stale-safe).
"""
from __future__ import annotations

import re
from datetime import date, datetime, time as dt_time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.cache import cache
from django.utils import timezone
from django.utils.text import slugify

from cms.inventory_snapshots import money

HUB_KEY = 'tournament_hub'
TYPES = ('all', 'standard', 'hospitality')
SORTS = ('date', 'price')
MAX_EVENTS = 500
MAX_PER_PAGE = 100
CACHE_SECONDS = 60
SYMBOLS = {'GBP': '£', 'EUR': '€', 'USD': '$'}
TOKENS = ('lowest_price', 'lowest_match', 'vip_fixture_count', 'vip_lowest_price', 'on_sale_count',
          'season_start', 'season_end')
_TOKEN = re.compile(r'\{(\w+)\}')
_CLOCK = re.compile(r'(?:[01]?[0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9])?')

LABELS = {
    'en': {'today': 'Today', 'tomorrow': 'Tomorrow', 'in_days': 'In {n} days', 'tbc': 'TBC',
           'kickoff_tbc': 'Kick-off to be confirmed', 'trending': 'Trending', 'standard': 'Standard seats',
           'hospitality': 'Hospitality', 'all': 'All tickets', 'tickets_left': '{n} tickets left',
           'notify': 'Notify me', 'request': 'Request tickets', 'view': 'View tickets', 'no_listings': 'No listings yet',
           'home_tbl': 'Next home date to be listed', 'away_tbl': 'Next away date to be listed', 'to_be_listed': 'Date to be listed',
           'lowest_first': 'Lowest price first', 'match': 'match', 'matches': 'matches', 'on_sale': 'on sale',
           'next_day': 'next day', 'matchweek': 'Matchweek {n} this weekend', 'today_marker': 'Today, {d}',
           'soonest': 'Soonest', 'lowest_price': 'Lowest price', 'vs': 'vs', 'at': 'at'},
    'ar': {'today': 'اليوم', 'tomorrow': 'غداً', 'in_days': 'بعد {n} أيام', 'tbc': 'يُحدد لاحقاً',
           'kickoff_tbc': 'موعد الانطلاق لم يُؤكد بعد', 'trending': 'رائج', 'standard': 'مقاعد عادية',
           'hospitality': 'الضيافة', 'all': 'كل التذاكر', 'tickets_left': 'متبقي {n} تذاكر',
           'notify': 'أبلغني', 'request': 'اطلب التذاكر', 'view': 'عرض التذاكر', 'no_listings': 'لا توجد عروض بعد',
           'home_tbl': 'سيُعلن موعد المباراة على أرضه', 'away_tbl': 'سيُعلن موعد المباراة خارج أرضه', 'to_be_listed': 'سيُعلن الموعد',
           'lowest_first': 'الأقل سعراً أولاً', 'match': 'مباراة', 'matches': 'مباريات', 'on_sale': 'متاحة للبيع',
           'next_day': 'اليوم التالي', 'matchweek': 'الجولة {n} هذا الأسبوع', 'today_marker': 'اليوم، {d}',
           'soonest': 'الأقرب', 'lowest_price': 'الأقل سعراً', 'vs': 'ضد', 'at': 'في'},
}


class HubParams:
    """Validated fixture controls; unknown values fall back to defaults rather than erroring."""

    def __init__(self, query=None, *, per_page_default=20):
        query = query or {}
        get = lambda key, default='': str(query.get(key, default) or default).strip().lower()
        self.type = get('type', 'all') if get('type', 'all') in TYPES else 'all'
        self.sort = get('sort', 'date') if get('sort', 'date') in SORTS else 'date'
        self.available = get('available', '1') not in ('0', 'false', 'no')
        self.together = get('together') in ('1', 'true', 'yes')
        self.club = slugify(get('club'))
        month = get('month')
        self.month = month if re.fullmatch(r'20\d{2}-(0[1-9]|1[0-2])', month) else ''
        self.max_price = money(get('max_price')) if get('max_price') else None
        self.page = _int(get('page'), 1, 1, 10_000)
        self.per_page = _int(get('per_page'), per_page_default, 1, MAX_PER_PAGE)

    def key(self):
        return (self.type, self.sort, self.available, self.together, self.club, self.month,
                str(self.max_price or ''), self.page, self.per_page)

    def as_dict(self):
        return {'type': self.type, 'sort': self.sort, 'available': self.available, 'together': self.together,
                'club': self.club, 'month': self.month, 'max_price': str(self.max_price) if self.max_price else '',
                'page': self.page, 'per_page': self.per_page}


def _int(value, default, low, high):
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if low <= parsed <= high else default


def hub_config(page):
    config = (page.extra or {}).get(HUB_KEY) if page else None
    return config if isinstance(config, dict) else {}


def has_hub(page):
    config = hub_config(page)
    return bool(config) and config.get('enabled', True) is not False


# ---------------------------------------------------------------- formatting

def format_money(amount, currency):
    if amount is None:
        return ''
    symbol = SYMBOLS.get(currency, f'{currency} ')
    return f'{symbol}{Decimal(amount):,.2f}'


def _price(amount, currency):
    return {'amount': str(amount), 'currency': currency, 'text': format_money(amount, currency)} if amount is not None else None


def _long_date(day):
    return f'{day:%A} {day.day} {day:%B %Y}'


def _day_label(day):
    return f'{day:%A} {day.day} {day:%B}'


def _short_date(day):
    return f'{day:%a} {day.day} {day:%b}'


def _fill(text, season):
    return str(text or '').replace('{season}', season)


def _zone(name, fallback='Europe/London'):
    for candidate in (name, fallback):
        try:
            return ZoneInfo(candidate) if candidate else None
        except (ZoneInfoNotFoundError, ValueError):
            continue
    return ZoneInfo('UTC')


def _iso_date(value):
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- clubs

def _norm(name):
    text = str(name or '').lower().replace('&', ' and ').replace('’', "'")
    text = re.sub(r"\b(a?fc|the)\b", ' ', text)
    return ' '.join(re.sub(r"[^a-z0-9']+", ' ', text).split())


class ClubIndex:
    """Resolves catalogue team names/IDs to the reviewed club registry."""

    def __init__(self, clubs):
        self.clubs = [dict(club) for club in clubs if isinstance(club, dict) and club.get('name')]
        self.by_name, self.by_id, self.by_feed = {}, {}, {}
        for club in self.clubs:
            for name in [club['name'], club.get('short', '')] + list(club.get('aliases') or []):
                if _norm(name):
                    self.by_name.setdefault(_norm(name), club)
            for identifier in club.get('catalog_ids') or []:
                self.by_id[str(identifier)] = club
            if club.get('standings_id'):
                self.by_feed[str(club['standings_id'])] = club

    def find(self, name='', identifier=''):
        if identifier and str(identifier) in self.by_id:
            return self.by_id[str(identifier)]
        return self.by_name.get(_norm(name))

    def attach_crests(self, events):
        """Crest priority: editor-set crest, catalogue performer image, event team image."""
        from api.models import Performer
        names = {name for club in self.clubs for name in [club['name']] + list(club.get('aliases') or [])}
        performers = {}
        for row in Performer.objects.filter(name__in=names).exclude(image='').only('name', 'image', 'performer_id'):
            performers.setdefault(_norm(row.name), row.image)
        seen = {}
        for event in events:
            for name, ident, image in ((event._hub_home, event.team_id_a, event.team_image_a),
                                       (event._hub_away, event.team_id_b, event.team_image_b)):
                club = self.find(name, ident)
                if club and image:
                    seen.setdefault(club['name'], image)
        for club in self.clubs:
            if not club.get('crest'):
                club['crest'] = performers.get(_norm(club['name'])) or seen.get(club['name'], '')
                if not club['crest']:
                    club['crest'] = next((performers[_norm(a)] for a in club.get('aliases') or [] if _norm(a) in performers), '')

    def card(self, club, fallback_name=''):
        if not club:
            return {'name': fallback_name, 'short': fallback_name, 'crest': '', 'href': '', 'colour': ''}
        return {'name': club['name'], 'short': club.get('short') or club['name'], 'crest': club.get('crest', ''),
                'href': club.get('href', ''), 'colour': club.get('colour', '')}


# ---------------------------------------------------------------- events

def _sides(event):
    home, away = (event.team_name_a or '').strip(), (event.team_name_b or '').strip()
    if (not home or not away) and ' vs ' in (event.match_name or ''):
        parts = event.match_name.split(' vs ', 1)
        home, away = home or parts[0].strip(), away or parts[1].strip()
    return home, away


def _event_prices(event, currency):
    """(standard minimum, hospitality minimum, counts) from the event's latest snapshot."""
    summary = getattr(event, '_cms_price_summary', {}) or {}
    state = summary.get('state', 'unknown')
    prices = (summary.get('currencies') or {}).get(currency, {}) if state in ('live', 'stale') else {}
    if prices.get('fees_included') is not True:
        prices = {}
    vip = money(prices.get('vip_minimum'))
    if 'standard_minimum' in prices:
        standard = money(prices.get('standard_minimum'))
    else:
        # Snapshots captured before the standard minimum was stored: the overall minimum is only a
        # safe standard price when no hospitality was listed.
        standard = money(prices.get('minimum_price')) if vip is None else None
    return {
        'state': state, 'standard': standard, 'hospitality': vip,
        'ticket_count': int(prices.get('ticket_count') or 0),
        'hospitality_count': int(prices.get('vip_ticket_count') or 0),
        'captured_at': summary.get('captured_at') if prices else None,
    }


def _load_events(page, currency, now):
    from cms.dynamic_pricing import _attach_prices
    from cms.event_lifecycle import effective_start, upcoming_events
    from cms.pages.catalogs.tournament_entity import _tournament_events_qs
    events = _attach_prices(list(upcoming_events(_tournament_events_qs(page, now=now), now=now).order_by('lifecycle_start', 'event_id')[:MAX_EVENTS]), now=now)
    for event in events:
        event._hub_home, event._hub_away = _sides(event)
        event._hub_start = effective_start(event)
        event._hub_prices = _event_prices(event, (event.currency or currency or 'GBP').strip().upper())
        event._hub_currency = (event.currency or currency or 'GBP').strip().upper()
    return [e for e in events if e._hub_start is None or e._hub_start >= now - timedelta(hours=3)]


def _event_href(event):
    from cms.pages.event_slug import event_public_href, event_page_slug
    return event_public_href(event, event_page_slug(event))


class _Context:
    def __init__(self, page, config, locale, now):
        self.page, self.config, self.locale, self.now = page, config, locale, now
        self.labels = LABELS['ar' if locale == 'ar' else 'en']
        self.currency = str(config.get('currency') or 'GBP').upper()
        self.tz = _zone(config.get('timezone'))
        self.today = now.astimezone(self.tz).date()
        season = config.get('season') or {}
        self.season = season
        self.season_label = str(season.get('label') or '')
        self.clubs = ClubIndex(config.get('clubs') or [])
        self.low_stock = _int(config.get('low_stock_threshold'), 10, 1, 1000)
        self.trending = {frozenset((_norm(a), _norm(b))) for a, b in (config.get('trending') or []) if a and b}

    def relative(self, day):
        days = (day - self.today).days
        if days <= 0:
            return self.labels['today']
        if days == 1:
            return self.labels['tomorrow']
        return self.labels['in_days'].format(n=days)


def _fixture_row(event, ctx):
    labels = ctx.labels
    start = event._hub_start
    local = start.astimezone(ctx.tz) if start else None
    time_known = bool(local and _CLOCK.fullmatch(event.match_time or ''))
    home_club = ctx.clubs.find(event._hub_home, event.team_id_a)
    away_club = ctx.clubs.find(event._hub_away, event.team_id_b)
    home = ctx.clubs.card(home_club, event._hub_home)
    away = ctx.clubs.card(away_club, event._hub_away)
    home['crest'] = home['crest'] or event.team_image_a or ''
    away['crest'] = away['crest'] or event.team_image_b or ''
    prices = event._hub_prices
    currency = event._hub_currency
    standard, vip = prices['standard'], prices['hospitality']
    cheapest = min([p for p in (standard, vip) if p is not None], default=None)
    trending = frozenset((_norm(event._hub_home), _norm(event._hub_away))) in ctx.trending
    chips = []
    if trending:
        chips.append({'key': 'trending', 'label': labels['trending'], 'available': True})
    chips.append({'key': 'standard', 'label': labels['standard'], 'available': standard is not None})
    chips.append({'key': 'hospitality', 'label': labels['hospitality'], 'available': vip is not None})
    if not time_known:
        chips.append({'key': 'tbc', 'label': labels['kickoff_tbc'], 'available': False})
    count = prices['ticket_count']
    venue = event.stadium_name or (event.venue.name if getattr(event, 'venue', None) else '')
    return {
        'id': str(event.pk), 'href': _event_href(event), 'match': f"{home['short']} vs {away['short']}",
        'home': home, 'away': away, 'venue': ', '.join(p for p in (venue, event.city_name) if p),
        'start': start.isoformat() if start else None, 'date': local.date().isoformat() if local else None,
        'date_label': _short_date(local) if local else '', 'day_label': _day_label(local) if local else '',
        'time': local.strftime('%H:%M') if time_known else None, 'time_tbc': not time_known,
        'relative': ctx.relative(local.date()) if local else '', 'status': prices['state'],
        'currency': currency, 'trending': trending, 'chips': chips,
        'prices': {'all': _price(cheapest, currency), 'standard': _price(standard, currency),
                   'hospitality': _price(vip, currency)},
        'ticket_count': count or None, 'hospitality_count': prices['hospitality_count'] or None,
        'low_stock': 0 < count < ctx.low_stock,
        'low_stock_text': labels['tickets_left'].format(n=count) if 0 < count < ctx.low_stock else '',
        '_home_club': home_club, '_away_club': away_club, '_captured_at': prices['captured_at'],
    }


def _public(row):
    return {k: v for k, v in row.items() if not k.startswith('_')}


# ---------------------------------------------------------------- blocks

def _fixtures_block(rows, ctx, params):
    labels = ctx.labels
    def price_of(row):
        value = row['prices'][params.type]
        return Decimal(value['amount']) if value else None

    def in_scope(row):
        if params.type != 'all' and price_of(row) is None:
            return False  # a type filter only lists fixtures with that ticket type on sale
        if params.club and params.club not in {slugify(row['home']['name']), slugify(row['away']['name'])}:
            return False
        if params.month and not (row['date'] or '').startswith(params.month):
            return False
        if params.max_price is not None and (price_of(row) is None or price_of(row) > params.max_price):
            return False
        return True

    scoped = [row for row in rows if in_scope(row)]
    on_sale = [row for row in scoped if price_of(row) is not None]
    shown = on_sale if params.available else scoped
    if params.sort == 'price':
        shown = sorted(shown, key=lambda r: (price_of(r) is None, price_of(r) or 0, r['start'] or ''))
    start = (params.page - 1) * params.per_page
    page_rows = shown[start:start + params.per_page]
    groups = []
    if params.sort == 'price':
        if page_rows:
            groups.append({'key': 'price', 'label': labels['lowest_first'],
                           'count': f"{sum(price_of(r) is not None for r in page_rows)} {labels['on_sale']}",
                           'rows': page_rows})
    else:
        for row in page_rows:
            if not groups or groups[-1]['key'] != row['date']:
                groups.append({'key': row['date'], 'label': row['day_label'], 'rows': []})
            groups[-1]['rows'].append(row)
        for group in groups:
            n, sold = len(group['rows']), sum(price_of(r) is not None for r in group['rows'])
            group['count'] = f"{n} {labels['match'] if n == 1 else labels['matches']} · {sold} {labels['on_sale']}"
    for group in groups:
        group['rows'] = [dict(_public(r), price=r['prices'][params.type], on_sale=price_of(r) is not None,
                              cta='view' if price_of(r) is not None else 'request') for r in group['rows']]
    hidden = len(scoped) - len(on_sale) if params.available else 0
    active = []
    if params.type != 'all':
        active.append({'key': 'type', 'label': labels[params.type]})
    if params.together:
        active.append({'key': 'together', 'label': 'Seats together'})
    if params.club:
        active.append({'key': 'club', 'label': params.club.replace('-', ' ').title()})
    if params.month:
        active.append({'key': 'month', 'label': params.month})
    if params.max_price is not None:
        active.append({'key': 'max_price', 'label': f'Up to {format_money(params.max_price, ctx.currency)}'})
    return {
        'filters': params.as_dict(),
        'types': [{'key': key, 'label': labels[key], 'active': key == params.type} for key in TYPES],
        'sort_label': labels['lowest_price'] if params.sort == 'price' else labels['soonest'],
        'active_filters': active,
        # Seat adjacency is a listing attribute; the event page applies it when this flag is passed on.
        'listing_filters': {'together': params.together},
        'available_count': len(on_sale), 'total': len(scoped), 'shown': len(page_rows),
        'hidden_request_count': hidden, 'page': params.page, 'per_page': params.per_page,
        'has_more': start + params.per_page < len(shown),
        'next_page': params.page + 1 if start + params.per_page < len(shown) else None,
        'groups': groups,
    }


def _lowest(rows, ctx, key='standard'):
    """Lowest price in the hub currency; other currencies are never compared."""
    priced = [r for r in rows if r['prices'][key] and r['currency'] == ctx.currency]
    return min(priced, key=lambda r: (Decimal(r['prices'][key]['amount']), r['start'] or '')) if priced else None


def _next_for(rows, club_name, side):
    key = '_home_club' if side == 'home' else '_away_club'
    return next((r for r in rows if r[key] and r[key]['name'] == club_name), None)


def _match_ref(row, ctx, side):
    if row is None:
        return None
    opponent = row['away'] if side == 'home' else row['home']
    price = row['prices']['standard']
    word = ctx.labels['vs'] if side == 'home' else ctx.labels['at']
    return {'opponent': opponent['short'], 'label': f"{word} {opponent['short']}", 'href': row['href'],
            'date_label': row['date_label'], 'price': price, 'on_sale': price is not None,
            'text': price['text'] if price else ctx.labels['request']}


def _hero(rows, ctx, standings):
    config = ctx.config.get('hero') or {}
    priced = [r for r in rows if r['prices']['all']]
    lowest = _lowest(rows, ctx)
    first = rows[0] if rows else None
    total = _int(ctx.season.get('total_matches'), 0, 0, 10_000)
    start, end = _iso_date(ctx.season.get('start')), _iso_date(ctx.season.get('end'))
    matchweek = _matchweek(ctx, standings)
    stats = [
        {'key': 'on_sale', 'label': 'On sale', 'value': f'{len(priced)} fixtures',
         'note': f'of {total} this season' if total else ''},
        {'key': 'from', 'label': 'Tickets from', 'value': lowest['prices']['standard']['text'] if lowest else '',
         'note': lowest['match'] if lowest else '', 'href': lowest['href'] if lowest else ''},
        {'key': 'next', 'label': 'Next match', 'value': first['date_label'] if first else '',
         'note': f"{first['match']}{', ' + first['time'] if first and first['time'] else ''}" if first else '',
         'href': first['href'] if first else ''},
        {'key': 'season', 'label': 'Season',
         'value': f'{start.day} {start:%b} to {end.day} {end:%b}' if start and end else ctx.season_label,
         'note': ctx.labels['matchweek'].format(n=matchweek) if matchweek else ''},
    ]
    return {
        'heading': config.get('heading', ''), 'intro': config.get('intro', ''), 'chips': list(config.get('chips') or []),
        'badge': {'season': ctx.season_label, 'on_sale': len(priced)},
        'breadcrumbs': [{'label': 'Home', 'href': '/'}, {'label': (ctx.page.extra or {}).get('title') or ctx.page.title, 'href': ''}],
        'stats': [s for s in stats if s['value']],
    }


def _matchweek(ctx, standings):
    rows = (standings or {}).get('rows') or []
    played = max((r.get('played') or 0 for r in rows), default=0)
    total = _int(ctx.season.get('matchweeks'), 38, 1, 100)
    return min(played + 1, total) if rows and played < total else None


def _standings(page):
    from cms.league_standings import configuration, public_payload
    try:
        return public_payload(page, configuration(page))
    except Exception:  # the hub must render without the feed
        return {'enabled': False, 'rows': []}


def _table_block(rows, ctx, standings):
    config = ctx.config.get('table') or {}
    top, bottom = _int(config.get('top_zone'), 4, 0, 20), _int(config.get('relegation_zone'), 3, 0, 20)
    feed_rows = (standings or {}).get('rows') or []
    out = []
    for row in feed_rows:
        club = ctx.clubs.by_feed.get(str(row.get('id'))) or ctx.clubs.find(row.get('name'))
        home = _next_for(rows, club['name'], 'home') if club else None
        price = home['prices']['standard'] if home else None
        position = row.get('position')
        zone = 'top' if position and position <= top else 'relegation' if position and position > len(feed_rows) - bottom else None
        gd = row.get('goalDifference', 0)
        out.append({'position': position, 'club': ctx.clubs.card(club, row.get('name', '')),
                    'played': row.get('played'), 'goal_difference': f'+{gd}' if gd > 0 else str(gd),
                    'points': row.get('points'), 'zone': zone,
                    'next_home': {'href': home['href'] if home else '', 'on_sale': price is not None,
                                  'text': price['text'] if price else ctx.labels['notify']}})
    played = max((r.get('played') or 0 for r in feed_rows), default=0)
    return {
        'heading': _fill(config.get('heading'), ctx.season_label), 'body': config.get('body', ''),
        'available': bool(out), 'stale': bool((standings or {}).get('stale')),
        'after_matchweek': played or None, 'top_zone': top, 'relegation_zone': bottom,
        'halves': [out[:10], out[10:]] if len(out) > 10 else [out], 'rows': out,
    }


def _prices_block(rows, ctx):
    config = ctx.config.get('prices') or {}
    table = []
    for club in ctx.clubs.clubs:
        home, away = _next_for(rows, club['name'], 'home'), _next_for(rows, club['name'], 'away')
        table.append({'club': ctx.clubs.card(club), 'stadium': club.get('stadium', ''), 'stadium_href': club.get('stadium_href', ''),
                      'seating_plan': club.get('seating_plan', ''), 'seating_plan_href': club.get('seating_plan_href', ''),
                      'demand': club.get('demand', ''), 'typical_range': club.get('typical_range', ''),
                      'next_home': _match_ref(home, ctx, 'home') or {'text': ctx.labels['home_tbl'], 'on_sale': False},
                      'next_away': _match_ref(away, ctx, 'away') or {'text': ctx.labels['away_tbl'], 'on_sale': False}})
    return {
        'heading': _fill(config.get('heading'), ctx.season_label), 'lead': config.get('lead', ''), 'body': config.get('body', ''),
        'after': config.get('after', ''), 'columns': ['Club', 'Stadium', 'Demand Level', 'Typical Resale Range', 'Next home match', 'Next away match'],
        'rows': table, 'average': {'heading': config.get('average_heading', ''), 'body': config.get('average_body', ''),
                                   'ranges': list(config.get('ranges') or [])},
        'factors_lead': config.get('factors_lead', ''), 'factors': list(config.get('factors') or []),
    }


def _cheapest(rows, ctx, count):
    priced = sorted([r for r in rows if r['prices']['standard'] and r['currency'] == ctx.currency],
                    key=lambda r: (Decimal(r['prices']['standard']['amount']), r['start'] or ''))
    return [{'match': r['match'], 'home_crest': r['home']['crest'], 'away_crest': r['away']['crest'], 'href': r['href'],
             'when': ', '.join(p for p in (r['date_label'], r['time']) if p) + (f" · {r['venue'].split(',')[0]}" if r['venue'] else ''),
             'price': r['prices']['standard']} for r in priced[:count]]


def _checked_at(rows, ctx):
    stamps = [r['_captured_at'] for r in rows if r['_captured_at']]
    if not stamps:
        return None
    oldest = min(datetime.fromisoformat(s) for s in stamps).astimezone(ctx.tz)
    return {'at': oldest.isoformat(), 'text': f"Prices checked {'today' if oldest.date() == ctx.today else _short_date(oldest)}, {oldest:%H:%M} UK"}


def _hospitality_block(rows, ctx):
    config = ctx.config.get('hospitality') or {}
    vip = [r for r in rows if r['prices']['hospitality'] and r['currency'] == ctx.currency]
    lowest = _lowest(rows, ctx, 'hospitality')
    live = None
    if vip and lowest:
        live = {'fixture_count': len(vip), 'from': lowest['prices']['hospitality'],
                'text': f"On sale for {len(vip)} fixtures, from {lowest['prices']['hospitality']['text']} incl. fees."}
    return {'heading': config.get('heading', ''), 'body': config.get('body', ''), 'live': live,
            'tiers': list(config.get('tiers') or []), 'reasons_lead': config.get('reasons_lead', ''),
            'reasons': list(config.get('reasons') or []), 'note': config.get('note', ''), 'cta': config.get('cta', ''),
            'cta_filter': {'type': 'hospitality'}}


def _home_away_block(rows, ctx):
    config = ctx.config.get('home_away') or {}
    standard = [r for r in rows if r['prices']['standard'] and r['currency'] == ctx.currency]
    lowest = _lowest(rows, ctx)
    week = [r for r in standard if r['date'] and (date.fromisoformat(r['date']) - ctx.today).days <= 7]
    best = sorted(week or standard, key=lambda r: Decimal(r['prices']['standard']['amount']))[:3]
    return {
        'heading': config.get('heading', ''),
        'home': {'heading': config.get('home_heading', ''), 'price_label': 'From',
                 'price': lowest['prices']['standard'] if lowest else None,
                 'count': f'Listed for {len(standard)} fixtures' if standard else '',
                 'list_heading': config.get('home_list_heading', '') if week else 'Best-value home tickets',
                 'list': [{'match': r['match'], 'home_crest': r['home']['crest'], 'away_crest': r['away']['crest'],
                           'href': r['href'], 'price': r['prices']['standard']} for r in best],
                 'cta': config.get('home_cta', ''), 'cta_filter': {'type': 'standard'}},
        'away': {'heading': config.get('away_heading', ''), 'price_label': config.get('away_price_label', ''),
                 'price_text': config.get('away_price', ''), 'count': config.get('away_count', ''),
                 'paragraphs': list(config.get('away_paragraphs') or []), 'cta': config.get('away_cta', ''),
                 'cta_href': config.get('away_cta_href', '')},
    }


def _standout_block(rows, ctx):
    config = ctx.config.get('standout') or {}
    cards = []
    for pair in config.get('pairings') or []:
        home_club, away_club = ctx.clubs.find(pair.get('home')), ctx.clubs.find(pair.get('away'))
        wanted = frozenset((_norm(pair.get('home')), _norm(pair.get('away'))))
        event = next((r for r in rows if frozenset((_norm(r['home']['name']), _norm(r['away']['name']))) == wanted), None)
        home = ctx.clubs.card(home_club, pair.get('home', ''))
        away = ctx.clubs.card(away_club, pair.get('away', ''))
        if event:  # the next meeting may be the reverse fixture
            home, away = event['home'], event['away']
        price = event['prices']['all'] if event else None
        cards.append({'tag': pair.get('tag', ''), 'match': f"{home['name']} vs {away['name']}", 'home': home, 'away': away,
                      'href': event['href'] if event else '', 'when': ', '.join(p for p in (event['date_label'], event['time']) if p) if event else ctx.labels['to_be_listed'],
                      'price': price, 'price_text': f"From {price['text']}" if price else ctx.labels['notify'],
                      'cta': 'view' if price else 'notify'})
    return {'heading': _fill(config.get('heading'), ctx.season_label), 'cards': cards,
            'paragraphs': list(config.get('paragraphs') or []),
            'tv_note': {'lead': config.get('tv_lead', ''), 'body': config.get('tv_body', '')}}


def _next_clock_change(zone, today):
    def offset(day):
        return datetime.combine(day, dt_time(12), zone).utcoffset()
    current = offset(today)
    for step in range(1, 370):
        day = today + timedelta(days=step)
        if offset(day) != current:
            return day, offset(day) > current
    return None, None


def _international_block(rows, ctx):
    config = ctx.config.get('international') or {}
    reference = date.fromisoformat(rows[0]['date']) if rows and rows[0]['date'] else ctx.today
    zones = [(z.get('label', ''), _zone(z.get('timezone'), 'UTC')) for z in config.get('zones') or []]
    times = []
    for kickoff in config.get('kickoffs') or []:
        try:
            hour, minute = (int(x) for x in str(kickoff).split(':')[:2])
            uk = datetime.combine(reference, dt_time(hour, minute), ctx.tz)
        except (TypeError, ValueError):
            continue
        cells = []
        for label, zone in zones:
            local = uk.astimezone(zone)
            cells.append({'zone': label, 'time': local.strftime('%H:%M'),
                          'note': ctx.labels['next_day'] if local.date() > uk.date() else ''})
        times.append({'uk': f'{hour:02d}:{minute:02d}', 'zones': cells})
    change, forward = _next_clock_change(ctx.tz, ctx.today)
    def gap(day, zone):
        moment = datetime.combine(day, dt_time(12), ctx.tz)
        return int((moment.astimezone(zone).utcoffset() - moment.utcoffset()).total_seconds() // 3600)
    offsets = [{'zone': label, 'hours_now': gap(ctx.today, zone),
                'hours_after_change': gap(change, zone) if change else None} for label, zone in zones]
    note = ''
    if change:
        parts = ' and '.join(f"{o['hours_after_change']} hours to {o['zone']}" for o in offsets)
        note = f"UK clocks go {'forward' if forward else 'back'} on {change.day} {change:%B}, so from then on the gap is {parts}."
    return {'heading': config.get('heading', ''), 'paragraphs': list(config.get('paragraphs') or []),
            'times_heading': config.get('times_heading', ''), 'reference_date': reference.isoformat(),
            'columns': ['UK'] + [label for label, _ in zones], 'times': times,
            'clock_change': {'date': change.isoformat(), 'direction': 'forward' if forward else 'back'} if change else None,
            'offsets': offsets, 'clock_note': note, 'footnote': config.get('footnote', '')}


def _season_block(ctx, standings):
    config = ctx.config.get('season_guide') or {}
    start, end = _iso_date(ctx.season.get('start')), _iso_date(ctx.season.get('end'))
    span = (end - start).days if start and end and end > start else 0
    def position(day):
        return round(max(0.0, min(1.0, (day - start).days / span)) * 100, 1) if span else 0.0
    progress = position(ctx.today) if span else 0.0
    milestones = []
    for item in config.get('milestones') or []:
        day = _iso_date(item.get('date'))
        if day:
            milestones.append({'date': day.isoformat(), 'label': _short_date(day), 'note': item.get('label', ''),
                               'position': position(day), 'past': day < ctx.today, 'today': False})
    if start and end and start <= ctx.today <= end:
        week = _matchweek(ctx, standings)
        milestones.append({'date': ctx.today.isoformat(), 'label': ctx.labels['today_marker'].format(d=f'{ctx.today.day} {ctx.today:%b}'),
                           'note': ctx.labels['matchweek'].format(n=week) if week else '', 'position': progress,
                           'past': False, 'today': True})
    milestones.sort(key=lambda m: (m['date'], not m['today']))
    winners = list(config.get('winners') or [])
    most = max((_int(w.get('titles'), 0, 0, 100) for w in winners), default=0)
    highlight = config.get('highlight_club', '')
    winners = [{**w, 'crest': ctx.clubs.card(ctx.clubs.find(w.get('club'))).get('crest', ''),
                'share': round(_int(w.get('titles'), 0, 0, 100) / most * 100) if most else 0,
                'highlight': w.get('club') == highlight} for w in winners]
    return {'heading': _fill(config.get('heading'), ctx.season_label), 'lead': config.get('lead', ''),
            'progress': progress, 'status': 'not_started' if start and ctx.today < start else 'finished' if end and ctx.today > end else 'in_progress',
            'timeline': milestones, 'facts': list(config.get('facts') or []),
            'winners_heading': config.get('winners_heading', ''), 'winners_intro': config.get('winners_intro', ''),
            'winners': winners, 'demand_heading': config.get('demand_heading', ''), 'demand': list(config.get('demand') or [])}


def _token_values(rows, ctx, hospitality):
    lowest = _lowest(rows, ctx)
    start, end = _iso_date(ctx.season.get('start')), _iso_date(ctx.season.get('end'))
    live = hospitality.get('live') or {}
    return {
        'lowest_price': lowest['prices']['standard']['text'] if lowest else None,
        'lowest_match': f"{lowest['home']['name']} vs {lowest['away']['name']}" if lowest else None,
        'vip_fixture_count': str(live['fixture_count']) if live else None,
        'vip_lowest_price': live['from']['text'] if live else None,
        'on_sale_count': str(sum(1 for r in rows if r['prices']['all'])) if rows else None,
        'season_start': _long_date(start) if start else None,
        'season_end': _long_date(end) if end else None,
    }


def resolve_answer(template, values, fallback=''):
    """Split an answer into text parts, marking the live ones; use fallback if a token is missing."""
    names = _TOKEN.findall(template or '')
    if any(not values.get(name) for name in names):
        return [{'text': fallback, 'live': False}] if fallback else []
    parts, cursor = [], 0
    for match in _TOKEN.finditer(template):
        if match.start() > cursor:
            parts.append({'text': template[cursor:match.start()], 'live': False})
        parts.append({'text': values[match.group(1)], 'live': True})
        cursor = match.end()
    if cursor < len(template):
        parts.append({'text': template[cursor:], 'live': False})
    return parts


def _faqs_block(rows, ctx, hospitality):
    config = ctx.config.get('faqs') or {}
    values = _token_values(rows, ctx, hospitality)
    items = []
    for item in config.get('items') or []:
        parts = resolve_answer(item.get('answer', ''), values, item.get('fallback', ''))
        if parts:
            items.append({'question': item.get('question', ''), 'parts': parts,
                          'answer': ''.join(p['text'] for p in parts), 'live': any(p['live'] for p in parts)})
    schema = {'@context': 'https://schema.org', '@type': 'FAQPage', 'mainEntity': [
        {'@type': 'Question', 'name': i['question'], 'acceptedAnswer': {'@type': 'Answer', 'text': i['answer']}} for i in items]}
    return {'heading': config.get('heading', ''), 'items': items, 'sources': config.get('sources', ''),
            'schema': schema if items else None}


def _teams_block(ctx):
    config = ctx.config.get('teams') or {}
    rows = []
    for club in ctx.clubs.clubs:
        rows.append({'club': ctx.clubs.card(club), 'label': f"{club['name']} Tickets",
                     'stadium': {'label': f"{club.get('stadium', '')} Tickets", 'href': club.get('stadium_href', '')},
                     'city': {'label': f"{club['city']} Events Tickets", 'href': club['city_href']} if club.get('city_href') else None,
                     'seating_plan': {'label': f"{club.get('stadium', '')} Seating plan", 'href': club.get('seating_plan_href', '')}})
    return {'heading': config.get('heading', ''), 'body': config.get('body', ''),
            'columns': list(config.get('columns') or []), 'rows': rows, 'verified_note': config.get('verified_note', '')}


def _why_block():
    from cms.content.football_browse_copy import (LIVE_WHY_US_CARDS, LIVE_WHY_US_CTA, LIVE_WHY_US_HEADING,
                                               LIVE_WHY_US_INTRO, LIVE_WHY_US_SUBHEADING)
    return {'kicker': LIVE_WHY_US_SUBHEADING, 'heading': LIVE_WHY_US_HEADING, 'body': LIVE_WHY_US_INTRO,
            'cta': {'label': LIVE_WHY_US_CTA, 'href': '/register'},
            'items': [{'heading': title, 'body': body} for title, body in LIVE_WHY_US_CARDS],
            'trust': [{'heading': '150%', 'body': 'Money-back guarantee'},
                      {'heading': 'Verified marketplace', 'body': 'Every order checked'},
                      {'heading': 'Trusted by Football Fans Since 2006', 'body': '20 years serving fans'},
                      {'heading': 'Secure checkout', 'body': 'Encrypted payments'}]}


def _popular_block(ctx):
    config = ctx.config.get('popular_teams') or {}
    teams = []
    for name in config.get('clubs') or []:
        club = ctx.clubs.find(name)
        if club:
            teams.append(ctx.clubs.card(club))
    return {'heading': config.get('heading', ''), 'all_label': config.get('all_label', ''),
            'all_href': config.get('all_href', ''), 'teams': teams}


def _copy(ctx, key, *fields):
    config = ctx.config.get(key) or {}
    return {field: (list(config.get(field)) if isinstance(config.get(field), list) else _fill(config.get(field, ''), ctx.season_label))
            for field in fields}


def _toc(ctx, blocks):
    present = {
        'fixtures': True, 'prices': bool(blocks['prices']['rows']), 'table': blocks['table']['available'],
        'value': bool(blocks['value']['tips']), 'seats': bool(blocks['seats']['zones']), 'hospitality': True,
        'home-away': True, 'delivery': bool(blocks['delivery']['methods']), 'how-to-buy': bool(blocks['how_to_buy']['steps']),
        'reviews': True, 'why': True, 'faq': bool(blocks['faqs']['items']), 'membership': True, 'on-sale': True,
        'sold-out': True, 'standout': bool(blocks['standout']['cards']), 'international': True,
        'teams': bool(blocks['teams']['rows']), 'season': True,
    }
    return [{'href': f'#{anchor}', 'label': label} for anchor, label in ctx.config.get('toc') or []
            if present.get(anchor, True)]


# ---------------------------------------------------------------- entry points

def build_hub(page, *, locale='en', params=None, now=None):
    now = now or timezone.now()
    config = hub_config(page)
    params = params or HubParams(per_page_default=_int(config.get('fixtures_per_page'), 20, 1, MAX_PER_PAGE))
    ctx = _Context(page, config, locale, now)
    events = _load_events(page, ctx.currency, now)
    ctx.clubs.attach_crests(events)
    rows = [_fixture_row(event, ctx) for event in events]
    standings = _standings(page)
    value = _copy(ctx, 'value', 'heading', 'cheapest_heading', 'tips')
    value['cheapest'] = _cheapest(rows, ctx, _int((config.get('value') or {}).get('cheapest_count'), 3, 1, 12))
    value['checked'] = _checked_at(rows, ctx)
    hospitality = _hospitality_block(rows, ctx)
    blocks = {
        'prices': _prices_block(rows, ctx),
        'table': _table_block(rows, ctx, standings),
        'value': value,
        'seats': _copy(ctx, 'seats', 'heading', 'body', 'caption', 'tips', 'zones'),
        'hospitality': hospitality,
        'home_away': _home_away_block(rows, ctx),
        'delivery': _copy(ctx, 'delivery', 'heading', 'body', 'methods', 'matchday'),
        'how_to_buy': _copy(ctx, 'how_to_buy', 'heading', 'body', 'steps'),
        'reviews': _copy(ctx, 'reviews', 'heading', 'kicker', 'provider', 'widget', 'hero_widget'),
        'why': _why_block(),
        'faqs': _faqs_block(rows, ctx, hospitality),
        'membership': _copy(ctx, 'membership', 'heading', 'answer', 'summary', 'not_needed', 'paragraphs'),
        'on_sale': _on_sale_block(ctx),
        'sold_out': _copy(ctx, 'sold_out', 'heading', 'paragraphs', 'waves'),
        'standout': _standout_block(rows, ctx),
        'international': _international_block(rows, ctx),
        'teams': _teams_block(ctx),
        'season': _season_block(ctx, standings),
        'competitions': _copy(ctx, 'competitions', 'heading', 'body', 'links'),
        'newsletter': _copy(ctx, 'newsletter', 'heading', 'body', 'button'),
    }
    return {
        'slug': page.slug, 'locale': locale, 'version': config.get('version'), 'generated_at': now.isoformat(),
        'currency': ctx.currency, 'timezone': str(ctx.tz), 'season': {**ctx.season, 'label': ctx.season_label},
        'theme': dict(config.get('theme') or {}),
        'hero': _hero(rows, ctx, standings),
        'popular_teams': _popular_block(ctx),
        'fixtures': {'heading': f"Upcoming {(page.extra or {}).get('title') or page.title} Matches", **_fixtures_block(rows, ctx, params)},
        **blocks,
        'toc': _toc(ctx, blocks),
        'live': {'fixtures_in_scope': len(rows), 'priced_fixtures': sum(1 for r in rows if r['prices']['all']),
                 'stale_prices': any(r['status'] == 'stale' for r in rows),
                 'standings_available': bool(blocks['table']['available'])},
    }


def _on_sale_block(ctx):
    config = ctx.config.get('on_sale') or {}
    phases = []
    rows = list(config.get('phases') or [])
    for index, phase in enumerate(rows):
        day = _iso_date(phase.get('date'))
        phases.append({'when': f'{day.day} {day:%B %Y}' if day else phase.get('when', ''), 'date': day.isoformat() if day else None,
                       'heading': phase.get('heading', ''), 'body': phase.get('body', ''), 'last': index == len(rows) - 1})
    return {'heading': config.get('heading', ''), 'paragraphs': list(config.get('paragraphs') or []), 'phases': phases}


def hub_payload(page, *, locale='en', query=None):
    """Cached for a minute per page, locale and fixture controls (inventory moves every 15 minutes)."""
    from cms.public_cache import cache_version
    config = hub_config(page)
    params = HubParams(query, per_page_default=_int(config.get('fixtures_per_page'), 20, 1, MAX_PER_PAGE))
    key = f"cms:tournament-hub:v1:{cache_version()}:{page.pk}:{page.updated_at.timestamp()}:{locale}:{'|'.join(map(str, params.key()))}"
    payload = cache.get(key)
    if payload is None:
        payload = build_hub(page, locale=locale, params=params)
        cache.set(key, payload, CACHE_SECONDS)
    return payload
