"""Partner (affiliate) checkouts — e.g. Seatpick sending a buyer to
``/checkout?token=<partner token>&m_id=…&ticket_id=…&clickref=…``.

The old storefront resolved the partner token against its own ``admin_details.api_token``. 1boxV3
has a different database, so the token is resolved with SeatsBrokers instead:

    GET {SEATSBROKERS_PARTNER_DETAILS_URL}?token=<partner token>
    → {"status": 1, "partner": {"admin_id": 209, "name": "Seatpick", "status": "ACTIVE",
                                "api_key": "…"}}

A partner cart then talks to SeatsBrokers with the **partner's** api_key (listing lookup, hold,
order/create, order-history, update-attendee), so the order is booked under the partner rather
than under 1boxV3's own catalog key. The key is kept encrypted on the cart (``Cart.set_partner_api_key``)
so a paid order can still be booked / retried after the lookup cache has gone.
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache
from requests.exceptions import RequestException

from api.services.seatsbrokers import SeatsBrokersError

logger = logging.getLogger(__name__)

_TOKEN = re.compile(r'^[A-Za-z0-9_\-]{16,255}$')
_FOUND_TTL = 10 * 60      # a partner's key rarely changes
_NOT_FOUND_TTL = 2 * 60   # unknown / inactive tokens: retry soon, but don't hammer the API
_TIMEOUT_SECONDS = 10
_NOT_FOUND = '__none__'


@dataclass(frozen=True)
class Partner:
    admin_id: int
    name: str
    api_key: str


def _cache_key(token: str) -> str:
    return 'checkout:partner:' + hashlib.sha256(token.encode()).hexdigest()


def resolve_partner(token: object) -> Partner | None:
    """The active partner for a partner token, or None when the token is empty, malformed,
    unknown or the partner isn't ACTIVE. Raises SeatsBrokersError when SeatsBrokers can't be
    reached — we never silently fall back to our own key for a partner's buyer."""
    token = str(token or '').strip()
    if not token or not _TOKEN.match(token):
        return None

    key = _cache_key(token)
    cached = cache.get(key)
    if cached == _NOT_FOUND:
        return None
    if isinstance(cached, dict):
        return Partner(**cached)

    payload, status_code = _fetch_details('SEATSBROKERS_PARTNER_DETAILS_URL', token, 'partner')
    partner = _partner_from(payload)
    if partner is None:
        answered = isinstance(payload, dict) and (
            (status_code == 404 and str(payload.get('status')) == '0')  # "Partner not found"
            or (status_code == 200 and isinstance(payload.get('partner'), dict))  # inactive / no key
        )
        if not answered:
            # e.g. 422 "Invalid Token or Key is in-active" (External-Api refused our own Bearer
            # token) or 200 "route could not be found" (an External-Api build without the route).
            # Not cached, and loud: the cart goes on without the partner.
            logger.warning(
                'partner lookup did not answer (HTTP %s) at %s: %s',
                status_code, settings.SEATSBROKERS_PARTNER_DETAILS_URL, _message(payload),
            )
            return None
        logger.info('partner token not recognised (HTTP %s)', status_code)
        cache.set(key, _NOT_FOUND, _NOT_FOUND_TTL)
        return None
    cache.set(key, partner.__dict__, _FOUND_TTL)
    return partner


@dataclass(frozen=True)
class Affiliate:
    affiliate_id: int
    name: str


def resolve_affiliate(token: object) -> Affiliate | None:
    """The affiliate behind an affiliate link token (?token=…&reference=…), via External-Api
    get-affiliate-details — the old add-to-cart's check (an active affiliate_matches_setting link).
    None when the token is empty or not an active link. Raises SeatsBrokersError when the lookup
    can't be reached. An affiliate is attribution only: the cart still uses our own key."""
    token = str(token or '').strip()
    if not token or len(token) > 255:
        return None

    key = 'checkout:affiliate:' + hashlib.sha256(token.encode()).hexdigest()
    cached = cache.get(key)
    if cached == _NOT_FOUND:
        return None
    if isinstance(cached, dict):
        return Affiliate(**cached)

    payload, status_code = _fetch_details('SEATSBROKERS_AFFILIATE_DETAILS_URL', token, 'affiliate')
    ok = isinstance(payload, dict) and str(payload.get('status')) == '1'
    raw = payload.get('affiliate') if ok else None
    try:
        affiliate_id = int(raw.get('affiliate_id')) if isinstance(raw, dict) else 0
    except (TypeError, ValueError):
        affiliate_id = 0
    if affiliate_id <= 0:
        # Only the endpoint's own answer means "not an active link" (404, status 0). Anything else —
        # e.g. an External-Api build without this route, which answers 200 "route could not be
        # found" — is an unavailable lookup, so the caller keeps the affiliate fields as they came.
        if status_code == 404 and isinstance(payload, dict) and str(payload.get('status')) == '0':
            logger.info('affiliate token not recognised')
            cache.set(key, _NOT_FOUND, _NOT_FOUND_TTL)
            return None
        raise SeatsBrokersError(f'affiliate lookup failed: HTTP {status_code} {str(payload)[:200]}')
    name = str(raw.get('company_name') or '').strip() or str(raw.get('name') or '').strip()
    affiliate = Affiliate(affiliate_id=affiliate_id, name=name[:255])
    cache.set(key, affiliate.__dict__, _FOUND_TTL)
    return affiliate


def _fetch_details(url_setting: str, token: str, label: str) -> tuple[object, int]:
    """GET <url>?token=… on External-Api → (JSON payload or None, HTTP status). Raises
    SeatsBrokersError when it can't be reached or refuses our own Bearer token."""
    url = getattr(settings, url_setting, '')
    if not url:
        raise SeatsBrokersError(f'{url_setting} is not configured.')
    try:
        response = requests.get(
            url,
            params={'token': token},
            headers={'Accept': 'application/json', 'Authorization': f'Bearer {_lookup_bearer()}'},
            timeout=_TIMEOUT_SECONDS,
        )
    except RequestException as exc:
        raise SeatsBrokersError(f'{label} lookup failed: {exc}') from exc
    # 401/403 = our own Bearer token was refused — a config problem, not an unknown token.
    if response.status_code in (401, 403) or response.status_code >= 500:
        raise SeatsBrokersError(f'{label} lookup failed: {response.status_code} {response.text[:200]}')
    try:
        return response.json(), response.status_code
    except ValueError:
        return None, response.status_code


def _message(payload: object) -> str:
    """External-Api's error text: {"message": …} or the auth middleware's {"results": {"message": …}}."""
    if isinstance(payload, dict):
        results = payload.get('results')
        text = payload.get('message') or (results.get('message') if isinstance(results, dict) else '')
        if text:
            return str(text)[:200]
    return str(payload)[:200]


def _lookup_bearer() -> str:
    """Our own SeatsBrokers token for get-partner-details (it answers "Invalid Bearer Token"
    without one): SEATSBROKERS_PARTNER_DETAILS_TOKEN when set (e.g. the live key while the
    catalog connection points at the sandbox), else the catalog connection's token."""
    explicit = getattr(settings, 'SEATSBROKERS_PARTNER_DETAILS_TOKEN', '')
    if explicit:
        return explicit
    from api.models import ApiConnection

    connection = ApiConnection.objects.filter(key='seatsbrokers', enabled=True).first()
    try:
        bearer = connection.get_token() if connection else ''
    except Exception as exc:  # cryptography InvalidToken: saved under another SECRET_KEY
        raise SeatsBrokersError(
            'The catalog API token can\'t be decrypted — save it again in Admin > Advanced > Config.'
        ) from exc
    if not bearer:
        raise SeatsBrokersError('No SeatsBrokers token for the partner lookup.')
    return bearer


def _partner_from(payload: object) -> Partner | None:
    if not isinstance(payload, dict) or str(payload.get('status')) != '1':
        return None
    raw = payload.get('partner')
    if not isinstance(raw, dict):
        return None
    if str(raw.get('status') or '').upper() != 'ACTIVE':
        return None
    api_key = str(raw.get('api_key') or '').strip()
    try:
        admin_id = int(raw.get('admin_id'))
    except (TypeError, ValueError):
        return None
    if not api_key or admin_id <= 0:
        return None
    # The partner site's name ("Footballticket.club") over the contact's name ("Football"); older
    # External-Api builds don't send company_name.
    name = str(raw.get('company_name') or '').strip() or str(raw.get('name') or '').strip()
    return Partner(admin_id=admin_id, name=name[:255], api_key=api_key)


def cart_api_key(cart) -> str | None:
    """The partner api_key a cart must use with SeatsBrokers, or None for our own key."""
    return (cart.get_partner_api_key() or None) if cart is not None else None


def booking_api_key(booking) -> str | None:
    from checkout.models import Cart

    return cart_api_key(Cart.objects.filter(pk=booking.cart_id).first())


def make_client(client_class, api_key: str | None):
    """``client_class(token=api_key)`` for a partner, ``client_class()`` otherwise. The caller
    passes its own module's SeatsBrokersClient (so tests can patch it per module)."""
    return client_class(token=api_key) if api_key else client_class()
