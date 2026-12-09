"""Publish customer listings to SeatsBrokers (Seller API) and keep the copy in step.

Our listing stays the source of truth. Its SeatsBrokers copy is:
  live     — we're live (approved, event ahead) with tickets available: created, then edited when
             the quantity or price changes;
  paused   — live with 0 available right now (all reserved in checkouts): status 0 at SeatsBrokers;
  removed  — the listing is over (rejected, withdrawn, sold, event passed, or "don't send"): deleted.

`schedule(listing)` runs a sync after the current transaction commits (off the request thread);
`reconcile()` (every minute, process_bookings) retries failures and catches drift nobody announces:
checkout reservations expiring, events passing, listings approved while syncing was switched off.
Everything is logged in ListingSbLog and shown on the listing's /admin page.
"""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import sales
from .models import Listing, ListingSbLog
from .sb_client import SellerApiClient, SellerApiError, configured

logger = logging.getLogger(__name__)

# Waits before automatic retries after a failure (then an admin uses "Sync now").
RETRY_DELAYS = [timedelta(minutes=m) for m in (1, 2, 5, 15, 30, 60)]
LOCK_SECONDS = 120
DROPDOWN_CACHE_SECONDS = 600
RECONCILE_BATCH = 50
FINAL_STATUSES = (Listing.STATUS_REJECTED, Listing.STATUS_WITHDRAWN, Listing.STATUS_SOLD, Listing.STATUS_EXPIRED)


class MappingError(Exception):
    """The listing can't be expressed in SeatsBrokers' terms (shown to admins as the sync error)."""


def ticket_ref(sb_ticket_id: str) -> str:
    """How SeatsBrokers' buyer API names the copy (`ticket_id` = md5 of its s_no)."""
    return hashlib.md5(str(sb_ticket_id).encode()).hexdigest()


def own_refs(event_id: str) -> list[str]:
    """Buyer-API ticket ids of our own copies for an event: the event page hides those SeatsBrokers
    rows, since the same tickets are already shown as our listing."""
    ids = (Listing.objects.filter(event_id=event_id).exclude(sb_ticket_id='')
           .values_list('sb_ticket_id', flat=True))
    return [ticket_ref(i) for i in ids]


# What SeatsBrokers should show -----------------------------------------------------------------

def target_state(listing: Listing) -> str:
    status = listing.effective_status
    if not listing.send_to_sb or status in FINAL_STATUSES:
        return Listing.SB_REMOVED
    if status != Listing.STATUS_ACTIVE:
        # In review: nothing yet (or, if somehow already sent, take it down).
        return Listing.SB_REMOVED if listing.sb_ticket_id else Listing.SB_NOT_SENT
    return Listing.SB_LIVE if sales.available(listing) > 0 else Listing.SB_PAUSED


def sb_price(listing: Listing) -> Decimal:
    """The seller's own price: SeatsBrokers adds its markup for its buyers, so no service fee of ours."""
    return listing.price


# Mapping our listing to SeatsBrokers ids --------------------------------------------------------

def _norm(value: str) -> str:
    return re.sub(r'[^a-z0-9]+', '', (value or '').lower())


def _by_name(rows: list[dict], name_key: str, name: str):
    wanted = _norm(name)
    return next((row for row in rows if _norm(str(row.get(name_key, ''))) == wanted), None)


def match_id_for(listing: Listing, client: SellerApiClient) -> int:
    """SeatsBrokers' numeric match id: the one whose md5 is our event id (its buyer API's naming),
    looked up among the matches on the event's date (± a day for time-zone edges)."""
    if listing.sb_match_id:
        return listing.sb_match_id
    if not listing.event_starts_at:
        raise MappingError('The event has no date, so it can’t be found on SeatsBrokers.')
    day = listing.event_starts_at.date()
    for offset in (0, -1, 1):
        for match in client.events_on(day + timedelta(days=offset)):
            match_id = match.get('match_id')
            if match_id and hashlib.md5(str(match_id).encode()).hexdigest() == listing.event_id:
                listing.sb_match_id = int(match_id)
                Listing.objects.filter(pk=listing.pk).update(sb_match_id=listing.sb_match_id)
                return listing.sb_match_id
    raise MappingError('This event wasn’t found on SeatsBrokers (no match with this event id on its date).')


def _dropdown(client: SellerApiClient, match_id: int) -> dict:
    key = f'listings:sb-dropdown:{hashlib.md5(client.base_url.encode()).hexdigest()[:8]}:{match_id}'
    data = cache.get(key)
    if data is None:
        data = client.dropdown(match_id)
        cache.set(key, data, DROPDOWN_CACHE_SECONDS)
    return data


def build_fields(listing: Listing, client: SellerApiClient) -> tuple[dict, list[str]]:
    """Seller API fields for the listing as it is now, plus warnings for details SeatsBrokers has no
    option for (those are left out, the listing still goes up)."""
    match_id = match_id_for(listing, client)
    options = _dropdown(client, match_id)
    warnings: list[str] = []

    currencies = {str(c.get('currency_code', '')).upper() for c in options.get('currency') or []}
    if currencies and listing.currency.upper() not in currencies:
        raise MappingError(f'SeatsBrokers sells this event in {", ".join(sorted(currencies))}; the listing is in {listing.currency}.')

    ticket_type = _by_name(options.get('ticket_type') or [], 'ticket_type_name', listing.ticket_type.name)
    if ticket_type is None:
        raise MappingError(f'SeatsBrokers has no ticket type “{listing.ticket_type.name}”.')
    split = _by_name(options.get('split_type') or [], 'split_name', listing.split.name)
    if split is None:
        raise MappingError(f'SeatsBrokers has no split type “{listing.split.name}”.')

    categories = options.get('category') or []
    category = None
    if listing.seat_category_id.isdigit():
        category = next((c for c in categories if str(c.get('id')) == listing.seat_category_id), None)
    category = category or _by_name(categories, 'category_name', listing.seat_category)
    if category is None:
        raise MappingError(f'SeatsBrokers has no section “{listing.seat_category}” for this event.')

    fields = {
        'match_id': match_id,
        'ticket_type': ticket_type['id'],
        'split_type': split['id'],
        'ticket_category': category['id'],
        'quantity': sales.available(listing),
        'price': f'{sb_price(listing):.2f}',
        'price_type': listing.currency.upper(),
        'ticket_row': listing.row,
        'home_town': 0,
        'date_to_ship': listing.in_hand_date.isoformat(),
    }

    if listing.block:
        block = next((b for b in client.blocks(match_id, int(category['id']))
                      if _norm(str(b.get('block_id', ''))) == _norm(listing.block)), None)
        if block:
            fields['ticket_block'] = block['id']
        else:
            warnings.append(f'Block “{listing.block}” isn’t on SeatsBrokers’ map for this section; sent without a block.')

    notes = [listing.seating] if listing.seating_id else []
    notes += list(listing.disclosures.all()) + list(listing.attributes.all())
    known = options.get('ticket_details') or []
    note_ids, missing = [], []
    for note in notes:
        row = _by_name(known, 'ticket_name', note.name)
        if row is None:
            missing.append(note.name)
        elif row['id'] not in note_ids:
            note_ids.append(row['id'])
    if note_ids:
        fields['ticket_details'] = ','.join(str(i) for i in note_ids)
    if missing:
        warnings.append('Not on SeatsBrokers, left out: ' + ', '.join(missing) + '.')
    return fields, warnings


# Sync ---------------------------------------------------------------------------------------

def _log(listing, action, ok, *, request=None, response=None, error: SellerApiError | Exception | None = None,
         message='', actor_email=''):
    ListingSbLog.objects.create(
        listing=listing, action=action, ok=ok, actor_email=actor_email,
        http_status=getattr(error, 'status', None),
        message=(message or (str(error) if error else ''))[:2000],
        request=request or {}, response=response or {},
    )


def _ambiguous_create(error: Exception) -> bool:
    """A create that may have gone through (timed out, or the server failed mid-way): retrying could
    list the tickets twice, so it waits for an admin to check SeatsBrokers instead."""
    if not isinstance(error, SellerApiError) or not error.delivered:
        return False
    return error.status is None or error.status >= 500


def sync(listing_id, *, force: bool = False, actor_email: str = '') -> Listing | None:
    """Bring the SeatsBrokers copy of one listing in line with it. `force` re-sends the details even
    when nothing we track changed (admin "Sync now")."""
    if not configured():
        return None
    lock = f'listings:sb-sync:{listing_id}'
    if not cache.add(lock, 1, LOCK_SECONDS):
        Listing.objects.filter(pk=listing_id).update(sb_needs_sync=True)  # the running sync's turn, then ours
        return None
    try:
        listing = (Listing.objects.select_related('split', 'seating', 'ticket_type')
                   .prefetch_related('disclosures', 'attributes').filter(pk=listing_id).first())
        if listing is None:
            return None
        return _sync(listing, force=force, actor_email=actor_email)
    finally:
        cache.delete(lock)


def _sync(listing: Listing, *, force: bool, actor_email: str) -> Listing:
    client = SellerApiClient()
    target = target_state(listing)
    state = listing.sb_state
    action, request, warnings = 'none', {}, []
    update = {'sb_needs_sync': False}
    try:
        if target == Listing.SB_NOT_SENT or (target == Listing.SB_REMOVED and not listing.sb_ticket_id):
            update['sb_state'] = Listing.SB_NOT_SENT if not listing.sb_ticket_id else state
        elif target == Listing.SB_REMOVED:
            if state != Listing.SB_REMOVED:
                action, request = 'remove', {'ticket_id': listing.sb_ticket_id, 'match_id': listing.sb_match_id}
                response = client.delete(listing.sb_ticket_id, match_id_for(listing, client))
                _log(listing, action, True, request=request, response=response, actor_email=actor_email)
            update['sb_state'] = Listing.SB_REMOVED
        elif target == Listing.SB_PAUSED:
            if listing.sb_ticket_id and state == Listing.SB_LIVE:
                action, request = 'pause', {'ticket_id': listing.sb_ticket_id}
                response = client.set_status(listing.sb_ticket_id, match_id_for(listing, client), False)
                _log(listing, action, True, request=request, response=response, actor_email=actor_email)
                update['sb_state'] = Listing.SB_PAUSED
            elif not listing.sb_ticket_id:
                update['sb_state'] = Listing.SB_NOT_SENT  # created once there's stock again
        else:  # live
            fields, warnings = build_fields(listing, client)
            request = fields
            if not listing.sb_ticket_id or state == Listing.SB_REMOVED:
                action = 'create'
                ticket_id = client.create(fields)
                listing.sb_ticket_id = ticket_id
                Listing.objects.filter(pk=listing.pk).update(sb_ticket_id=ticket_id)
                _log(listing, action, True, request=fields, response={'ticket_id': ticket_id},
                     message=' '.join(warnings), actor_email=actor_email)
            else:
                if state == Listing.SB_PAUSED:
                    action = 'resume'
                    response = client.set_status(listing.sb_ticket_id, fields['match_id'], True)
                    _log(listing, action, True, request={'ticket_id': listing.sb_ticket_id}, response=response,
                         actor_email=actor_email)
                # Why this edit is sent, shown in the admin's call log.
                reasons = []
                if listing.sb_quantity != fields['quantity']:
                    held = sales.held_quantity(listing)
                    reasons.append(f'available {listing.sb_quantity} → {fields["quantity"]}'
                                   + (f' ({held} reserved in checkout)' if held else ''))
                if listing.sb_price is None or f'{listing.sb_price:.2f}' != fields['price']:
                    reasons.append(f'price {listing.sb_price} → {fields["price"]}')
                if state == Listing.SB_PAUSED:
                    reasons.append('back on sale')
                if force and not reasons:
                    reasons.append('re-sent by an admin')
                if reasons:
                    action = 'edit'
                    response = client.edit(listing.sb_ticket_id, fields)
                    _log(listing, action, True, request=fields, response=response,
                         message='; '.join(reasons).capitalize() + '.' + (' ' + ' '.join(warnings) if warnings else ''),
                         actor_email=actor_email)
            update.update(sb_state=Listing.SB_LIVE, sb_quantity=fields['quantity'], sb_price=Decimal(fields['price']))
        update.update(sb_attempts=0, sb_error=' '.join(warnings), sb_synced_at=timezone.now())
    except (SellerApiError, MappingError) as exc:
        logger.warning('SeatsBrokers sync of listing %s (%s) failed: %s', listing.pk, action, exc)
        _log(listing, action if action != 'none' else 'lookup', False, request=request, error=exc, actor_email=actor_email)
        update.update(sb_attempts=listing.sb_attempts + 1, sb_error=str(exc)[:2000])
        if action == 'create' and _ambiguous_create(exc):
            update['sb_error'] = (f'{exc} — SeatsBrokers may have created the listing anyway. Check the 1boxoffice '
                                  'team user’s listings in SeatsBrokers before using “Sync now”.')
            update['sb_attempts'] = len(RETRY_DELAYS) + 1  # no automatic retry: it could list the tickets twice
        else:
            update['sb_needs_sync'] = True
    Listing.objects.filter(pk=listing.pk).update(**update)
    from api.services.inventory_invalidation import invalidate_event_inventory
    invalidate_event_inventory(listing.event_id)
    listing.refresh_from_db()
    return listing


def schedule(listing_id) -> None:
    """Sync once the current transaction commits, off the request thread."""
    if not configured():
        return
    Listing.objects.filter(pk=listing_id).update(sb_needs_sync=True)
    import threading

    from django.db import close_old_connections

    def run():
        try:
            sync(listing_id)
        except Exception:  # noqa: BLE001 — reconcile() retries it
            logger.exception('SeatsBrokers sync of listing %s failed', listing_id)

    def run_in_thread():
        try:
            run()
        finally:
            close_old_connections()

    if getattr(settings, 'BOOKING_RUN_IN_BACKGROUND', True):
        transaction.on_commit(lambda: threading.Thread(target=run_in_thread, daemon=True).start())
    else:
        transaction.on_commit(run)


def _retry_due(listing: Listing, now) -> bool:
    if listing.sb_attempts == 0:
        return True
    if listing.sb_attempts > len(RETRY_DELAYS):
        return False  # gave up; an admin can "Sync now"
    last = listing.sb_logs.values_list('created_at', flat=True).first()
    return last is None or now - last >= RETRY_DELAYS[listing.sb_attempts - 1]


def reconcile() -> list[tuple[str, str]]:
    """Every minute: failed or flagged syncs whose retry is due, live copies whose stock or price
    drifted, copies to take down, and approved listings not sent yet. Returns (ref, state) pairs."""
    if not configured():
        return []
    now = timezone.now()
    candidates = (Listing.objects
                  .filter(Q(sb_needs_sync=True)
                          | Q(sb_state__in=[Listing.SB_LIVE, Listing.SB_PAUSED])
                          | Q(sb_state=Listing.SB_NOT_SENT, status=Listing.STATUS_ACTIVE, send_to_sb=True,
                              event_starts_at__gt=now))
                  .select_related('split', 'seating', 'ticket_type'))
    done = []
    for listing in candidates.iterator():
        if len(done) >= RECONCILE_BATCH:
            break
        if not listing.sb_needs_sync:
            target = target_state(listing)
            drift = target != listing.sb_state or (
                target == Listing.SB_LIVE and (
                    listing.sb_quantity != sales.available(listing)
                    or listing.sb_price is None or f'{listing.sb_price:.2f}' != f'{sb_price(listing):.2f}'))
            if not drift:
                continue
        if not _retry_due(listing, now):
            continue
        result = sync(listing.pk)
        if result is not None:
            done.append((result.public_ref, result.sb_state + (' (failed)' if result.sb_needs_sync else '')))
    return done
