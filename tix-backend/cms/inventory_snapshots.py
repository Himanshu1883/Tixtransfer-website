"""Bounded, supplier-free reads of priced inventory, shared by metadata and modules."""
import re
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.db.models import OuterRef, Subquery, F
from django.utils import timezone
from api.models import Event
from cms.models import InventorySnapshot


def money(value):
    try:
        result = Decimal(str(value))
        return result if result.is_finite() and result > 0 else None
    except (InvalidOperation, TypeError, ValueError):
        return None


@transaction.atomic
def capture_inventory(event_id, tickets, captured_at=None):
    """Call only after a successful supplier response; failure is never sold out.

    SEO prices require a supplier-provided payable amount or explicit fee inclusion.
    A bare catalogue/listing price is not silently advertised as fee-inclusive.
    """
    previous = InventorySnapshot.objects.filter(event_id=str(event_id)).order_by('-captured_at', '-pk').first()
    now = captured_at or timezone.now()
    bucket = now.replace(minute=(now.minute // 15) * 15, second=0, microsecond=0)
    groups = defaultdict(list)
    listing_count = ticket_count = 0
    seen = set()
    for row in tickets:
        if not isinstance(row, dict):
            continue
        ticket_id = row.get('ticket_id')
        if ticket_id and ticket_id in seen:
            continue
        if ticket_id:
            seen.add(ticket_id)
        try:
            quantity = int(row.get('quantity', 0))
        except (TypeError, ValueError):
            continue
        if quantity <= 0 or money(row.get('price')) is None:
            continue
        listing_count += 1; ticket_count += quantity
        payable = row.get('payable_price') if isinstance(row.get('payable_price'), dict) else {}
        amount = money(payable.get('amount'))
        if amount is None and row.get('fees_included') is True:
            amount = money(row.get('price'))
        currency = str(payable.get('currency') or row.get('currency_code') or '').upper()
        if amount is not None and len(currency) == 3 and currency.isalpha():
            groups[currency].append((amount, quantity, str(row.get('category_name') or ''),
                                     row.get('is_vip') is True, row.get('is_away') is True))
    currencies = {}
    for currency, rows in groups.items():
        categories = {}
        for amount, _, category, _, _ in rows:
            if category:
                categories[category] = min(categories.get(category, amount), amount)
        vip = [amount for amount, _, _, is_vip, _ in rows if is_vip]
        standard = [amount for amount, _, _, is_vip, _ in rows if not is_vip]
        currencies[currency] = {'minimum_price': str(min(r[0] for r in rows)),
            'standard_minimum': str(min(standard)) if standard else None,
            'standard_ticket_count': sum(r[1] for r in rows if not r[3]),
            'maximum_price': str(max(r[0] for r in rows)),
            'average_price': str((sum(r[0] * r[1] for r in rows) / sum(r[1] for r in rows)).quantize(Decimal('0.01'))),
            'ticket_count': sum(r[1] for r in rows), 'listing_count': len(rows),
            'category_minima': {key: str(value) for key, value in categories.items()},
            'vip_minimum': str(min(vip)) if vip else None,
            'vip_ticket_count': sum(r[1] for r in rows if r[3]),
            'away_ticket_count': sum(r[1] for r in rows if r[4]), 'fees_included': True}
    values = dict(available=bool(listing_count), currencies=currencies,
                  listing_count=listing_count, ticket_count=ticket_count)
    substantive = previous is None or any(getattr(previous, key) != value for key, value in values.items())
    snapshot, created = InventorySnapshot.objects.select_for_update().get_or_create(
        event_id=str(event_id), bucket=bucket, defaults={'captured_at': now, **values})
    changed = any(getattr(snapshot, key) != value for key, value in values.items())
    if not created and changed and now >= snapshot.captured_at:
        for key, value in values.items():
            setattr(snapshot, key, value)
        snapshot.captured_at = now
        snapshot.save(update_fields=['captured_at', *values])
    if created or (changed and now == snapshot.captured_at):
        from django.db import transaction
        from cms.public_cache import rotate_for_inventory
        # Invalidate wire responses after commit without discarding expensive page structure.
        # Throttled: live checks change stock many times a minute (see rotate_for_inventory).
        from cms.derived_cache import invalidate_event_derivatives
        transaction.on_commit(lambda: invalidate_event_derivatives(event_id))
        transaction.on_commit(lambda: rotate_for_inventory('wire'))
    if substantive and (previous is None or now >= previous.captured_at):
        from cms.models import EditorialContentState
        EditorialContentState.objects.update_or_create(object_type='api.event_inventory', object_id=str(event_id), defaults={'modified_at': now, 'discovery_modified_at': now})
        from cms.public_cache import bump_public_cache
        # Prices still invalidate backend projections, but must not trigger a full
        # storefront cache purge and page-warming burst on every stock change.
        transaction.on_commit(lambda: bump_public_cache(scope={'inventory': True}))
    return snapshot


def _summaries(event_ids, now=None):
    now = now or timezone.now()
    ids = list(dict.fromkeys(str(pk) for pk in event_ids))[:100]
    events = {row.event_id: row for row in Event.objects.select_related('seo_lifecycle').only(
        'event_id', 'match_date', 'seo_lifecycle').filter(pk__in=ids).order_by()}
    # Each bounded branch probes the latest snapshot using a bound string, then
    # fetches its numeric PK. Avoid comparing legacy Event and CMS string columns:
    # those tables can have different MySQL collations. UNION ALL keeps this to
    # one snapshot round trip without scanning every historical snapshot.
    if events:
        # Every UNION branch has exactly the same shape. Compile once, retaining
        # bound parameters (never interpolate provider event IDs into SQL).
        sample_id = next(iter(events))
        latest = InventorySnapshot.objects.filter(event_id=sample_id).order_by('-captured_at', '-pk')
        branch = InventorySnapshot.objects.filter(pk=Subquery(latest.values('pk')[:1])).order_by()
        sql, params = branch.query.get_compiler(using=branch.db).as_sql()
        # This branch has one predicate parameter: the event ID. Fail rather than
        # silently changing parameter binding if its query shape changes later.
        if len(params) != 1 or params[0] != sample_id:
            raise RuntimeError('Unexpected inventory snapshot query parameters')
        snapshots = InventorySnapshot.objects.raw(
            ' UNION ALL '.join([sql] * len(events)), list(events), using=branch.db)
    else:
        snapshots = []
    by_id = {row.event_id: row for row in snapshots}
    from cms.event_lifecycle import public_state
    output = {}
    for event_id in ids:
        row = by_id.get(event_id)
        event = events.get(event_id)
        if event is None:
            continue
        lifecycle = public_state(event, now=now)
        ended = not lifecycle['can_purchase']
        expired = row is None or now - row.captured_at > timedelta(hours=24)
        stale = row is not None and now - row.captured_at > timedelta(minutes=30)
        state = lifecycle['status'] if ended else 'unknown' if expired else 'sold_out' if not row.available else 'stale' if stale else 'live'
        output[event_id] = {'event_id': event_id, 'state': state,
            'snapshot_id': row.pk if row else None, 'captured_at': row.captured_at.isoformat() if row else None,
            'currencies': row.currencies if row and state in ('live', 'stale') else {},
            'listing_count': row.listing_count if row and state in ('live', 'stale') else None,
            'ticket_count': row.ticket_count if row and state in ('live', 'stale') else None}
    return output


def availability_trends(event_ids, now=None):
    """Compare successful snapshots near now and seven days ago, never missing feeds."""
    now = now or timezone.now()
    ids = list(dict.fromkeys(str(pk) for pk in event_ids))[:100]
    cutoff = now - timedelta(days=7)
    def latest_between(after, before):
        latest = InventorySnapshot.objects.filter(event_id=OuterRef('event_id'),
            captured_at__gte=after,captured_at__lte=before).order_by('-captured_at','-pk')
        return {s.event_id:s for s in InventorySnapshot.objects.filter(event_id__in=ids,
            captured_at__gte=after,captured_at__lte=before).annotate(last=Subquery(latest.values('pk')[:1])).filter(pk=F('last'))}
    current=latest_between(now-timedelta(minutes=30),now)
    previous=latest_between(cutoff-timedelta(hours=24),cutoff)
    return {key:('up' if row.ticket_count>previous[key].ticket_count else 'down' if row.ticket_count<previous[key].ticket_count else 'steady')
        for key,row in current.items() if key in previous}


def summaries(event_ids, now=None):
    """One immutable event snapshot and clock per CMS render, shared by every consumer."""
    from copy import deepcopy
    from cms.public_cache import _request_memo
    memo = _request_memo.get()
    ids = list(dict.fromkeys(str(value) for value in event_ids))
    output = {}
    if memo is None:
        for offset in range(0, len(ids), 100):
            output.update(_summaries(ids[offset:offset + 100], now=now))
        return output
    clock = memo.setdefault('inventory_clock', now or timezone.now())
    cached = memo.setdefault('inventory_snapshots', {})
    missing = [value for value in ids if value not in cached]
    for offset in range(0, len(missing), 100):
        batch = missing[offset:offset + 100]
        result = _summaries(batch, now=clock)
        cached.update({value: result.get(value) for value in batch})
    return deepcopy({value: cached[value] for value in ids if cached.get(value) is not None})


def refresh_cms_inventory(payload, *, copy_payload=True, fixture_prices=False):
    """Overlay snapshot prices on every CMS event card, without supplier I/O."""
    from copy import deepcopy
    result = deepcopy(payload) if copy_payload else payload
    targets = []
    def walk(node):
        if isinstance(node, dict):
            extra = node.get('extra')
            if isinstance(extra, dict) and extra.get('entity_type') == 'event' and extra.get('entity_id'):
                targets.append((extra, str(extra['entity_id'])))
            for child in node.values():
                if isinstance(child, (dict, list)):
                    walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)
    walk(result)
    page_extra = result.get('extra') or {}
    root_event = str(page_extra.get('catalog_id') or page_extra.get('entity_id') or page_extra.get('event_id') or '') if page_extra.get('entity_kind') == 'event' else ''
    inventory = summaries([identifier for _, identifier in targets] + ([root_event] if root_event else []))
    # Event-detail's summary uses the serialized top-level event before falling
    # back to its cards. It must not retain a price from the 600s structure cache.
    # Use exactly the existing EventDetailSerializer inventory projection, with
    # no supplier call or changed price calculation, and preserve its field set.
    event_record = result.get('event')
    if root_event and isinstance(event_record, dict):
        from django.core.cache import cache
        from cms.event_lifecycle import BLOCKED
        current = cache.get(f'event:inventory:v1:{root_event}')
        state = inventory.get(root_event, {}).get('state')
        blocked = state if state in BLOCKED else event_record.get('event_status') if event_record.get('can_purchase') is False else None
        if blocked:
            current = None
        fields = {
            'price_start_from': current['minimum_price'] if current else None,
            'price_with_symbol': current['price'] if current else '',
            'availability': blocked or (('available' if current['available'] else 'sold_out') if current else 'unknown'),
        }
        event_record.update({key: value for key, value in fields.items() if key in event_record})
    # Long-lived page structures must not retain old JSON-LD offers. Reuse the
    # same inventory batch as visible cards; no extra DB or supplier request.
    if root_event:
        snapshot = inventory.get(root_event, {})
        currencies = snapshot.get('currencies') or {}
        for node in ((result.get('seo') or {}).get('structured_data') or {}).get('@graph', []):
            if not str(node.get('@id', '')).endswith('#event'):
                continue
            previous = node.pop('offers', {})
            currency = previous.get('priceCurrency')
            currency = currency if currency in currencies else next(iter(currencies), '')
            price = currencies.get(currency, {})
            if snapshot.get('state') == 'live' and price.get('fees_included') and price.get('minimum_price'):
                node['offers'] = {'@type': 'AggregateOffer', 'price': price['minimum_price'],
                    'lowPrice': price['minimum_price'], 'highPrice': price.get('maximum_price') or price['minimum_price'],
                    'offerCount': price.get('listing_count') or 1, 'priceCurrency': currency,
                    'availability': 'https://schema.org/InStock', 'url': previous.get('url') or node.get('url', '')}
    stored = {}
    if fixture_prices:
        from api.models import Event
        stored = {pk: (amount, label, currency) for pk, amount, label, currency in
                  Event.objects.filter(pk__in={eid for _, eid in targets}).values_list(
                      'pk', 'price_start_from', 'price_with_symbol', 'currency')}
    symbols = {'GBP': '£', 'EUR': '€', 'USD': '$', 'AED': 'AED '}
    for extra, identifier in targets:
        snapshot = inventory.get(identifier, {})
        state = snapshot.get('state', 'unknown')
        currencies = snapshot.get('currencies', {})
        requested = str(extra.get('currency') or extra.get('currency_code') or 'GBP').upper()
        requested = {'£': 'GBP', '€': 'EUR', '$': 'USD'}.get(requested, requested)
        currency = requested if requested in currencies else next(iter(currencies), '') if len(currencies) == 1 else requested
        priced = currencies.get(currency, {})
        amount = money(priced.get('minimum_price')) if state in ('live', 'stale') else None
        extra.update(price=f"{symbols.get(currency, currency + ' ')}{amount:,.2f}" if amount else '',
            availability='available' if state == 'live' else state,
            request_ticket=state == 'sold_out', can_purchase=state in ('live', 'stale', 'unknown'),
            inventory_snapshot_id=snapshot.get('snapshot_id'), inventory_captured_at=snapshot.get('captured_at'),
            inventory_state=state, price_amount=str(amount) if amount else None,
            price_currency=currency if amount else None, fees_included=True if amount else None)
        if fixture_prices and state in ('live', 'stale', 'unknown', 'sold_out'):
            saved, label, unit = stored.get(identifier, (None, '', ''))
            # Admin displays the stored currency label first and falls back to the numeric field.
            label = label.strip()
            if label:
                match = re.fullmatch(
                    r'(?:From\s+)?(?:[A-Z]{3}|[£€$¥₹])?\s*(\d[\d,]*(?:\.\d+)?)\s*(?:[A-Z]{3}|[£€$¥₹])?',
                    label, re.IGNORECASE,
                )
                if match:
                    saved = money(match.group(1).replace(',', ''))
            positive = bool(saved and saved > 0)
            code = {'£': 'GBP', '€': 'EUR', '$': 'USD'}.get(unit, unit)
            extra.update(price=(label or f'{symbols.get(code, code)}{saved:.2f}') if positive else '',
                         price_amount=str(saved) if positive else None,
                         price_currency=code if positive else None, fees_included=None,
                         availability='available' if positive else state, request_ticket=not positive,
                         can_purchase=positive)
        # Technical counts are nullable when no successful, current snapshot exists.
        # Schema-only facts from this same batch/currency; no extra inventory reads.
        extra['seo_offer'] = ({'lowPrice': priced['minimum_price'],
            'highPrice': priced.get('maximum_price'), 'offerCount': priced.get('listing_count'),
            'priceCurrency': currency} if state == 'live' and priced.get('fees_included') else None)
        extra['ticket_summary'] = ({'ticket_count': priced.get('ticket_count')}
            if state == 'live' and priced.get('fees_included') else None)
        extra['ticket_count'] = snapshot.get('ticket_count') if state in ('live', 'stale') else None
        extra['listing_count'] = snapshot.get('listing_count') if state in ('live', 'stale') else None
    for section in result.get('sections', []):
        if section.get('key') == 'stats':
            for item in section.get('items', []):
                if item.get('slug') == 'tickets-listed' or item.get('extra', {}).get('inventory_total'):
                    total = homepage_ticket_total()
                    item.setdefault('extra', {}).update(value=total['value'], inventory_coverage=total)
    return result


def homepage_ticket_total():
    """Verified lower bound: fresh snapshots plus live local stock, never event counts.

    A snapshot includes local tickets, so events with local listings use their live
    quantity instead. This avoids double-counting and removes sold/held stock.
    Unchecked supplier inventory is not represented by a fabricated exact total.
    """
    from listings.models import Listing
    from listings.sales import available
    from cms.event_lifecycle import upcoming_events
    now = timezone.now()
    # Catalogue and listing IDs can have different MySQL collations. Materialize
    # the IDs once: bound values avoid a cross-table string comparison, and this
    # same list is needed below for the inventory cache lookup.
    ids = list(upcoming_events(now=now).values_list('event_id', flat=True))
    local = Listing.objects.filter(event_id__in=ids).exclude(event_starts_at__lte=now)
    local_event_ids = set(local.values_list('event_id', flat=True))
    total = sum(available(row) for row in local.filter(status=Listing.STATUS_ACTIVE, price__gt=0).only('id', 'quantity', 'quantity_sold'))
    latest = InventorySnapshot.objects.filter(event_id=OuterRef('event_id')).order_by('-captured_at', '-pk')
    snapshots = InventorySnapshot.objects.filter(event_id__in=ids, captured_at__gte=now-timedelta(minutes=30)).exclude(event_id__in=local_event_ids).annotate(latest_id=Subquery(latest.values('pk')[:1])).filter(pk=F('latest_id'))
    quantities = dict(snapshots.values_list('event_id', 'ticket_count'))
    # Card checks share inventory with event pages. Read their quantities without
    # firing a supplier request for every event when someone opens the homepage.
    from django.core.cache import cache
    from api.services.event_inventory import active_tickets, _summary_key
    keys = {str(eid): (f'event:inventory:v1:{eid}', _summary_key(eid)) for eid in ids if eid not in local_event_ids}
    cached = cache.get_many([key for pair in keys.values() for key in pair])
    for eid, (live_key, summary_key) in keys.items():
        live = cached.get(live_key)
        summary = cached.get(summary_key)
        if live is not None:
            quantities[eid] = sum(int(row['quantity']) for row in active_tickets(live.get('tickets', [])))
        elif summary and summary.get('checked_at', 0) >= now.timestamp()-120 and 'ticket_count' in summary:
            quantities[eid] = summary['ticket_count']
    total += sum(quantities.values())
    return {'value': f'{total:,}+' if total else '—', 'verified_quantity': total,
            'is_partial': True, 'description': 'Verified available tickets; unchecked supplier stock is excluded.'}
