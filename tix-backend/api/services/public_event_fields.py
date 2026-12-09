"""Keep stock projections out of long-lived public response caches."""
from copy import deepcopy
from django.core.cache import cache
from api.models import Event

VOLATILE = frozenset(('price_start_from', 'price_with_symbol', 'availability',
                      'lifecycle', 'event_status', 'can_purchase'))


def event_rows(payload):
    if isinstance(payload, dict):
        if 'event_id' in payload or payload.get('type') == 'event':
            yield payload
        for value in payload.values():
            yield from event_rows(value)
    elif isinstance(payload, list):
        for value in payload:
            yield from event_rows(value)


def stable_response(response):
    if response.status_code != 200:
        return response
    response.data = deepcopy(response.data)
    for row in event_rows(response.data):
        for field in VOLATILE:
            row.pop(field, None)
    return response


def inventory_with_fallback(ids):
    """DB catalog fallback is a browsing projection, never a supplier reservation."""
    import logging
    from django.db import DatabaseError
    ids = set(ids)
    keys = {pk: f'event:inventory:v1:{pk}' for pk in ids}
    inventory = cache.get_many(keys.values()) if ids else {}
    missing = [pk for pk, key in keys.items() if key not in inventory]
    fallback_keys = {pk: f'event:inventory-db:v1:{pk}' for pk in missing}
    fallback = cache.get_many(fallback_keys.values()) if missing else {}
    query_ids = [pk for pk in missing if fallback_keys[pk] not in fallback]
    if query_ids:
        try:
            rows = list(Event.objects.filter(pk__in=query_ids).values(
                'event_id', 'supplier_tickets_available', 'price_start_from', 'price_with_symbol'))
        except DatabaseError:
            logging.getLogger(__name__).exception('Inventory DB fallback failed')
            rows = []
        values = {fallback_keys[row['event_id']]: {
            'available': row['supplier_tickets_available'],
            'minimum_price': row['price_start_from'], 'price': row['price_with_symbol'],
        } for row in rows}
        cache.set_many(values, timeout=15)
        fallback.update(values)
    for pk in missing:
        value = fallback.get(fallback_keys[pk])
        if value is not None:
            inventory[keys[pk]] = value
    return inventory


def hydrate_response(response, locale='en'):
    if response.status_code != 200:
        return response
    from cms.event_lifecycle import apply_public_state
    response.data = deepcopy(response.data)
    rows = list(event_rows(response.data))
    ids = {str(row.get('event_id', row.get('id'))) for row in rows}
    events = Event.objects.select_related('seo_lifecycle', 'venue').in_bulk(ids)
    # This cache is written by get_event_inventory with a 15s TTL, never SWR.
    inventory = inventory_with_fallback(ids)
    for row in rows:
        pk = str(row.get('event_id', row.get('id')))
        event = events.get(pk)
        if row.get('type') == 'event':
            # Preserve the search contract: prices are catalog strings, read fresh.
            row['price_start_from'] = str(event.price_start_from) if event and event.price_start_from else ''
            row['price_with_symbol'] = event.price_with_symbol if event else ''
        else:
            stock = inventory.get(f'event:inventory:v1:{pk}')
            row.update(price_start_from=stock['minimum_price'] if stock else None,
                       price_with_symbol=stock['price'] if stock else '',
                       availability=('available' if stock['available'] else 'sold_out') if stock and stock['available'] is not None else 'unknown')
            if event:
                row.update(apply_public_state(event, row, locale))
            else:
                from cms.event_lifecycle import public_state
                state = public_state(Event(event_id=pk), locale)
                state.update(status='ended', can_purchase=False, imminent=False)
                row.update(can_purchase=False, event_status='ended', availability='unknown',
                           price_start_from=None, price_with_symbol='', lifecycle=state)
    return response
