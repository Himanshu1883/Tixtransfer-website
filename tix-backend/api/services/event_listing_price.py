"""Live listing price for storefront event cards (SeatsBrokers)."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.cache import cache

from api.models import Event
from api.services.seatsbrokers import SeatsBrokersClient, SeatsBrokersError, as_text, event_price

_LIVE_PRICE_CACHE_TTL = 15
_LIVE_PRICE_CACHE_PREFIX = 'event:card_price:v1:'
_catalog_only_prices: ContextVar[bool] = ContextVar('event_card_prices_catalog_only', default=False)


def event_card_prices_catalog_only_active() -> bool:
    return bool(_catalog_only_prices.get())


@contextmanager
def event_card_prices_catalog_only():
    """Use DB ``price_start_from`` only (no SeatsBrokers) for nav mega trees / admin preview."""
    token = _catalog_only_prices.set(True)
    try:
        yield
    finally:
        _catalog_only_prices.reset(token)


def live_event_prices_enabled() -> bool:
    """Opt-in only. Live SB lookups on CMS cards time out Gunicorn workers."""
    return bool(getattr(settings, 'CMS_LIVE_EVENT_PRICES', False))


def invalidate_event_card_price_cache(event_id: str) -> None:
    eid = (event_id or '').strip()
    if eid and live_event_prices_enabled():
        cache.delete(f'{_LIVE_PRICE_CACHE_PREFIX}{eid}')


def _money(value) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError):
        return Decimal('0')


def _ticket_unit_price(ticket: dict) -> Decimal:
    payable = ticket.get('payable_price') if isinstance(ticket.get('payable_price'), dict) else {}
    if payable.get('amount') is not None:
        return _money(payable.get('amount'))
    return _money(ticket.get('price'))


def _format_price(amount: Decimal, event: Event, *, price_with_symbol: str = '') -> str:
    symbol = (event.currency or '£').strip() or '£'
    pws = (price_with_symbol or event.price_with_symbol or '').strip()
    if pws and amount > 0:
        return pws
    if amount <= 0:
        return f'{symbol} 0.00'
    if pws:
        return pws
    return f'From {symbol}{amount:.2f}'


def _min_price_from_tickets(tickets: list[dict]) -> Decimal:
    prices = [_ticket_unit_price(row) for row in tickets if isinstance(row, dict)]
    positives = [row for row in prices if row > 0]
    if not positives:
        return Decimal('0')
    return min(positives)


def catalog_event_card_price(event: Event) -> str:
    """Read the persisted starting price without contacting the supplier."""
    from cms.event_lifecycle import public_state
    if not public_state(event)['can_purchase'] or not event.price_start_from:
        return ''
    return _format_price(event.price_start_from, event)



def resolve_event_card_price(event: Event, *, use_cache: bool = True) -> str:
    """
    Lowest active listing price for CMS/search cards.
    Falls back to catalog row when the live API is unavailable.
    """
    from cms.event_lifecycle import public_state
    if not public_state(event)['can_purchase']:return ''
    event_id = (event.event_id or '').strip()
    if not event_id:
        return _format_price(Decimal('0'), event)

    if event_card_prices_catalog_only_active() or not live_event_prices_enabled():
        return catalog_event_card_price(event)

    cache_key = f'{_LIVE_PRICE_CACHE_PREFIX}{event_id}'
    if use_cache:
        cached = cache.get(cache_key)
        if isinstance(cached, str):
            return cached

    from api.services.event_inventory import get_event_inventory
    try:
        label = get_event_inventory(event_id)['price']
    except (SeatsBrokersError, OSError, TimeoutError):
        return ''

    cache.set(cache_key, label, _LIVE_PRICE_CACHE_TTL)
    return label


def refresh_event_prices_in_payload(payload: dict) -> dict:
    """Update featured-event card prices (including cached homepage payloads)."""
    import copy

    from cms.catalog.curation import item_entity_ref

    if not live_event_prices_enabled():
        return payload

    out = copy.deepcopy(payload)
    sections = out.get('sections')
    if not isinstance(sections, list):
        return out

    event_ids: list[str] = []

    def _collect_items(items: list) -> None:
        for item in items:
            if not isinstance(item, dict):
                continue
            ref = item_entity_ref(item)
            if ref and ref[0] == 'event':
                event_ids.append(ref[1])
            extra = item.get('extra') or {}
            if extra.get('entity_type') == 'event' and extra.get('entity_id'):
                event_ids.append(str(extra['entity_id']))

    for section in sections:
        if section.get('key') != 'featured-events':
            continue
        items = section.get('items')
        if isinstance(items, list):
            _collect_items(items)
        extra = section.get('extra') or {}
        grouped = extra.get('items_by_tab')
        if isinstance(grouped, dict):
            for rows in grouped.values():
                if isinstance(rows, list):
                    _collect_items(rows)

    if not event_ids:
        return out

    events = {row.event_id: row for row in Event.objects.filter(event_id__in=set(event_ids))}

    def _patch_items(items: list) -> None:
        for item in items:
            if not isinstance(item, dict):
                continue
            ref = item_entity_ref(item)
            eid = ref[1] if ref and ref[0] == 'event' else str((item.get('extra') or {}).get('entity_id') or '')
            event = events.get(eid)
            if event is None:
                continue
            price = resolve_event_card_price(event)
            extra = dict(item.get('extra') or {})
            extra['price'] = price
            item['extra'] = extra

    for section in sections:
        if section.get('key') != 'featured-events':
            continue
        items = section.get('items')
        if isinstance(items, list):
            _patch_items(items)
        extra = dict(section.get('extra') or {})
        grouped = extra.get('items_by_tab')
        if isinstance(grouped, dict):
            for tab, rows in grouped.items():
                if isinstance(rows, list):
                    _patch_items(rows)
            extra['items_by_tab'] = grouped
            section['extra'] = extra

    return out
