"""Cart / hold service — phase 1 of checkout (see the storefront's doc/checkout-plan.md).

Buy Now → ``create_cart``: validate the request, check the quantity against the listing's split
rule and save a ``pending`` ``Cart`` with everything the checkout page shows (price estimated from
the listing). Nothing is held yet. The event + listing normally arrive with the request — the
storefront has just loaded them for the event page, so no SeatsBrokers call is needed (each takes
3–6 s); without them they are read from SeatsBrokers here.

Checkout page load → ``refresh_attendee_fields``: which attendee details the event needs
(SeatsBrokers attendee-post, by event id) when the admin switch asks for them
(``checkout_asks_attendees``). No fields → the checkout skips the attendee step.

Checkout step 1 → ``save_details_and_hold``: validate the contact details, save them and place
the 10-minute SeatsBrokers hold (again, if an earlier hold ran out). The hold confirms the price;
alongside it, a storefront-supplied snapshot is replaced with SeatsBrokers' own copy.

Checkout step 2 → ``save_attendees``: validate one set of attendee details per ticket.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils import timezone

from api.services.seatsbrokers import (
    SeatsBrokersClient,
    SeatsBrokersError,
    SeatsBrokersRejected,
    parse_api_datetime,
)
from api.models import Event
from checkout.models import Cart
from checkout import onebox
from checkout.partners import Partner, cart_api_key, make_client, resolve_affiliate, resolve_partner

logger = logging.getLogger(__name__)

_SOURCE_ID = re.compile(r'^[0-9a-f]{32}$')
# A snapshot is one event + one listing; anything much bigger isn't one.
_MAX_SNAPSHOT_BYTES = 40_000
_DIALING_CODE = re.compile(r'^\+\d{1,4}$')
_MOBILE = re.compile(r'^\d{6,14}$')
_PERSON_NAME = re.compile(r"^[^\W\d_]+(?:[\s'.-]+[^\W\d_]+)*\.?$")
# Placeholder names the old storefront also refused.
_PLACEHOLDER_NAMES = {'attendee', 'atendee', 'attende', 'attendees', 'test', 'guest', 'name'}

# Attendee fields change rarely; one SeatsBrokers call per event per window is plenty.
ATTENDEE_FIELDS_TTL = timedelta(minutes=15)

_ATTENDEE_LABELS = {
    'first_name': 'First name',
    'last_name': 'Last name',
    'full_name': 'Full name',
    'name': 'Full name',
    'email': 'Email',
    'dob': 'Date of birth',
    'date_of_birth': 'Date of birth',
    'phone': 'Phone number',
    'mobile': 'Mobile number',
    'passport': 'Passport number',
    'passport_number': 'Passport number',
    'nationality': 'Nationality',
    'gender': 'Gender',
    'address': 'Address',
    'city': 'City',
    'country': 'Country',
    'postcode': 'Postcode',
}
MAX_QUANTITY = 50

# ticket_details / listing_note ticket_type values
_NOTE_RESTRICTION = 1
_NOTE_BENEFIT = 2
_NOTE_SEATING = 3

_ATTRIBUTION_FIELDS = {
    'partner_token': 255,
    'click_ref': 255,
    'affiliate_token': 255,
    'affiliate_utm_medium': 255,
    'affiliate_utm_content': 255,
    'reference_url': 1024,
    'checkout_url': 1024,
}


class CartUnavailable(Exception):
    """The tickets can't be held (sold out, removed, quantity no longer available). The message
    is customer-facing."""


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


_NUMERIC_ID = re.compile(r'^[1-9][0-9]{0,18}$')


def _clean_id(value: object, field: str) -> str:
    """A SeatsBrokers id (32 hex). The numeric ids of partner links (the old storefront's m_id /
    ticket s_no, base64-decoded by the storefront) are accepted too: SeatsBrokers' id is md5 of
    the number (event 12324 → 0433e3038e208089eb74b7d9c8f5725f)."""
    text = str(value or '').strip().lower()
    if _NUMERIC_ID.match(text):
        text = hashlib.md5(text.encode()).hexdigest()
    if not _SOURCE_ID.match(text):
        raise ValidationError({field: ['Enter a valid id.']})
    return text


def _clean_quantity(value: object) -> int:
    try:
        quantity = int(value)
    except (TypeError, ValueError):
        raise ValidationError({'quantity': ['Enter a valid number of tickets.']}) from None
    if quantity < 1 or quantity > MAX_QUANTITY:
        raise ValidationError({'quantity': [f'Quantity must be between 1 and {MAX_QUANTITY}.']})
    return quantity


def _money(value: Any) -> Decimal:
    try:
        return Decimal(str(value)).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal('0.00')


def _clean_text(value: Any) -> str:
    text = str(value or '').strip()
    return '' if text.upper() == 'N/A' else text


def _ticket_notes(ticket: dict) -> list[dict]:
    raw = ticket.get('ticket_details') or ticket.get('listing_note') or []
    return [note for note in raw if isinstance(note, dict) and note.get('ticket_name')]


def ticket_snapshot(ticket: dict) -> dict:
    """What the checkout shows about a listing (mirrors the storefront's listing adapter)."""
    notes = _ticket_notes(ticket)

    def names(kind: int) -> list[str]:
        return [str(note['ticket_name']).strip() for note in notes if note.get('ticket_type') == kind]

    restrictions = [
        str(note['ticket_name']).strip()
        for note in notes
        if note.get('ticket_type') not in (_NOTE_BENEFIT, _NOTE_SEATING)
    ]
    restriction_text = _clean_text(ticket.get('restriction')) if ticket.get('restricted') else ''
    if restriction_text and restriction_text not in restrictions:
        restrictions.append(restriction_text)
    seating = names(_NOTE_SEATING)

    return {
        'ticket_id': str(ticket.get('ticket_id') or ''),
        'category': _clean_text(ticket.get('seat_category')),
        'category_id': ticket.get('category'),
        'block': _clean_text(ticket.get('block_name')),
        'row': _clean_text(ticket.get('row')),
        'ticket_type': _clean_text(ticket.get('ticket_type_name')),
        'split_type': _clean_text(ticket.get('split_type_name')),
        'split_list': [int(n) for n in ticket.get('split_list') or [] if str(n).isdigit()],
        'seat_arrangement': seating[0] if seating else '',
        'restrictions': restrictions,
        'benefits': names(_NOTE_BENEFIT),
        'unit_price': str(_money(ticket.get('price'))),
        'currency': str(ticket.get('currency_code') or ''),
        'block_color': ticket.get('block_color') or '',
    }


def event_snapshot(event: dict) -> dict:
    keys = (
        'event_id', 'match_name', 'tournament_name', 'category_name', 'event_type',
        'match_date', 'match_time', 'stadium_name', 'city_name', 'country_name',
        'team_name_a', 'team_name_b', 'team_image_a', 'team_image_b', 'bg_image',
    )
    return {key: event.get(key) or '' for key in keys}


def _attendee_key(raw: str) -> str:
    key = re.sub(r'[^a-z0-9]+', '_', raw.strip().lower()).strip('_')
    return 'dob' if key in ('dob', 'date_of_birth', 'birth_date', 'birthdate') else key


def _attendee_input_type(key: str, raw_type: str) -> str:
    if key == 'dob':
        return 'date'
    raw_type = (raw_type or '').lower()
    if raw_type in ('email', 'date', 'tel', 'number'):
        return raw_type
    if key == 'email':
        return 'email'
    if key in ('phone', 'mobile', 'phone_number', 'mobile_number'):
        return 'tel'
    return 'text'


def attendee_fields(rows: list[dict]) -> list[dict]:
    """Active attendee form fields, e.g.
    {"key": "first_name", "label": "First name", "input_type": "text", "required": false}.
    ``key`` is what SeatsBrokers calls the field (``dob`` normalised), used again for update-attendee."""
    fields: list[dict] = []
    seen: set[str] = set()
    for row in rows:
        raw = str(row.get('attendee_form_field') or '').strip()
        if str(row.get('status')) != '1' or not raw:
            continue
        key = _attendee_key(raw)
        if not key or key in seen:
            continue
        seen.add(key)
        fields.append({
            'key': key,
            'label': _ATTENDEE_LABELS.get(key) or key.replace('_', ' ').capitalize(),
            'input_type': _attendee_input_type(key, str(row.get('input_type') or '')),
            'required': str(row.get('isrequired')) == '1',
        })
    return fields


def _fetch_event_data(
    event_id: str, locale: str, api_key: str | None = None
) -> tuple[dict | None, list[dict]]:
    """Event and its listings, fetched in parallel (the sandbox takes a few seconds per call).
    Each call gets its own client: requests.Session isn't thread-safe. Attendee fields are
    fetched separately, when the checkout page loads (``refresh_attendee_fields``).
    ``api_key``: a partner's key, so the listing is read as that partner sees it."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        event_future = pool.submit(lambda: make_client(SeatsBrokersClient, api_key).get_event(event_id, lang=locale))
        tickets_future = pool.submit(lambda: make_client(SeatsBrokersClient, api_key).get_event_tickets(event_id))
        return event_future.result(), tickets_future.result()


def create_cart(
    payload: dict,
    *,
    user=None,
    ip_address: str | None = None,
    locale: str = 'en',
) -> tuple[Cart, str]:
    """Open a pending cart (nothing held yet). Returns the cart and its access token (only ever
    returned here; the database keeps a hash).

    Raises ValidationError (bad input), CartUnavailable (SeatsBrokers said no) or
    SeatsBrokersError (SeatsBrokers unreachable)."""
    event_id = _clean_id(payload.get('event_id'), 'event_id')
    from cms.event_lifecycle import require_purchasable
    from cms.editorial import EditorialError
    try: require_purchasable(event_id)
    except EditorialError as exc: raise CartUnavailable(str(exc)) from exc
    ticket_id = _clean_id(payload.get('ticket_id'), 'ticket_id')
    quantity = _clean_quantity(payload.get('quantity'))
    locale = (locale or 'en')[:8]

    from listings import sales  # customer listings sit next to SeatsBrokers tickets

    listing = sales.listing_for_ticket(ticket_id, event_id)
    if listing is not None:
        return _create_listing_cart(payload, listing, quantity, user=user, ip_address=ip_address, locale=locale)

    # Partner checkout: the cart holds and books with the partner's own api_key, not ours. As in the
    # old storefront's add-to-cart, an affiliate link wins: with an affiliate_token the partner
    # token is only recorded, not used.
    attribution = _attribution(payload)
    partner = None if attribution['affiliate_token'] else resolve_partner(payload.get('partner_token'))

    # A recognised partner or affiliate buyer checks out on the 1Boxoffice storefront API, which
    # works out the partner fee and commission (checkout/onebox.py). Everyone else stays here.
    if onebox.enabled() and (partner or attribution.get('affiliate_id')):
        return onebox.create_cart(
            payload, event_id=event_id, ticket_id=ticket_id, quantity=quantity, attribution=attribution,
            partner=partner, user=user, ip_address=ip_address, locale=locale,
        )

    supplied = _supplied_snapshot(payload, event_id, ticket_id)
    if supplied:
        event, ticket = supplied
    else:
        event, tickets = _fetch_event_data(event_id, locale, partner.api_key if partner else None)
        # SeatsBrokers' event lookup can come back empty (on 2026-10-05 the sandbox ignored the
        # event_id filter); our synced catalog has the same names / date / venue.
        event = event or _catalog_event_snapshot(event_id)
        if event is None:
            raise CartUnavailable('This event is no longer on sale.')
        ticket = next((row for row in tickets if str(row.get('ticket_id')) == ticket_id), None)
        if ticket is None:
            raise CartUnavailable('These tickets are no longer available.')

    split_list = ticket_snapshot(ticket)['split_list']
    if split_list and quantity not in split_list:
        options = ', '.join(str(n) for n in split_list)
        raise ValidationError({'quantity': [f'These tickets can be bought in quantities of {options}.']})

    token = secrets.token_urlsafe(32)
    cart = Cart.objects.create(
        access_token_hash=hash_token(token),
        user=user if getattr(user, 'is_authenticated', False) else None,
        event_id=event_id,
        ticket_id=ticket_id,
        quantity=quantity,
        currency=str(ticket.get('currency_code') or ''),
        supplier_price=_estimated_price(ticket, quantity),
        event_snapshot=event_snapshot(event),
        ticket_snapshot=ticket_snapshot(ticket),
        snapshot_verified=not supplied,
        locale=locale,
        ip_address=ip_address or None,
        **attribution,
        **_partner_fields(partner),
        **_source_refs(payload),
    )
    if partner:
        cart.set_partner_api_key(partner.api_key)
        cart.save(update_fields=['partner_api_key_encrypted', 'updated_at'])
    return cart, token


def _attribution(payload: dict) -> dict:
    """The cart's partner / affiliate fields from Buy Now. As the old add-to-cart did, an
    affiliate token is checked (External-Api get-affiliate-details): an active link adds the
    affiliate's id and name; an unknown one drops click_ref. If the lookup can't be reached the
    checkout goes on with the raw fields — an affiliate never changes the key or the price."""
    attribution = {
        field: str(payload.get(field) or '').strip()[:max_length]
        for field, max_length in _ATTRIBUTION_FIELDS.items()
    }
    if attribution['affiliate_token']:
        try:
            affiliate = resolve_affiliate(attribution['affiliate_token'])
        except SeatsBrokersError as exc:
            logger.warning('affiliate lookup unavailable, keeping the raw affiliate fields: %s', exc)
        else:
            if affiliate:
                attribution.update(affiliate_id=affiliate.affiliate_id, affiliate_name=affiliate.name)
            else:
                attribution['click_ref'] = ''
    return attribution


def _source_refs(payload: dict) -> dict:
    """The numeric (live-site) ids a partner link carried, kept for matching against the live system."""
    refs = {}
    for field, key in (('event_id', 'source_event_ref'), ('ticket_id', 'source_ticket_ref')):
        text = str(payload.get(field) or '').strip()
        if _NUMERIC_ID.match(text):
            refs[key] = text
    return refs


def _partner_fields(partner: Partner | None) -> dict:
    return {'partner_id': partner.admin_id, 'partner_name': partner.name} if partner else {}


def _create_listing_cart(payload: dict, listing, quantity: int, *, user, ip_address, locale) -> tuple[Cart, str]:
    """Buy Now on a customer listing: everything comes from our own database (no SeatsBrokers)."""
    from listings import sales

    ticket = sales.public_ticket(listing)
    if not ticket['split_list']:
        raise CartUnavailable('These tickets are no longer available.')
    if quantity not in ticket['split_list']:
        options = ', '.join(str(n) for n in ticket['split_list'])
        raise ValidationError({'quantity': [f'These tickets can be bought in quantities of {options}.']})
    token = secrets.token_urlsafe(32)
    attribution = _attribution(payload)
    cart = Cart.objects.create(
        access_token_hash=hash_token(token),
        user=user if getattr(user, 'is_authenticated', False) else None,
        source=Cart.SOURCE_LISTING,
        event_id=listing.event_id,
        ticket_id=listing.pk.hex,
        quantity=quantity,
        currency=listing.currency,
        supplier_price=sales.price_for(listing, quantity),
        event_snapshot=_catalog_event_snapshot(listing.event_id) or listing.event_snapshot,
        ticket_snapshot=ticket_snapshot(ticket),
        snapshot_verified=True,
        locale=locale,
        ip_address=ip_address or None,
        **attribution,
    )
    return cart, token


def _supplied_snapshot(payload: dict, event_id: str, ticket_id: str) -> tuple[dict, dict] | None:
    """The SeatsBrokers event + listing the storefront sent with Buy Now (``snapshot.event`` /
    ``snapshot.ticket``, as returned by SeatsBrokers), when they are for this event and ticket.

    It only feeds what the checkout page *shows* before the hold: the hold itself confirms price
    and availability with SeatsBrokers, and ``_verify_snapshot`` then replaces this copy."""
    snapshot = payload.get('snapshot')
    if not isinstance(snapshot, dict):
        return None
    event, ticket = snapshot.get('event'), snapshot.get('ticket')
    if not isinstance(event, dict) or not isinstance(ticket, dict):
        return None
    if str(event.get('event_id')) != event_id or str(ticket.get('ticket_id')) != ticket_id:
        return None
    try:
        if len(json.dumps(snapshot)) > _MAX_SNAPSHOT_BYTES:
            return None
    except (TypeError, ValueError):
        return None
    return event, ticket


def _verified_ticket_snapshot(event_id: str, ticket_id: str, api_key: str | None = None) -> dict | None:
    """The listing as SeatsBrokers has it now (as the partner sees it, for a partner cart), or
    None if it couldn't be read. One call (the ticket list), so it takes about as long as the
    hold it runs alongside."""
    try:
        tickets = make_client(SeatsBrokersClient, api_key).get_event_tickets(event_id)
    except SeatsBrokersError as exc:
        logger.warning('ticket snapshot verification failed for event %s: %s', event_id, exc)
        return None
    ticket = next((row for row in tickets if str(row.get('ticket_id')) == ticket_id), None)
    return ticket_snapshot(ticket) if ticket else None


def _catalog_event_snapshot(event_id: str) -> dict | None:
    """The event from our own synced catalog (``events`` table), when it's there — an instant,
    trusted source for the names / date / venue shown at checkout."""
    event = Event.objects.select_related('seo_lifecycle').filter(pk=event_id).first()
    if event is None or not event.match_name:
        return None
    from cms.event_lifecycle import effective_start
    start=effective_start(event)
    return {
        'event_id': event.event_id,
        'match_name': event.match_name,
        'bg_image': event.bg_image or '',
        'tournament_name': event.tournament_name,
        'category_name': event.category_name,
        'event_type': event.event_type,
        # Stored as the venue's wall time tagged UTC (see parse_api_datetime) → print it back as such.
        'match_date': start.astimezone(dt_timezone.utc).strftime('%Y-%m-%d %H:%M:%S') if start else '',
        'match_time': event.match_time,
        'stadium_name': event.stadium_name,
        'city_name': event.city_name,
        'country_name': event.country_name,
        'team_name_a': event.team_name_a,
        'team_name_b': event.team_name_b,
        'team_image_a': event.team_image_a,
        'team_image_b': event.team_image_b,
    }


def _estimated_price(ticket: dict, quantity: int) -> dict:
    """Price before the hold, from the listing: face price and the per-ticket payable amount
    (price + fees). The hold returns the confirmed figures."""
    unit = _money(ticket.get('price'))
    payable = ticket.get('payable_price') if isinstance(ticket.get('payable_price'), dict) else {}
    unit_payable = _money(payable.get('amount')) if payable.get('amount') is not None else unit
    ticket_amount = unit * quantity
    total = max(unit_payable * quantity, ticket_amount)
    return {
        'ticket_quantity': quantity,
        'ticket_amount': str(ticket_amount),
        'tax_fees': str(total - ticket_amount),
        'delivery_fee': '0.00',
        'total': str(total),
        'currency': str(ticket.get('currency_code') or ''),
    }


def _clean_details(payload: dict) -> dict:
    errors: dict[str, list[str]] = {}

    def text(field: str, max_length: int, label: str) -> str:
        value = str(payload.get(field) or '').strip()
        if not value:
            errors[field] = [f'{label} is required.']
        elif len(value) > max_length:
            errors[field] = [f'{label} must be at most {max_length} characters.']
        return value

    first_name = text('first_name', 100, 'First name')
    last_name = text('last_name', 100, 'Last name')
    email = str(payload.get('email') or '').strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        errors['email'] = ['Enter a valid email address.']
    dialing_code = str(payload.get('dialing_code') or '').strip()
    if not _DIALING_CODE.match(dialing_code):
        errors['dialing_code'] = ['Choose a country code.']
    mobile = re.sub(r'[\s-]', '', str(payload.get('mobile') or ''))
    if not _MOBILE.match(mobile):
        errors['mobile'] = ['Enter a valid mobile number.']
    if payload.get('terms_accepted') is not True:
        errors['terms_accepted'] = ['Please accept the Terms & Conditions to continue.']
    if errors:
        raise ValidationError(errors)
    return {
        'first_name': first_name,
        'last_name': last_name,
        'email': email,
        'dialing_code': dialing_code,
        'mobile': mobile,
        'newsletter': payload.get('newsletter') is True,
    }


def save_details_and_hold(cart: Cart, payload: dict, *, user=None) -> Cart:
    """Checkout step 1: save the contact details, then hold the tickets for 10 minutes. A cart
    that is still held keeps its hold (and timer); a pending or expired one is held (again).

    Raises ValidationError (bad details), CartUnavailable (hold refused — the details are still
    saved) or SeatsBrokersError (SeatsBrokers unreachable)."""
    from cms.event_lifecycle import require_purchasable
    from cms.editorial import EditorialError
    try: require_purchasable(cart.event_id)
    except EditorialError as exc: raise CartUnavailable(str(exc)) from exc
    if cart.status in (Cart.STATUS_RELEASED, Cart.STATUS_CONVERTED):
        raise CartUnavailable('This checkout has been closed. Please pick your tickets again.')

    details = _clean_details(payload)
    for field, value in details.items():
        setattr(cart, field, value)
    cart.terms_accepted_at = cart.terms_accepted_at or timezone.now()
    if cart.user_id is None and getattr(user, 'is_authenticated', False):
        cart.user = user
    cart.save()

    if cart.effective_status == Cart.STATUS_ACTIVE:
        return cart  # still held — keep the running timer

    if cart.source == Cart.SOURCE_LISTING:
        from listings import sales

        sales.reserve(cart)  # holds the quantity in our own database (raises CartUnavailable)
        return cart

    if cart.source == Cart.SOURCE_ONEBOX:
        return onebox.checkout_step(cart)  # 1Boxoffice creates the booking (partner fee included)

    # While the hold is being placed, replace a storefront-supplied snapshot with trusted copies:
    # the listing from SeatsBrokers (in parallel with the hold, so step 1 isn't slower) and the
    # event from our own catalog. If the listing can't be re-read the cart stays unverified.
    pool = ThreadPoolExecutor(max_workers=1)
    verification = (
        None
        if cart.snapshot_verified
        else pool.submit(_verified_ticket_snapshot, cart.event_id, cart.ticket_id, cart_api_key(cart))
    )
    try:
        # A partner cart is held with the partner's key, so its order/create later matches.
        hold = make_client(SeatsBrokersClient, cart_api_key(cart)).hold_tickets(cart.ticket_id, cart.quantity)
    except SeatsBrokersRejected as exc:
        raise CartUnavailable(str(exc)) from exc
    finally:
        pool.shutdown(wait=False)

    verified_ticket = verification.result() if verification else None
    if verified_ticket:
        cart.ticket_snapshot = verified_ticket
        cart.event_snapshot = _catalog_event_snapshot(cart.event_id) or cart.event_snapshot
        cart.snapshot_verified = True

    price = hold.get('price') if isinstance(hold.get('price'), dict) else {}
    now = timezone.now()
    cart.hold_id = str(hold['hold_id'])
    cart.hold_expires_at = parse_api_datetime(hold.get('expiry')) or (now + timedelta(minutes=10))
    cart.held_at = now
    cart.status = Cart.STATUS_ACTIVE
    cart.price_confirmed = True
    cart.currency = str(price.get('currency') or cart.currency)
    cart.supplier_price = {
        'ticket_quantity': price.get('ticket_quantity', cart.quantity),
        'ticket_amount': str(_money(price.get('ticket_amount'))),
        'tax_fees': str(_money(price.get('tax_fees'))),
        'delivery_fee': str(_money(price.get('delivery_fee'))),
        'total': str(_money(price.get('total'))),
        'currency': str(price.get('currency') or cart.currency),
    }
    cart.save()
    return cart


def checkout_asks_attendees(event_id: str) -> bool:
    """The admin switch (Tournament / Event ``checkout_attendees``): attendee details are asked at
    checkout only when it's on, as on the old storefront, whatever fields SeatsBrokers lists."""
    from api.models import Event

    event = Event.objects.filter(pk=event_id).select_related('tournament').first()
    return bool(event and event.asks_checkout_attendees())


def refresh_attendee_fields(cart: Cart) -> list[dict]:
    """The event's attendee fields (SeatsBrokers attendee-post by event id), kept on the cart and
    cached per event for ATTENDEE_FIELDS_TTL; none when the admin switch is off for the event
    (checkout then has no attendee step). Raises SeatsBrokersError when SeatsBrokers is down."""
    now = timezone.now()
    if cart.source == Cart.SOURCE_ONEBOX:
        # 1Boxoffice's own attendee settings: its booking needs what its admin asks for.
        if cart.attendee_fields_checked_at and now - cart.attendee_fields_checked_at < ATTENDEE_FIELDS_TTL:
            return cart.attendee_fields
        cart.attendee_fields = onebox.attendee_fields(cart)
        cart.attendee_fields_checked_at = now
        cart.save(update_fields=['attendee_fields', 'attendee_fields_checked_at', 'updated_at'])
        return cart.attendee_fields
    if not checkout_asks_attendees(cart.event_id):
        if cart.attendee_fields or not cart.attendee_fields_checked_at:
            cart.attendee_fields = []
            cart.attendee_fields_checked_at = now
            cart.save(update_fields=['attendee_fields', 'attendee_fields_checked_at', 'updated_at'])
        return []
    if cart.attendee_fields_checked_at and now - cart.attendee_fields_checked_at < ATTENDEE_FIELDS_TTL:
        return cart.attendee_fields
    cache_key = f'checkout:attendee-fields:{cart.event_id}'
    fields = cache.get(cache_key)
    if fields is None:
        fields = attendee_fields(SeatsBrokersClient().get_attendee_fields(cart.event_id))
        cache.set(cache_key, fields, int(ATTENDEE_FIELDS_TTL.total_seconds()))
    cart.attendee_fields = fields
    cart.attendee_fields_checked_at = now
    cart.save(update_fields=['attendee_fields', 'attendee_fields_checked_at', 'updated_at'])
    return fields


def _clean_attendee_value(field: dict, raw: Any) -> tuple[str, str | None]:
    """(cleaned value, error message or None) for one attendee field."""
    key, label = field['key'], field['label']
    value = re.sub(r'\s+', ' ', str(raw or '')).strip()
    if not value:
        return '', (f'{label} is required.' if field['required'] else None)
    if len(value) > 255:
        return value, f'{label} is too long.'
    if field['input_type'] == 'email':
        try:
            validate_email(value)
        except ValidationError:
            return value, 'Enter a valid email address.'
        return value.lower(), None
    if key == 'dob':
        try:
            born = datetime.strptime(value, '%Y-%m-%d').date()
        except ValueError:
            return value, 'Enter a valid date of birth.'
        today = timezone.localdate()
        if born >= today or born.year < 1900:
            return value, 'Enter a valid date of birth.'
        return born.isoformat(), None
    if key in ('first_name', 'last_name', 'full_name', 'name'):
        if value.lower() in _PLACEHOLDER_NAMES or not _PERSON_NAME.match(value):
            return value, f'Enter a real {label.lower()} (letters only).'
    return value, None


def save_attendees(cart: Cart, payload: dict) -> Cart:
    """Checkout step 2: one set of attendee details per ticket, checked against the event's fields.
    The tickets must still be held. Raises ValidationError / CartUnavailable (hold expired) /
    SeatsBrokersError (fields couldn't be loaded)."""
    if cart.effective_status != Cart.STATUS_ACTIVE:
        raise CartUnavailable('Your reservation has expired. Reserve the tickets again to continue.')
    fields = refresh_attendee_fields(cart)
    rows = payload.get('attendees')
    if not isinstance(rows, list) or len(rows) != cart.quantity:
        raise ValidationError({'attendees': [f'Enter details for all {cart.quantity} tickets.']})

    errors: dict[str, list[str]] = {}
    cleaned: list[dict] = []
    for index, row in enumerate(rows):
        row = row if isinstance(row, dict) else {}
        attendee = {}
        for field in fields:
            value, error = _clean_attendee_value(field, row.get(field['key']))
            attendee[field['key']] = value
            if error:
                errors[f"{index}.{field['key']}"] = [error]
        cleaned.append(attendee)
    if errors:
        raise ValidationError(errors)

    if cart.source == Cart.SOURCE_ONEBOX:
        onebox.save_attendees(cart, cleaned)  # update-nominee on the 1Boxoffice booking
    cart.attendees = cleaned
    cart.attendees_saved_at = timezone.now()
    cart.save(update_fields=['attendees', 'attendees_saved_at', 'updated_at'])
    return cart


def find_cart(cart_id, *, token: str = '', user=None) -> Cart | None:
    """The cart, when the caller may see it: the right access token, or the owning customer."""
    cart = Cart.objects.filter(pk=cart_id).first()
    if cart is None:
        return None
    if token and secrets.compare_digest(cart.access_token_hash, hash_token(token)):
        if getattr(user, 'is_authenticated', False) and cart.user_id is None:
            from checkout.ownership import attach_cart_to_customer
            cart = attach_cart_to_customer(cart.pk, user)
        return cart
    if cart.user_id and getattr(user, 'is_authenticated', False) and cart.user_id == user.pk:
        return cart
    return None


def release_cart(cart: Cart) -> Cart:
    """Customer left checkout. SeatsBrokers has no release call — the hold lapses on its own."""
    if cart.status in (Cart.STATUS_PENDING, Cart.STATUS_ACTIVE):
        if cart.source == Cart.SOURCE_ONEBOX and not cart.onebox_payment_started_at:
            onebox.release(cart)  # delete-cart on 1Boxoffice (best effort)
        from api.services.inventory_invalidation import invalidate_event_inventory
        invalidate_event_inventory(cart.event_id)
        cart.status = Cart.STATUS_RELEASED
        cart.save(update_fields=['status', 'updated_at'])
    return cart


def _price_branch(cart: Cart, booking_protect_price: Decimal) -> dict:
    price = cart.supplier_price or {}
    ticket_price = _money(price.get('ticket_amount'))
    tax_fees = _money(price.get('tax_fees'))
    delivery_fee = _money(price.get('delivery_fee'))
    return {
        'ticket_price': str(ticket_price),
        'tax_fees': str(tax_fees),
        'delivery_fee': str(delivery_fee),
        'booking_protect_price': str(booking_protect_price),
        'payment_price': str(ticket_price + tax_fees + delivery_fee + booking_protect_price),
        'payment_currency': cart.currency,
    }


def cart_payload(cart: Cart) -> dict:
    """GET /api/cart/<id>/ — the checkout page's data (names follow the old get-cart-data)."""
    event_data = dict(cart.event_snapshot or {})
    # Resolve artwork separately so existing carts gain the current catalogue image.
    image = Event.objects.filter(pk=cart.event_id).values_list('bg_image', flat=True).first()
    event_data['bg_image'] = image or event_data.get('bg_image', '')
    status = cart.effective_status
    seconds_left = (
        max(0, int((cart.hold_expires_at - timezone.now()).total_seconds())) if cart.is_held else 0
    )
    quantity = cart.quantity or 1
    ticket_amount = _money((cart.supplier_price or {}).get('ticket_amount'))
    # Refund protection (XCover): offered on step 1, so quoted before the hold (estimated price) and
    # again if the hold confirms a different price. No offer → not shown.
    from checkout import refund_protection  # avoid an import cycle

    offer = (refund_protection.ensure_quote(cart)
             if status in (Cart.STATUS_PENDING, Cart.STATUS_ACTIVE) else None)
    premium = _money(offer['premium']) if offer else Decimal('0.00')
    return {
        'cart_id': str(cart.id),
        'status': status,
        # Set once payment has started; a converted cart's order is shown on the confirmation page.
        'booking_no': (
            (cart.onebox_booking_no or None) if cart.source == Cart.SOURCE_ONEBOX and cart.onebox_payment_started_at
            else getattr(getattr(cart, 'booking', None), 'booking_no', None)
        ),
        # Set once the tickets are held (after checkout step 1).
        'held': cart.is_held,
        'expires_at': cart.hold_expires_at.isoformat().replace('+00:00', 'Z') if cart.is_held else None,
        'seconds_left': seconds_left if status == Cart.STATUS_ACTIVE else 0,
        'contact': {
            'first_name': cart.first_name,
            'last_name': cart.last_name,
            'email': cart.email,
            'dialing_code': cart.dialing_code,
            'mobile': cart.mobile,
            'newsletter': cart.newsletter,
            'terms_accepted': cart.terms_accepted_at is not None,
        },
        'quantity': cart.quantity,
        'currency': cart.currency,
        'event': event_data,
        'ticket': cart.ticket_snapshot,
        'attendee': {
            # None until the checkout page has checked the event's attendee fields.
            'checked': cart.attendee_fields_checked_at is not None,
            'fields': cart.attendee_fields if cart.attendee_fields_checked_at else None,
            'required': bool(cart.attendee_fields) if cart.attendee_fields_checked_at else None,
            'attendees': cart.attendees,
        },
        'price_details': {
            # False until the hold returns SeatsBrokers' confirmed price.
            'confirmed': cart.price_confirmed,
            'currency': cart.currency,
            'unit_price': str((ticket_amount / quantity).quantize(Decimal('0.01'))),
            # Refund protection: offered only while premium_id is set (the InsuranceHub offering id).
            'premium_id': offer['id'] if offer else None,
            'booking_protected_content': (
                refund_protection.content_html(offer, f'{cart.currency} {premium}') if offer else ''
            ),
            'premium_terms': (offer.get('terms_url') or None) if offer else None,
            'without_booking_protect': _price_branch(cart, Decimal('0.00')),
            'with_booking_protect': _price_branch(cart, premium),
        },
    }
