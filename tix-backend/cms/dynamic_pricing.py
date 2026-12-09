"""Live catalogue prices in CMS tables.

The admin's text and tables are what the site shows. The catalogue only updates prices:

* A saved table whose rows name an upcoming event shows that event's live "from" price in its
  price column. Matched events without a usable inventory snapshot show no advertised price.
  Unmatched editorial tables remain as saved.
* A dedicated ticket-prices section with no saved table shows the next 10 fixtures with prices.
* Tournament ticket-price tables instead show upcoming tournament fixtures and catalogue
  starting prices. Empty inventory never falls back to scraped prices.
* Per section, the admin can turn this off ("Show exactly as saved").

Nothing here writes to the database; saved rows are kept beside the live ones (``saved_rows``),
so later refreshes always start from what the admin saved.
"""
from copy import deepcopy
from datetime import timezone as datetime_timezone
from html import escape
import re
from types import SimpleNamespace

from django.db.models import Q
from django.utils import timezone

from api.models import Event
from cms.pages.event_slug import event_public_href
from cms.public_cache import memoize_catalog_rows

CONFIG = 'fixture_pricing'
MODE_LIVE = 'dynamic'  # stored values kept from the earlier Dynamic / Manual control
MODE_SAVED = 'manual'
COLUMNS = ['Event', 'Date', 'Venue', 'From price']
FIXTURE_TABLE_SOURCE = 'catalog_fixture_prices'
# Sections whose job is the price list: without a saved table they show the next 10 fixtures.
DEDICATED_TEMPLATES = frozenset({'ticket-prices', 'ticket-prices-by-club'})

_EVENT_HEADER = re.compile(r'\b(event|events|match|matches|fixture|fixtures|game|games)\b', re.I)
_PRICE_HEADER = re.compile(r'\b(price|prices|cost|fee|fees|rate|from)\b|resale range|[£€$]', re.I)
# Money columns that aren't ticket prices (player values, wages) or price words that aren't amounts.
_NOT_PRICE_HEADER = re.compile(r'value|salary|wage|transfer|position|outlook|demand', re.I)
_SYMBOLS = {'GBP': '£', 'EUR': '€', 'USD': '$'}


def section_mode(section):
    return ((section.get('extra') or {}).get(CONFIG) or {}).get('mode', MODE_LIVE)


def is_dedicated_pricing_section(section):
    extra = section.get('extra') or {}
    return (extra.get('template_key') or section.get('key')) in DEDICATED_TEMPLATES


def _tables(extra):
    """The section's saved table blocks (not a generated fixture table)."""
    out = []
    for block in extra.get('blocks') or []:
        if isinstance(block, dict) and block.get('type') == 'table' and block.get('source') != FIXTURE_TABLE_SOURCE:
            out.append(block)
    return out



def _price_table(block):
    rows = block.get('saved_rows') or block.get('rows') or []
    header = block.get('head') or (rows[0] if rows else [])
    return bool(header and _columns(header)[1] is not None)


def _html_price_table(html):
    header = re.search(r'<tr\b[^>]*>(.*?)</tr>', html, re.I | re.S)
    cells = re.findall(r'<t[hd]\b[^>]*>(.*?)</t[hd]>', header[1] if header else '', re.I | re.S)
    return _columns([re.sub(r'<[^>]+>', '', cell) for cell in cells])[1] is not None


def has_ticket_price_table(section):
    extra = section.get('extra') or {}
    if any(_price_table(block) for block in _tables(extra)):return True
    pricing = extra.get('pricing_table')
    if isinstance(pricing, dict) and _columns(pricing.get('columns') or [])[1] is not None:return True
    values = [section.get('body',''), extra.get('body_html','')]
    values += [b.get('html','') for b in extra.get('blocks') or [] if isinstance(b,dict)]
    return any(_html_price_table(table) for value in values for table in re.findall(r'<table\b.*?</table>', str(value), re.I | re.S))

def has_saved_table(section):
    extra = section.get('extra') or {}
    return bool(_tables(extra)) or isinstance(extra.get('pricing_table'), dict)


def is_ticket_pricing_section(section):
    """Sections the price control applies to: any saved table, or a dedicated price section."""
    return has_saved_table(section) or has_ticket_price_table(section) or is_dedicated_pricing_section(section)


def _norm(text):
    text = re.sub(r'\b(v|vs|versus)\b\.?', ' vs ', str(text or '').lower())
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', text).split())


def _columns(header):
    """(event column, price column) for a header row; None when the table has no price column."""
    cells = [str(cell or '') for cell in header]
    event_col = next((i for i, cell in enumerate(cells) if _EVENT_HEADER.search(cell)), 0)
    price_col = next((i for i, cell in enumerate(cells)
                      if i != event_col and _PRICE_HEADER.search(cell) and not _NOT_PRICE_HEADER.search(cell)), None)
    return event_col, price_col


def _attach_prices(events, *, now=None):
    """Read the same successful inventory snapshots as the live modules, in batches."""
    from cms.inventory_snapshots import summaries
    events = list(events)
    by_id = {}
    for offset in range(0, len(events), 100):
        by_id.update(summaries([event.pk for event in events[offset:offset + 100]], now=now))
    for event in events:
        event._cms_price_summary = by_id.get(str(event.pk), {})
    return events


def _amount(event):
    from cms.inventory_snapshots import money
    summary = getattr(event, '_cms_price_summary', {})
    currency = (event.currency or 'GBP').strip().upper()
    priced = summary.get('currencies', {}).get(currency, {})
    return money(priced.get('minimum_price')) if priced.get('fees_included') is True else None


def _live_price(event):
    amount = _amount(event)
    if amount is None:
        return ''
    currency = (event.currency or 'GBP').strip().upper()
    symbol = _SYMBOLS.get(currency, f'{currency} ')
    value = f'{amount:,.0f}' if amount == amount.to_integral_value() else f'{amount:,.2f}'
    return f'From {symbol}{value}'


def _upcoming_events_named(names):
    """Prefer the next occurrence; retain unavailable matches to suppress old offers."""
    from cms.event_lifecycle import public_state, effective_start
    wanted = {_norm(name) for name in names if _norm(name)}
    if not wanted:
        return {}
    match = Q()
    for name in {str(n).strip() for n in names if str(n).strip()}:
        match |= Q(match_name__iexact=name) | Q(match_name__iexact=re.sub(r'\s+v\.?\s+', ' vs ', name))
    events = list(Event.objects.select_related('seo_lifecycle').filter(match))
    # Eligible future occurrences first, then the most recent unavailable occurrence.
    def order(event):
        start = effective_start(event)
        stamp = start.timestamp() if start else 0
        eligible = public_state(event)['can_purchase']
        return (not eligible, stamp if eligible else -stamp, str(event.pk))
    found = {}
    for event in sorted(events, key=order):
        key = _norm(event.match_name)
        if key in wanted and key not in found:
            found[key] = event
    _attach_prices(found.values())
    return found


def _apply_to_rows(header, rows, events):
    """Rows with live prices filled in where the row names an upcoming event that has a price."""
    event_col, price_col = _columns(header)
    if price_col is None:
        return rows, 0
    out, live = [], 0
    for row in rows:
        row = list(row)
        event = events.get(_norm(row[event_col])) if event_col < len(row) else None
        price = _live_price(event) if event else ''
        if event and price_col < len(row):
            row[price_col] = price or 'Price unavailable'
            live += bool(price)
        out.append(row)
    return out, live


def apply_live_prices(section):
    """`section` (a serialized dict) with live prices in its saved tables. Idempotent."""
    out = deepcopy(section)
    extra = out.setdefault('extra', {})
    tables = []
    for block in _tables(extra):
        saved = block.get('saved_rows') or block.get('rows') or []
        if len(saved) > 1:
            tables.append(('block', block, saved[0], saved[1:]))
    pricing = extra.get('pricing_table')
    if isinstance(pricing, dict):
        saved = pricing.get('saved_rows') or pricing.get('rows') or []
        if pricing.get('columns') and saved:
            tables.append(('pricing', pricing, pricing['columns'], saved))
    if not tables:
        return out
    names = [row[_columns(header)[0]] for _, _, header, rows in tables for row in rows
             if row and _columns(header)[0] < len(row)]
    events = _upcoming_events_named(names)
    total = 0
    for kind, table, header, rows in tables:
        live_rows, live = _apply_to_rows(header, rows, events)
        total += live
        if kind == 'block':
            table['saved_rows'] = [list(header), *rows]
            table['rows'] = [list(header), *live_rows]
            if table.get('html'):
                table['html'] = table_html(table)
        else:
            table['saved_rows'] = rows
            table['rows'] = live_rows
        table['live_rows'] = live
    extra[CONFIG] = {**(extra.get(CONFIG) or {}), 'mode': MODE_LIVE, 'live_rows': total}
    return out


def live_row_count(section):
    """How many saved table rows currently show a live price (for the admin editor)."""
    if not has_saved_table(section):
        return 0
    return (apply_live_prices(section).get('extra') or {}).get(CONFIG, {}).get('live_rows', 0)


def _scope_events(page):
    extra = page.extra or {}
    kind = extra.get('entity_kind', '')
    identity = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
    title = str(extra.get('title') or page.title or '').strip()
    qs = Event.objects.all()
    if kind == 'team':
        from cms.catalog.event_counts import team_events_filter
        qs = qs.filter(team_events_filter(identity, title))
        from cms.catalog.event_filters import apply_team_competition_scope
        return apply_team_competition_scope(qs, extra)
    if kind == 'tournament':
        from cms.pages.catalogs.tournament_entity import _tournament_events_qs
        return _tournament_events_qs(page)
    if kind in ('sports_category', 'music_show_category'):
        from cms.pages.catalogs.sports_category import sports_category_events_qs
        return sports_category_events_qs(page)
    if kind in ('artist', 'performer'):
        match = Q(performer_a_id=identity) | Q(performer_b_id=identity) | Q(team_id_a=identity) | Q(team_id_b=identity) if identity else Q(pk__in=[])
        if title:
            match |= Q(team_name_a__iexact=title) | Q(team_name_b__iexact=title)
        return qs.filter(match)
    if kind == 'venue':
        match = Q(venue_id=identity) | Q(stadium_id=identity) if identity else Q(pk__in=[])
        if title:
            match |= Q(stadium_name__iexact=title)
        return qs.filter(match)
    if kind in ('city', 'country'):
        return qs.filter(**{f'{kind}_name__iexact': title}) if title else qs.none()
    if kind == 'event':
        from cms.pages.event_slug import resolve_event
        event = resolve_event(page.slug)
        return qs.filter(pk=event.pk) if event else qs.none()
    nav = extra.get('catalog_nav_slug') or page.slug
    if nav in ('football-tickets', 'football-teams', 'football-tournaments'):
        from cms.catalog.navigation import football_events_filter
        return qs.filter(football_events_filter())
    if nav in ('music-show-tickets', 'music-tickets'):
        from cms.pages.catalogs.homepage import music_events_filter_q
        return qs.filter(music_events_filter_q())
    if nav == 'sports-tickets':
        from cms.catalog.navigation import _sports_subtree_event_filter
        return qs.filter(_sports_subtree_event_filter())
    if page.page_type == 'homepage' or nav in ('events', 'all-events', 'more-tickets'):
        return qs
    # An unrecognised page must not display unrelated fixtures.
    return qs.none()


@memoize_catalog_rows
def _table_for_scope(slug, title, page_type, extra_json):
    import json
    page = SimpleNamespace(slug=slug, title=title, page_type=page_type, extra=json.loads(extra_json))
    from cms.event_lifecycle import upcoming_events,effective_start
    events = upcoming_events(_scope_events(page).prefetch_related(None)).order_by('lifecycle_start', 'event_id')[:10]
    rows, links, fixtures = [], [], []
    for event in _attach_prices(events):
        amount = _amount(event)
        currency = (event.currency or 'GBP').strip()
        symbol = _SYMBOLS.get(currency.upper(), currency)
        price = f'{symbol} {amount:,.2f}' if amount and amount > 0 else 'Request tickets'
        name = event.match_name or ' vs '.join(filter(None, [event.team_name_a, event.team_name_b]))
        href = event_public_href(event)
        start=effective_start(event)
        date = start.astimezone(datetime_timezone.utc).strftime('%d/%m/%Y · %H:%M UTC') if start else ''
        rows.append([name, date, event.stadium_name or 'Venue to be confirmed', price])
        links.append({'label': name, 'href': href})
        fixtures.append({'event_id': event.pk, 'href': href, 'match_date': start.isoformat() if start else None,
                         'price': str(amount) if amount and amount > 0 else None, 'currency': currency,
                         'inventory': event._cms_price_summary})
    block = {'type': 'table', 'rows': [COLUMNS, *rows], 'links': links, 'source': FIXTURE_TABLE_SOURCE}
    block['html'] = table_html(block)
    return block, fixtures


def table_html(block):
    links = {row['label']: row['href'] for row in block.get('links', [])}
    parts = ['<table>']
    for index, row in enumerate(block.get('rows', [])):
        tag = 'th' if index == 0 else 'td'
        parts.append('<tr>')
        for cell in row:
            text = escape(str(cell))
            if index and str(cell) in links:
                text = f'<a href="{escape(links[str(cell)], quote=True)}">{text}</a>'
            parts.append(f'<{tag}>{text}</{tag}>')
        parts.append('</tr>')
    return ''.join(parts) + '</table>'


def dynamic_section(section, page, *, replace_price_tables=False):
    """A dedicated price section without a saved table: the next 10 fixtures with live prices.
    The section's own heading and text are kept; only the fixture table is added."""
    import json
    out = deepcopy(section)
    block, fixtures = _table_for_scope(page.slug, page.title, page.page_type, json.dumps(page.extra or {}, sort_keys=True))
    extra = out.setdefault('extra', {})
    kept = [deepcopy(b) for b in extra.get('blocks') or []
            if isinstance(b, dict) and b.get('source') != FIXTURE_TABLE_SOURCE]
    extra[CONFIG] = {**(extra.get(CONFIG) or {}), 'mode': MODE_LIVE, 'limit': 10, 'price_source': 'inventory_snapshot',
                     'fixtures': fixtures,
                     'scope': {'slug': page.slug, 'title': page.title, 'page_type': page.page_type, 'extra': page.extra or {}}}
    inline_table = False
    if replace_price_tables:
        # Saved DB copy remains untouched; remove only ticket-price tables from the public projection.
        # The rich editor also keeps a plain-text projection of block tables in body.
        # Remove exact table projections only; preserve surrounding editorial paragraphs.
        for saved in kept:
            if saved.get('type') == 'table' and _price_table(saved):
                rows = saved.get('saved_rows') or saved.get('rows') or []
                plain = '\n'.join(' | '.join(str(cell) for cell in row) for row in rows)
                if plain:
                    out['body'] = str(out.get('body') or '').replace(plain, '').strip()
        kept = [b for b in kept if not (b.get('type') == 'table' and _price_table(b))]
        def replace_html(value):
            def replace_table(match):
                nonlocal inline_table
                if not _html_price_table(match[0]):
                    return match[0]
                inline_table = True
                return block['html'] if fixtures else ''
            return re.sub(r'<table\b.*?</table>', replace_table, str(value or ''), flags=re.I | re.S)
        out['body'] = replace_html(out.get('body',''))
        if extra.get('body_html'):extra['body_html'] = replace_html(extra['body_html'])
        for kept_block in kept:
            if kept_block.get('html'):kept_block['html'] = replace_html(kept_block['html'])
        extra[CONFIG]['replace_price_tables'] = True
    extra['blocks'] = kept + ([deepcopy(block)] if fixtures and not inline_table else [])
    extra['pricing_table'] = {'columns': COLUMNS, 'rows': deepcopy(block['rows'][1:]), 'links': deepcopy(block['links']),
                              'source': FIXTURE_TABLE_SOURCE}
    return out


def _is_fixture_table(section):
    pricing = (section.get('extra') or {}).get('pricing_table')
    return isinstance(pricing, dict) and pricing.get('source') == FIXTURE_TABLE_SOURCE


def apply_pricing(section, page, *, saved_table):
    """What a section shows: live prices in its saved tables, or (a dedicated price section with
    no saved table) the next 10 fixtures. "Show exactly as saved" leaves it untouched."""
    if section_mode(section) == MODE_SAVED:
        return section
    if (page.extra or {}).get('entity_kind') == 'tournament' and (has_ticket_price_table(section) or is_dedicated_pricing_section(section)):
        return dynamic_section(section, page, replace_price_tables=True)
    if saved_table:
        return apply_live_prices(section)
    if is_dedicated_pricing_section(section):
        return dynamic_section(section, page)
    return section


def refresh_fixture_tables(payload):
    """Also runs on cached responses, so prices and fixture tables stay current."""
    if not isinstance(payload, dict) or not isinstance(payload.get('sections'), list):
        return payload
    page = SimpleNamespace(slug=payload.get('slug', ''), title=payload.get('title', ''),
                           page_type=payload.get('page_type', ''), extra=payload.get('extra') or {})
    changed = False
    sections = []
    for section in payload['sections']:
        if not isinstance(section, dict) or section_mode(section) == MODE_SAVED:
            sections.append(section)
            continue
        if _is_fixture_table(section):
            scope = (section.get('extra') or {}).get(CONFIG, {}).get('scope') or vars(page)
            sections.append(dynamic_section(section, SimpleNamespace(**scope), replace_price_tables=bool((section.get('extra') or {}).get(CONFIG, {}).get('replace_price_tables'))))
            changed = True
        elif has_saved_table(section) or has_ticket_price_table(section):
            sections.append(apply_pricing(section, page, saved_table=has_saved_table(section)))
            changed = True
        else:
            sections.append(section)
    if not changed:
        return payload
    return {**payload, 'sections': sections}


def describe_live_table(rows):
    """For the admin editor: which rows of a table (header row first) get a live price.

    Same matching as the site (apply_live_prices). Returns the event and price columns and, per
    event-column text that names an upcoming event, its live price ('' when the event has none
    yet, so the saved text stays)."""
    rows = [[re.sub(r'<[^>]+>', '', str(cell or '')).strip() for cell in row] for row in rows if isinstance(row, list)]
    if len(rows) < 2:
        return {'event_col': None, 'price_col': None, 'matches': {}}
    event_col, price_col = _columns(rows[0])
    names = [row[event_col] for row in rows[1:] if event_col < len(row) and row[event_col]]
    events = _upcoming_events_named(names)
    matches = {}
    for name in names:
        event = events.get(_norm(name))
        if event:
            matches[name] = {'price': _live_price(event), 'event': event.match_name,
                             'date': event.match_date.astimezone(datetime_timezone.utc).strftime('%d %b %Y') if event.match_date else '',
                             'href': event_public_href(event)}
    return {'event_col': event_col, 'price_col': price_col, 'matches': matches}


def localize_price_tables(payload, names):
    """Translate refreshed table display cells and rebuild their generated HTML."""
    from cms.i18n import localize_display_label
    for section in payload.get('sections', []) if isinstance(payload, dict) else []:
        if not isinstance(section, dict) or section_mode(section) == MODE_SAVED:
            continue
        extra = section.get('extra') or {}
        if not extra.get(CONFIG):
            continue
        pricing = extra.get('pricing_table')
        old_html = ''
        if isinstance(pricing, dict) and pricing.get('source') == FIXTURE_TABLE_SOURCE:
            old_html = table_html({'rows':[pricing['columns'], *pricing['rows']], 'links':pricing.get('links',[])})
        tables = [b for b in extra.get('blocks',[]) if isinstance(b,dict) and b.get('type')=='table']
        if isinstance(pricing,dict): tables.append(pricing)
        for table in tables:
            for key in ('columns','head'):
                if key in table:table[key]=[localize_display_label(str(v),'ar',names) for v in table[key]]
            table['rows']=[[localize_display_label(str(v),'ar',names) for v in row] for row in table.get('rows',[])]
            for link in table.get('links',[]):link['label']=localize_display_label(link['label'],'ar',names)
            if table.get('html'):table['html']=table_html(table)
        if old_html:
            localized=table_html({'rows':[pricing['columns'], *pricing['rows']], 'links':pricing.get('links',[])})
            for key in ('body',):section[key]=str(section.get(key) or '').replace(old_html,localized)
            if extra.get('body_html'):extra['body_html']=extra['body_html'].replace(old_html,localized)
            for block in extra.get('blocks',[]):
                if isinstance(block,dict) and block.get('html'):block['html']=block['html'].replace(old_html,localized)
    return payload
