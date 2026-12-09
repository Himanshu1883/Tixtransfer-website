"""Short-lived shared inventory for cards and event ticket pages.

Event ticket pages use the live listing (`get_event_inventory`, cached 15 s). Event cards only need
"from £x" or "Request Ticket", and one SeatsBrokers check takes 2-9 s, so a card shows the last
known result (`get_inventory_summaries`): fresh for SUMMARY_FRESH_SECONDS, then still shown while
one background check refreshes it, and kept for SUMMARY_KEEP_SECONDS. CMS payloads carry the same
last-known prices (refresh_payload_inventory), so most cards arrive with their price already.
"""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout, wait as wait_futures
from decimal import Decimal, InvalidOperation
from requests.exceptions import RequestException
from django.conf import settings
from django.core.cache import cache
from django.db import connections
from api.models import Event
from api.services.seatsbrokers import SeatsBrokersClient, SeatsBrokersError

TTL = 15
DISPLAY_TTL = 600
# Browsing must release HTTP threads quickly while the background check continues.
# A cold page gets the existing retryable loading response instead of occupying a thread for 10 s.
DISPLAY_WAIT_SECONDS = 0.25
# SeatsBrokers budget for a check a customer waits on (checkout, the non-display view) and for
# background checks. A ~300-listing event takes ~14 s on the live API (7 pages of 50, 3-6 s each),
# so only a background check can load it; the event page waits for it and then retries.
REQUEST_BUDGET_SECONDS = 10
BACKGROUND_BUDGET_SECONDS = int(getattr(settings, 'EVENT_INVENTORY_BACKGROUND_BUDGET', 45))
FAILURE_COOLDOWN_SECONDS = 90
SUPPLIER_FAILURE_WINDOW = 60
SUPPLIER_FAILURE_THRESHOLD = 3
_SUPPLIER_FAILURES = 'event:inventory:v1:supplier-failures'
_SUPPLIER_PAUSED = 'event:inventory:v1:supplier-paused'


def _checks_paused(event_id):
    return bool(cache.get(_SUPPLIER_PAUSED) or
                cache.get(f'event:inventory:v1:{event_id}:failure'))


def _record_supplier_failure(exc):
    # Count transport failures only, not rejected events or local database errors.
    if not isinstance(exc.__cause__ or exc, (RequestException, OSError, TimeoutError)):
        return
    if cache.add(_SUPPLIER_FAILURES, 1, SUPPLIER_FAILURE_WINDOW):
        count = 1
    else:
        try:
            count = cache.incr(_SUPPLIER_FAILURES)
        except ValueError:  # the counting window expired between add and incr
            cache.add(_SUPPLIER_FAILURES, 1, SUPPLIER_FAILURE_WINDOW)
            count = 1
    if count >= SUPPLIER_FAILURE_THRESHOLD:
        if cache.add(_SUPPLIER_PAUSED, True, FAILURE_COOLDOWN_SECONDS):
            logging.getLogger(__name__).warning(
                'Supplier inventory checks paused for %s seconds after repeated transport failures',
                FAILURE_COOLDOWN_SECONDS)


class InventoryRefreshing(SeatsBrokersError):
    """A check is still running: the caller should ask again in a few seconds."""

def active_tickets(rows):
    result = []
    for row in rows:
        try:
            price = Decimal(str(row.get('price', 0)))
            quantity = int(row.get('quantity', 0))
        except (ValueError, TypeError, InvalidOperation):
            continue
        if quantity > 0 and price.is_finite() and price > 0:
            result.append(row)
    return result

def _inventory_payload(supplier_rows, customer_rows, complete):
    """The listing payload from visible supplier rows plus our customers' rows."""
    rows = supplier_rows + active_tickets(customer_rows or [])
    cheapest = min(rows, key=lambda row: Decimal(str(row['price']))) if rows else None
    amount = str(cheapest['price']) if cheapest else '0.00'
    currency = str((cheapest or {}).get('currency_code') or '')
    label = str((cheapest or {}).get('price_with_symbol') or '')
    if cheapest and not label:
        label = f'{currency} {amount}'.strip()
    return {'tickets': rows, 'customer_listings_included': complete, 'available': bool(rows),
            'minimum_price': amount, 'price': label if rows else '0.00', 'currency': currency,
            'refresh_after': TTL}


def get_display_inventory(event_id):
    """The browsing (event page) listing. After the 15 s live cache expires, the last successful
    SeatsBrokers rows (kept DISPLAY_TTL) are shown with *live* customer listings, so seller holds,
    sales and withdrawals still apply at once, while one background check refreshes the supplier
    rows. A visitor no longer waits 2-9 s for SeatsBrokers, and a request arriving mid-refresh no
    longer gets a 503 (which made the storefront sleep 3 s and retry). Checkout keeps using
    get_event_inventory, which is always live."""
    key = f'event:inventory:v1:{event_id}'
    fresh = cache.get(key)
    if fresh is not None:
        return fresh
    supplier = cache.get(key + ':supplier-rows')
    if supplier is not None:
        visible = _without_own_copies(event_id, supplier)
        customer = _customer_listings(event_id)
        if visible is not None and customer is not None:
            _refresh_later(event_id)
            return _inventory_payload(visible, customer, True)
    # Nothing to show yet and another request (an event card's check, another visitor) is
    # already asking SeatsBrokers: wait for its result.
    if cache.get(key + ':lock'):
        waited = _wait_for_running_check(key, DISPLAY_WAIT_SECONDS)
        if waited is not None:
            return waited
        if cache.get(key + ':lock'):
            raise InventoryRefreshing('Inventory is being refreshed. Please retry shortly.')
        raise SeatsBrokersError('Ticket availability is temporarily unavailable.')
    # Nothing known: check in the background with the long budget and wait up to
    # DISPLAY_WAIT_SECONDS. A big event takes longer than that (the page then showed "Tickets
    # couldn't be loaded" on every visit); its check keeps running and the storefront's retry
    # picks up the result.
    future = _start_check(event_id)
    if future is None:
        raise InventoryRefreshing('Inventory is being refreshed. Please retry shortly.')
    try:
        future.result(timeout=DISPLAY_WAIT_SECONDS)
    except FutureTimeout:
        raise InventoryRefreshing('Inventory is being refreshed. Please retry shortly.') from None
    data = cache.get(key)
    if data is None:
        raise SeatsBrokersError('Ticket availability is temporarily unavailable.')
    return data


def _wait_for_running_check(key, seconds):
    """The running check's result once it lands; None if it failed or took too long."""
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        time.sleep(0.25)
        result = cache.get(key)
        if result is not None:
            return result
        if not cache.get(key + ':lock'):
            return cache.get(key)
    return None


def get_event_inventory(event_id, budget=REQUEST_BUDGET_SECONDS):
    key = f'event:inventory:v1:{event_id}'
    cached = cache.get(key)
    if cached is not None:
        return cached
    failure_key = key + ':failure'
    if _checks_paused(event_id):
        raise SeatsBrokersError('Ticket availability is temporarily unavailable.')
    lock = key + ':lock'
    if not cache.add(lock, True, max(30, int(budget) + 5)):
        # Never tie up another HTTP worker waiting for the same supplier call.
        raise InventoryRefreshing('Inventory is being refreshed. Please retry shortly.')
    try:
        try:
            supplier_rows = active_tickets(SeatsBrokersClient().get_event_tickets(event_id, budget=budget))
        except (SeatsBrokersError, OSError, TimeoutError) as exc:
            _record_supplier_failure(exc)
            raise
        all_supplier_rows = supplier_rows
        visible_supplier_rows = _without_own_copies(event_id, supplier_rows)
        customer_rows = _customer_listings(event_id)
        complete = visible_supplier_rows is not None and customer_rows is not None
        if visible_supplier_rows is not None:
            supplier_rows = visible_supplier_rows
        # Persist successful supplier checks for fast, pre-pagination availability filtering.
        # Customer stock is evaluated separately so holds and sales take effect immediately.
        from django.utils import timezone
        data = _inventory_payload(supplier_rows, customer_rows, complete)
        rows, amount = data['tickets'], data['minimum_price']
        # Capture only successful responses. Snapshot failures must not interrupt
        # the existing ticket/checkout flow; capture_inventory owns a savepoint.
        from django.db import transaction
        with transaction.atomic():
            try:
                from cms.inventory_snapshots import capture_inventory
                capture_inventory(event_id, rows)
            except Exception as exc:
                logging.getLogger(__name__).warning('SEO inventory capture failed (%s)', type(exc).__name__)
            from api.services.inventory_invalidation import invalidate_event_inventory
            invalidate_event_inventory(event_id)
            Event.objects.filter(event_id=event_id).update(
                supplier_tickets_available=bool(supplier_rows), inventory_checked_at=timezone.now(),
                price_start_from=amount, price_with_symbol=data['price'])
        # Raw supplier rows for get_display_inventory: re-filtered and merged with live customer
        # listings each time they are shown.
        cache.set(key + ':supplier-rows', all_supplier_rows, DISPLAY_TTL)
        cache.set(key, data, TTL)
        cache.set(_summary_key(event_id), _summary(data), SUMMARY_KEEP_SECONDS)
        return data
    except (SeatsBrokersError, OSError, TimeoutError):
        # A brief shared cooldown prevents polling from hammering an unhealthy supplier.
        cache.set(failure_key, True, FAILURE_COOLDOWN_SECONDS)
        raise
    finally:
        cache.delete(lock)

def _customer_listings(event_id):
    """Live customer listings (listings app), in the same shape as SeatsBrokers tickets, so cards
    show a price when only our own sellers have tickets. Never breaks the SeatsBrokers check."""
    try:
        from listings.sales import public_tickets
        return public_tickets(event_id)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).warning('customer listings unavailable for %s', event_id, exc_info=True)
        return None


def _without_own_copies(event_id, seatsbrokers_rows):
    """Drop SeatsBrokers rows that are our own customer listings published there (they're already
    in the list as our listing)."""
    try:
        from listings.sb_sync import own_refs
        hide = set(own_refs(event_id))
    except Exception:  # noqa: BLE001
        return None
    return [row for row in seatsbrokers_rows if row.get('ticket_id') not in hide] if hide else seatsbrokers_rows


def refresh_payload_inventory(payload):
    """Overlay database prices and lifecycle state onto cached CMS content."""
    import copy
    out = copy.deepcopy(payload)
    targets = []
    def collect(node):
        if isinstance(node, list):
            for child in node:
                collect(child)
        elif isinstance(node, dict):
            extra = node.get('extra') or {}
            if extra.get('entity_type') == 'event' and extra.get('entity_id'):
                targets.append((node, str(extra['entity_id'])))
            for child in node.values():
                if isinstance(child, (dict, list)):
                    collect(child)
    collect(out)
    from cms.event_lifecycle import public_state
    from api.models import Event
    events = Event.objects.select_related('seo_lifecycle').in_bulk({eid for _, eid in targets})
    for node, eid in targets:
        event = events.get(eid)
        extra = node['extra']
        if event:
            state = public_state(event)
            if not state['can_purchase']:
                extra.update(price='', availability=state['status'], request_ticket=False,
                             can_purchase=False, lifecycle=state)
                continue
        priced = event and event.price_start_from and event.price_start_from > 0
        price = (event.price_with_symbol or f'{event.currency or "£"}{event.price_start_from:.2f}') if priced else ''
        extra.update(price=price, availability='available' if priced else 'unknown',
                     request_ticket=not bool(priced))
    return out


# --- Card summaries -------------------------------------------------------------------------------

logger = logging.getLogger(__name__)

SUMMARY_FRESH_SECONDS = int(getattr(settings, 'EVENT_PRICE_FRESH_SECONDS', 120))
SUMMARY_KEEP_SECONDS = int(getattr(settings, 'EVENT_PRICE_KEEP_SECONDS', 6 * 3600))
# SeatsBrokers checks running at once in this process (cards of every visitor share them).
_CHECK_WORKERS = max(1, int(getattr(settings, 'EVENT_PRICE_PARALLEL_CHECKS', 4)))
_CHECKS = ThreadPoolExecutor(max_workers=_CHECK_WORKERS, thread_name_prefix='inventory')
# Background refreshes of results a card already shows (see _refresh_later).
_REFRESH_WORKERS = max(1, int(getattr(settings, 'EVENT_PRICE_PARALLEL_REFRESHES', 2)))
_REFRESHES = ThreadPoolExecutor(max_workers=_REFRESH_WORKERS, thread_name_prefix='inventory-refresh')
MAX_BATCH = 30
# Bound running + queued work so traffic cannot build an unlimited shutdown backlog.
_CHECK_SLOTS = threading.BoundedSemaphore(_CHECK_WORKERS)
_REFRESH_SLOTS = threading.BoundedSemaphore(_REFRESH_WORKERS)


def _submit_check(executor, slots, event_id):
    if _checks_paused(event_id):
        return None
    if not slots.acquire(blocking=False):
        return None
    try:
        future = executor.submit(_check, event_id)
    except RuntimeError:
        # A retiring worker can still be draining HTTP requests after its pool shuts down.
        # Do not recreate a pool during shutdown, or let optional work break a response.
        slots.release()
        logger.warning('Inventory scheduling unavailable during worker shutdown')
        return None
    except BaseException:
        slots.release()
        raise
    future.add_done_callback(lambda done: slots.release())
    return future


def _summary_key(event_id):
    return f'event:inventory-summary:v1:{event_id}'


def _summary(data):
    return {
        'available': data['available'],
        'price': data['price'],
        'minimum_price': data['minimum_price'],
        'currency': data['currency'],
        'checked_at': time.time(),
        'ticket_count': sum(int(row['quantity']) for row in active_tickets(data.get('tickets', []))),
    }


def _cleanup_worker_connections(*, check_health=False):
    """Retire expired/broken connections while reusing healthy thread-local ones."""
    for database in connections.all(initialized_only=True):
        database.close_if_unusable_or_obsolete()
        if check_health and database.connection is not None and not database.is_usable():
            database.close()


def _check(event_id):
    """One SeatsBrokers check in a worker thread (updates both caches); None if it fails. Nobody
    waits on it directly, so it gets the long budget that big events need."""
    try:
        _cleanup_worker_connections(check_health=True)
        return _summary(get_event_inventory(event_id, budget=BACKGROUND_BUDGET_SECONDS))
    except Exception as exc:  # a failed check just leaves the last-known result in place
        logger.info('Inventory check for %s failed: %s', event_id, exc)
        return None
    finally:
        # Respect CONN_MAX_AGE, transaction state and connection errors rather
        # than repeating MySQL/TLS setup for every inventory job.
        _cleanup_worker_connections()


def _refresh_later(event_id):
    """Starts one background check unless one is already running for this event. Refreshes have
    their own small pool: a card already shows the older result, so they must never queue ahead
    of checks a card is still waiting for (a never-checked event shows a placeholder)."""
    if cache.add(_summary_key(event_id) + ':refreshing', True, 60):
        future = _submit_check(_REFRESHES, _REFRESH_SLOTS, event_id)
        if future is None:
            cache.delete(_summary_key(event_id) + ':refreshing')


# Checks running in this process, by event id: a card asking again while its event is still being
# checked waits for that check instead of starting (and blocking a worker on) a duplicate.
_IN_FLIGHT = {}
_IN_FLIGHT_LOCK = threading.Lock()


def _start_check(event_id):
    with _IN_FLIGHT_LOCK:
        future = _IN_FLIGHT.get(event_id)
        if future is not None and not future.done():
            return future
        future = _submit_check(_CHECKS, _CHECK_SLOTS, event_id)
        if future is None:
            return None
        _IN_FLIGHT[event_id] = future
    # Outside the lock: a check that has already finished runs its callback right here, and the
    # callback takes the lock too.
    future.add_done_callback(lambda done, eid=event_id: _forget_check(eid, done))
    return future


def _forget_check(event_id, future):
    with _IN_FLIGHT_LOCK:
        if _IN_FLIGHT.get(event_id) is future:
            del _IN_FLIGHT[event_id]


def get_inventory_summaries(event_ids, wait_seconds=0.15):
    """{event_id: summary} for card prices (summary = available, price, minimum_price, currency).

    A known result comes back at once (an outdated one is marked `stale` and refreshed in the
    background, so the caller can ask again in a few seconds for the new price); events
    never checked are checked in parallel, waiting up to `wait_seconds`. An id missing from the
    result is still being checked: ask again shortly.
    """
    ids = list(dict.fromkeys(str(eid) for eid in event_ids if eid))[:MAX_BATCH]
    known = cache.get_many([_summary_key(eid) for eid in ids])
    now = time.time()
    result, unknown, stale = {}, [], set()
    for eid in ids:
        summary = known.get(_summary_key(eid))
        if summary is None:
            unknown.append(eid)
            continue
        result[eid] = summary
        if now - summary.get('checked_at', 0) > SUMMARY_FRESH_SECONDS:
            stale.add(eid)
            _refresh_later(eid)
    if unknown:
        # A short wait: whatever has finished goes back now (cards fill in as checks finish) and
        # the rest is asked for again; checks keep running in between.
        futures = {future: eid for eid in unknown if (future := _start_check(eid)) is not None}
        done, _running = wait_futures(futures, timeout=wait_seconds)
        for future in done:
            summary = future.result()
            if summary is not None:
                result[futures[future]] = summary
    # `stale`: an older result shown while a check refreshes it; the card asks again shortly.
    return {
        eid: {**{k: v for k, v in summary.items() if k != 'checked_at'}, 'stale': eid in stale}
        for eid, summary in result.items()
    }


def recent_live_prices(event_ids):
    """event_id -> (minimum price, price label) from a live inventory check in the last
    SUMMARY_KEEP_SECONDS. The catalogue sync keeps these over the price SeatsBrokers' event list
    reports, which can list a "from" price while no ticket is on sale (cards then showed a price
    and the event page "Request Ticket")."""
    ids = [str(eid) for eid in event_ids if eid]
    if not ids:
        return {}
    known = cache.get_many([_summary_key(eid) for eid in ids])
    out = {}
    for eid in ids:
        summary = known.get(_summary_key(eid))
        if not summary:
            continue
        try:
            amount = Decimal(str(summary.get('minimum_price') or '0'))
        except (InvalidOperation, ValueError):
            continue
        out[eid] = (amount, str(summary.get('price') or ('0.00' if not amount else '')))
    return out
