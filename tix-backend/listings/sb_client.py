"""SeatsBrokers Seller API: publish our customer listings as the 1boxoffice team user.

The same API SeatsBrokers' own supplier integrations use (e.g. seatsbroker-provider-api for XS2):
multipart form posts, authenticated by the `apiKey` header, which also decides the seller the
listings belong to. Answers are `{"status": 1, "message", "result" | "ticket_id"}`; a failure is
`status: 0` with a message (often HTTP 404 for validation errors).
"""
from __future__ import annotations

from datetime import date
from typing import Any

import requests
from django.conf import settings
from requests.exceptions import ConnectionError as RequestsConnectionError, RequestException


class SellerApiError(Exception):
    """A call failed. `delivered` is False only when the request never reached the API (safe to
    retry anything, even a create); `status` is the HTTP status when there was a response."""

    def __init__(self, message: str, *, status: int | None = None, delivered: bool = True,
                 payload: Any = None) -> None:
        super().__init__(message)
        self.status = status
        self.delivered = delivered
        self.payload = payload


def configured() -> bool:
    return bool(getattr(settings, 'LISTINGS_SB_SYNC_ENABLED', False) and settings.SEATSBROKERS_SELLER_API_KEY)


def _message(payload: Any) -> str:
    if isinstance(payload, dict):
        for key in ('message', 'error'):
            value = payload.get(key)
            if isinstance(value, list):
                value = '; '.join(str(v) for v in value)
            if value:
                return str(value)[:500]
        results = payload.get('results')
        if isinstance(results, dict) and results.get('message'):
            return str(results['message'])[:500]
    return ''


class SellerApiClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None, timeout: int | None = None) -> None:
        self.base_url = (base_url or settings.SEATSBROKERS_SELLER_API_BASE_URL).rstrip('/')
        self.api_key = api_key or settings.SEATSBROKERS_SELLER_API_KEY
        self.timeout = timeout or settings.SEATSBROKERS_SELLER_API_TIMEOUT
        self.session = requests.Session()

    def _post(self, path: str, fields: dict[str, Any]) -> dict:
        # Multipart, like the portal and the provider integrations (values as plain form fields).
        form = {key: (None, '' if value is None else str(value)) for key, value in fields.items()}
        try:
            response = self.session.post(
                f'{self.base_url}/api/{path}', files=form, timeout=self.timeout,
                headers={'apiKey': self.api_key, 'Accept': 'application/json'},
            )
        except RequestsConnectionError as exc:
            # Includes connect timeouts: nothing reached the API.
            raise SellerApiError(f'SeatsBrokers unreachable: {exc}', delivered=False) from exc
        except RequestException as exc:
            raise SellerApiError(f'SeatsBrokers request failed: {exc}') from exc
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if not response.ok or not isinstance(payload, dict) or str(payload.get('status')) != '1':
            detail = _message(payload) or f'HTTP {response.status_code}'
            raise SellerApiError(detail, status=response.status_code, payload=payload)
        return payload

    # Lookups ---------------------------------------------------------------------------------

    def events_on(self, day: date) -> list[dict]:
        """Matches on one day (each has `match_id`, `match_date`, `price_type`)."""
        payload = self._post('events', {'from_date': day.isoformat(), 'to_date': day.isoformat(), 'limit': 1000})
        result = payload.get('result')
        return result if isinstance(result, list) else []

    def dropdown(self, match_id: int) -> dict:
        """Choices for one match: ticket_type, split_type, currency, category, ticket_details."""
        result = self._post('ticket_dropdown', {'match_id': match_id}).get('result')
        return result if isinstance(result, dict) else {}

    def blocks(self, match_id: int, category_id: int) -> list[dict]:
        """Blocks of one category: [{id (use as ticket_block), block_id (name)}]."""
        result = self._post('ticket_block', {'match_id': match_id, 'category_id': category_id}).get('result')
        return result if isinstance(result, list) else []

    # Listings --------------------------------------------------------------------------------

    def create(self, fields: dict[str, Any]) -> str:
        payload = self._post('ticket/create', fields)
        ticket_id = payload.get('ticket_id')
        if not ticket_id:
            raise SellerApiError('SeatsBrokers created the listing but returned no ticket id.', payload=payload)
        return str(ticket_id)

    def edit(self, ticket_id: str, fields: dict[str, Any]) -> dict:
        return self._post('ticket/edit', {**fields, 'ticket_id': ticket_id})

    def set_status(self, ticket_id: str, match_id: int, active: bool) -> dict:
        return self._post('ticket/update_status', {'ticket_id': ticket_id, 'match_id': match_id, 'status': 1 if active else 0})

    def delete(self, ticket_id: str, match_id: int) -> dict:
        return self._post('ticket/delete', {'ticket_id': ticket_id, 'match_id': match_id})
