from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone as std_timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Iterator

import requests
from urllib3.util import Timeout
from requests.exceptions import RequestException
from django.utils import timezone


class SeatsBrokersError(Exception):
    def __init__(self, message, *, status_code=None):
        super().__init__(message)
        self.status_code = status_code


class SeatsBrokersRejected(SeatsBrokersError):
    """The API refused a booking call (HTTP 423), e.g. "Tickets must be purchased in pairs".
    The message is SeatsBrokers' own and safe to show to the customer."""


# The API answers 423 both for "no matches" on list endpoints and for rejected booking calls.
_REJECTED_STATUS = 423
# Checkout calls run while a customer waits, so they get a much shorter budget than the sync.
CHECKOUT_TIMEOUT_SECONDS = 25
_TICKET_PAGE_SIZE = 50
_MAX_TICKET_PAGES = 10
# Limit each event's fan-out: many events are already checked concurrently by inventory pools.
# All pages still share the same deadline and partial results are never returned.
_TICKET_PAGE_WORKERS = 3


class SeatsBrokersClient:
    def __init__(self, connection=None, cancel_check=None, token: str | None = None) -> None:
        """``token`` overrides the connection's own token — used for partner checkouts, which
        hold and book with the partner's api_key (see checkout/partners.py)."""
        from api.models import ApiConnection
        connection = connection or ApiConnection.objects.filter(key='seatsbrokers', enabled=True).first()
        if not connection or not connection.enabled:
            raise SeatsBrokersError('Configure an enabled catalog API connection in Admin > Advanced > Config.')
        self.base_url = connection.base_url.rstrip('/')
        self.token = token or connection.get_token()
        self.is_partner = bool(token)
        if not self.token:
            raise SeatsBrokersError('The catalog API connection needs a token.')
        self.cancel_check = cancel_check or (lambda: None)
        self.session = requests.Session()

    def _headers(self) -> dict[str, str]:
        return {
            'Authorization': f'Bearer {self.token}',
            'Accept': 'application/json',
        }

    def _get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f'{self.base_url}{path}'
        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            self.cancel_check()
            try:
                response = self.session.get(
                    url, headers=self._headers(), params=params, timeout=60
                )
            except RequestException as exc:
                self.cancel_check()
                if attempt >= max_attempts:
                    raise SeatsBrokersError(
                        f'API request failed after {max_attempts} attempts: {exc}'
                    ) from exc
                time.sleep(0.8 * attempt)
                continue

            self.cancel_check()
            if response.status_code == 401:
                raise SeatsBrokersError('Invalid or missing API token (401).', status_code=401)
            if response.status_code >= 500 and attempt < max_attempts:
                time.sleep(0.8 * attempt)
                continue
            if not response.ok:
                raise SeatsBrokersError(
                    f'API request failed: {response.status_code} {response.text[:500]}',
                    status_code=response.status_code,
                )
            return response.json()

        raise SeatsBrokersError(f'API request failed after {max_attempts} attempts.')

    def iter_paginated_pages(
        self, path: str, list_key: str = 'data', start_page: int = 1
    ) -> Iterator[tuple[list[dict], int, int | None]]:
        page = max(1, int(start_page))
        while True:
            params = {'page': page}
            if path == '/api/events':
                params['limit'] = 50
            payload = self._get_json(path, params=params)
            page_block = _extract_page_block(payload, list_key=list_key)
            records = page_block.get('data') or []
            if not isinstance(records, list):
                raise SeatsBrokersError(f'Unexpected API shape at {path} page {page}')

            items = [item for item in records if isinstance(item, dict)]
            last_page = page_block.get('last_page')
            current_page = int(page_block.get('current_page', page))
            last_page_int = int(last_page) if last_page is not None else None

            yield items, current_page, last_page_int

            if last_page_int is not None:
                if current_page >= last_page_int:
                    break
            elif not items:
                break

            page += 1

    def iter_paginated_records(self, path: str, list_key: str = 'data') -> Iterator[dict]:
        for items, _current_page, _last_page in self.iter_paginated_pages(path, list_key=list_key):
            yield from items

    def iter_event_pages(
        self, start_page: int = 1
    ) -> Iterator[tuple[list[dict], int, int | None]]:
        yield from self.iter_paginated_pages('/api/events', start_page=start_page)

    def iter_all_event_pages(self, tournament_id: str | None = None, start_page: int = 1):
        """Sequential tournament-scoped import. Reject a provider ignoring the filter."""
        page = max(1, int(start_page))
        seen_pages = set()
        while True:
            params = {'page': page}
            if tournament_id:
                params['tournament_id'] = tournament_id
            payload = self._get_json('/api/all-events', params=params)
            block = _extract_page_block(payload, list_key='data')
            rows = block.get('data') or []
            if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
                raise SeatsBrokersError('Unexpected all-events response shape.')
            if tournament_id and any(as_text(r.get('tournament_id')) != tournament_id for r in rows):
                raise SeatsBrokersError('all-events returned a different tournament; import stopped.')
            # Supplier pages may overlap. Existing event IDs are safe to upsert;
            # reject an entire repeated page instead of rejecting any overlap.
            unique = {}
            for row in rows:
                event_id = as_text(row.get('event_id'))
                if not event_id.strip():
                    raise SeatsBrokersError(f'all-events page {page} has a missing event ID; import stopped.')
                unique[event_id] = row
            fingerprint = frozenset(unique)
            if fingerprint and fingerprint in seen_pages:
                raise SeatsBrokersError(
                    f'all-events page {page} repeats an earlier complete page; pagination is not advancing.')
            if fingerprint:
                seen_pages.add(fingerprint)
            rows = list(unique.values())
            last = block.get('last_page')
            yield rows, page, int(last) if last is not None else None
            # Unpaginated all-events responses contain the complete tournament.
            if not rows or last is None or page >= int(last):
                return
            page += 1

    def iter_events(self) -> Iterator[dict]:
        yield from self.iter_paginated_records('/api/events')

    def iter_tournament_pages(
        self,
    ) -> Iterator[tuple[list[dict], int, int | None]]:
        """Yield (category rows, current_page, last_page). Nested lists can differ per category."""
        page = 1
        max_last_page = 1
        while True:
            payload = self._get_json('/api/tournaments', params={'page': page})
            categories = payload.get('data') if isinstance(payload, dict) else payload
            if not isinstance(categories, list):
                raise SeatsBrokersError('Unexpected tournaments API response shape')
            if not categories:
                break

            rows: list[dict] = []
            current_page = page
            for category in categories:
                if not isinstance(category, dict):
                    continue
                rows.append(category)
                tournament_block = category.get('tournament')
                if not isinstance(tournament_block, dict):
                    continue
                block_last = tournament_block.get('last_page')
                block_current = tournament_block.get('current_page', page)
                if block_last is not None:
                    max_last_page = max(max_last_page, int(block_last))
                current_page = max(current_page, int(block_current))

            yield rows, int(current_page), int(max_last_page)

            if page >= max_last_page:
                break
            page += 1

    def iter_tournaments(self) -> Iterator[tuple[dict, dict]]:
        for categories, _current_page, _last_page in self.iter_tournament_pages():
            for category in categories:
                tournament_block = category.get('tournament')
                if not isinstance(tournament_block, dict):
                    continue
                for item in tournament_block.get('data') or []:
                    if isinstance(item, dict):
                        yield item, category

    def iter_venue_pages(
        self, start_page: int = 1, *, page_limit: int = 50
    ) -> Iterator[tuple[list[dict], int, int | None]]:
        page = max(1, int(start_page))
        limit = max(1, min(int(page_limit), 100))
        while True:
            payload = self._get_json(
                '/api/venues',
                params={'page': page, 'limit': limit, 'category': 'true'},
            )
            page_block = _extract_page_block(payload, list_key='data')
            records = page_block.get('data') or []
            if not isinstance(records, list):
                raise SeatsBrokersError(f'Unexpected API shape at /api/venues page {page}')

            items = [item for item in records if isinstance(item, dict)]
            last_page = page_block.get('last_page')
            current_page = int(page_block.get('current_page', page))
            last_page_int = int(last_page) if last_page is not None else None

            yield items, current_page, last_page_int

            if last_page_int is not None:
                if current_page >= last_page_int:
                    break
            elif not items:
                break

            page += 1

    def iter_venues(self) -> Iterator[dict]:
        yield from self.iter_paginated_records('/api/venues')

    # --- Checkout (partner booking API) ------------------------------------------------------

    def _checkout_request(self, method: str, path: str, **kwargs: Any) -> Any:
        """One attempt, short timeout — never retried, because a retried POST (e.g. a hold) could
        act twice. 423 → SeatsBrokersRejected with the API's message; other failures →
        SeatsBrokersError."""
        url = f'{self.base_url}{path}'
        try:
            response = self.session.request(
                method,
                url,
                headers={**self._headers(), 'Content-Type': 'application/json'},
                timeout=kwargs.pop('timeout', CHECKOUT_TIMEOUT_SECONDS),
                **kwargs,
            )
        except RequestException as exc:
            raise SeatsBrokersError(f'{method} {path} failed: {exc}') from exc

        if response.status_code == 401:
            raise SeatsBrokersError('Invalid or missing API token (401).', status_code=401)
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if response.status_code == _REJECTED_STATUS:
            raise SeatsBrokersRejected(_rejection_message(payload))
        if not response.ok or payload is None:
            raise SeatsBrokersError(
                f'{method} {path} failed: {response.status_code} {response.text[:300]}'
            )
        return payload

    def get_event(self, event_id: str, lang: str = 'en') -> dict | None:
        """GET /api/events?event_id= — one event, or None when unknown."""
        try:
            payload = self._checkout_request(
                'GET', '/api/events', params={'event_id': event_id, 'limit': 1, 'page': 1, 'lang': lang}
            )
        except SeatsBrokersRejected:
            return None
        rows = payload.get('data') if isinstance(payload, dict) else None
        for row in rows or []:
            if isinstance(row, dict) and row.get('event_id') == event_id:
                return row
        return None

    def get_event_tickets(self, event_id: str, budget: float = 10) -> list[dict]:
        """GET /api/tickets?event_id= — every listing for an event (the API can't filter by
        ticket id). Pages are de-duplicated by ticket_id because tied prices make the API's
        pagination unstable.

        Page 1 says how many pages there are; the rest are fetched in parallel (each SeatsBrokers
        page takes ~2-3 s, so fetching them one by one ran out of the 10 s budget for any event
        with more than ~150 listings, and the event page then showed "Tickets couldn't be
        loaded"). All pages share one budget (10 s while a customer waits; background checks pass a
        longer one, because a ~300-listing event takes ~14 s on the live API); a page failing fails
        the whole check, because a partial list would hide tickets."""
        deadline = time.monotonic() + budget

        def fetch(page: int) -> dict | None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise SeatsBrokersError('Ticket inventory timed out.')
            try:
                payload = self._checkout_request(
                    'GET',
                    '/api/tickets',
                    params={'event_id': event_id, 'limit': _TICKET_PAGE_SIZE, 'page': page},
                    timeout=Timeout(total=remaining, connect=min(3, remaining), read=remaining),
                )
            except SeatsBrokersRejected as exc:
                message = str(exc).strip().lower().rstrip('!. ')
                if message not in {'no matches founds', 'no matches found', 'no matches'}:
                    raise
                return None  # no (more) listings
            except SeatsBrokersError as exc:
                logging.getLogger(__name__).warning(
                    'Ticket inventory request failed event=%s page=%s cause=%s',
                    event_id, page, type(exc.__cause__ or exc).__name__,
                )
                raise
            if time.monotonic() >= deadline:
                raise SeatsBrokersError('Ticket inventory timed out.')
            block = _extract_page_block(payload, list_key='data')
            if not isinstance(block.get('data'), list):
                raise SeatsBrokersError('Invalid ticket inventory response.')
            return block

        first = fetch(1)
        blocks = [first] if first is not None else []
        try:
            last_page = min(int((first or {}).get('last_page') or 1), _MAX_TICKET_PAGES)
        except (TypeError, ValueError):
            last_page = 1
        if last_page > 1:
            with ThreadPoolExecutor(max_workers=min(_TICKET_PAGE_WORKERS, last_page - 1)) as pool:
                blocks += [block for block in pool.map(fetch, range(2, last_page + 1)) if block is not None]
        seen: dict[str, dict] = {}
        for block in blocks:
            for row in block['data']:
                if isinstance(row, dict) and row.get('ticket_id'):
                    seen.setdefault(str(row['ticket_id']), row)
        return list(seen.values())

    def get_attendee_fields(self, event_id: str) -> list[dict]:
        """POST /api/attendee-post — attendee form fields the event needs, e.g.
        {"attendee_form_field": "first_name", "input_type": "text", "isrequired": 0, "status": 1}."""
        try:
            payload = self._checkout_request('POST', '/api/attendee-post', json={'event_id': event_id})
        except SeatsBrokersRejected:
            return []  # the event asks for no attendee details
        rows = payload.get('result') if isinstance(payload, dict) else None
        return [row for row in rows or [] if isinstance(row, dict)]

    def hold_tickets(self, ticket_id: str, quantity: int) -> dict:
        """POST /api/tickets/hold — reserves the tickets for 10 minutes. Returns
        {"hold_id", "expiry" (UTC, "YYYY-MM-DD HH:MM:SS"), "price": {"ticket_quantity",
        "ticket_amount", "tax_fees", "delivery_fee", "total", "currency"}, ...}."""
        payload = self._checkout_request(
            'POST', '/api/tickets/hold', json={'ticket_id': ticket_id, 'quantity': quantity}
        )
        result = payload.get('result') if isinstance(payload, dict) else None
        if not isinstance(result, dict) or not result.get('hold_id'):
            raise SeatsBrokersRejected(_rejection_message(payload))
        return result


    # --- Orders (partner booking API) — see checkout/booking.py ---------------------------------
    # These create real orders at SeatsBrokers (and SeatsBrokers emails about them), so they are
    # only reached when settings.SEATSBROKERS_BOOKING_ENABLED is on. Never retried: a retried
    # order/create could book twice — find_orders(externalOrderId) is used to check instead.

    def create_order(self, payload: dict) -> dict:
        """POST /api/order/create — books a held ticket. Body: hold_id, first_name, last_name,
        email, phone, externalOrderId, externalOrderStatus. Returns the order: booking_no ("1BX…"),
        externalOrderId, quantity, sub_total, tax_fees, total_amount, currency, event_details,
        ticket_details."""
        response = self._checkout_request('POST', '/api/order/create', json=payload)
        order = _order_from(response)
        if not order.get('booking_no'):
            raise SeatsBrokersRejected(_rejection_message(response))
        return order

    def find_orders(self, external_order_id: str) -> list[dict]:
        """POST /api/order/order-history filtered by our reference (externalOrderId)."""
        try:
            response = self._checkout_request(
                'POST', '/api/order/order-history', json={'externalOrderId': external_order_id}
            )
        except SeatsBrokersRejected:
            return []
        rows = response.get('data') if isinstance(response, dict) else None
        return [
            row for row in rows or []
            if isinstance(row, dict) and str(row.get('externalOrderId')) == external_order_id
        ]

    def update_attendees(self, booking_no: str, tickets: list[dict]) -> dict:
        """POST /api/update-attendee — one entry per ticket ({first_name, last_name, email, dob,
        phone, passport, gender, …}) for a SeatsBrokers booking."""
        return self._checkout_request(
            'POST', '/api/update-attendee', json={'booking_id': booking_no, 'tickets': tickets}
        )


def _order_from(response: Any) -> dict:
    """order/create's order, whether it's returned bare or wrapped in data / result."""
    if not isinstance(response, dict):
        return {}
    if response.get('booking_no'):
        return response
    for key in ('data', 'result'):
        inner = response.get(key)
        if isinstance(inner, dict) and inner.get('booking_no'):
            return inner
    return {}


def _rejection_message(payload: Any) -> str:
    """SeatsBrokers puts the reason in result.message (booking calls) or message (list calls)."""
    if isinstance(payload, dict):
        result = payload.get('result')
        if isinstance(result, dict) and result.get('message'):
            return str(result['message'])
        if payload.get('message'):
            return str(payload['message'])
    return 'These tickets are no longer available.'


def _extract_page_block(payload: Any, list_key: str = 'data') -> dict:
    if isinstance(payload, list):
        return {'data': payload, 'current_page': 1, 'last_page': 1}

    if not isinstance(payload, dict):
        raise SeatsBrokersError('API response is not JSON object or list')

    if list_key in payload and isinstance(payload[list_key], list):
        meta = payload.get('meta') or {}
        return {
            'data': payload[list_key],
            'current_page': meta.get('current_page', payload.get('current_page', 1)),
            'last_page': meta.get('last_page', payload.get('last_page')),
        }

    nested = payload.get(list_key)
    if isinstance(nested, dict) and 'data' in nested:
        return nested

    if 'data' in payload and isinstance(payload['data'], dict):
        return payload['data']

    raise SeatsBrokersError('Could not find paginated data in API response')


def parse_api_datetime(value: Any) -> datetime | None:
    if value in (None, ''):
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip()
        dt = None
        for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d'):
            try:
                dt = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        if dt is None:
            try:
                dt = datetime.fromisoformat(text.replace('Z', '+00:00'))
            except ValueError:
                return None
    if timezone.is_naive(dt):
        return timezone.make_aware(dt, timezone=std_timezone.utc)
    return dt


def as_text(value: Any) -> str:
    if value in (None, ''):
        return ''
    return str(value)


def event_price(item: dict) -> Decimal:
    try:
        return Decimal(str(item.get('price_start_from', 0)))
    except (InvalidOperation, TypeError):
        return Decimal('0')


def nested_categories(item: dict) -> dict:
    raw = item.get('categories')
    return raw if isinstance(raw, dict) else {}
