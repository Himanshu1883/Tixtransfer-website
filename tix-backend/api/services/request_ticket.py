from __future__ import annotations

import logging

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from api.models import TicketRequest
from api.services.newsletter import default_store_id
from notifications.services import send_later, team_recipients

logger = logging.getLogger(__name__)


def _clean_text(
    value: object,
    *,
    field: str,
    max_length: int,
    required: bool = False,
) -> str:
    text = str(value or '').strip()
    if required and not text:
        raise ValidationError({field: ['This field is required.']})
    if len(text) > max_length:
        raise ValidationError({field: [f'Must be at most {max_length} characters.']})
    return text


def create_ticket_request(payload: dict) -> TicketRequest:
    full_name = _clean_text(payload.get('full_name'), field='full_name', max_length=255, required=True)
    email_raw = _clean_text(payload.get('email'), field='email', max_length=255, required=True)
    try:
        validate_email(email_raw)
    except ValidationError:
        raise ValidationError({'email': ['Enter a valid email address.']}) from None
    email = email_raw.lower()

    event_name = _clean_text(payload.get('event_name'), field='event_name', max_length=500, required=True)
    event_date = _clean_text(payload.get('event_date'), field='event_date', max_length=128, required=True)

    quantity_raw = payload.get('quantity')
    try:
        quantity = int(quantity_raw)
    except (TypeError, ValueError):
        raise ValidationError({'quantity': ['Enter a valid number of tickets.']}) from None
    if quantity < 1 or quantity > 50:
        raise ValidationError({'quantity': ['Quantity must be between 1 and 50.']})

    raw_store = payload.get('store_id')
    store_id = default_store_id()
    if raw_store is not None and raw_store != '':
        try:
            store_id = int(raw_store)
        except (TypeError, ValueError):
            raise ValidationError({'store_id': ['Must be an integer.']}) from None

    row = TicketRequest.objects.create(
        store_id=store_id,
        full_name=full_name,
        email=email,
        phone=_clean_text(payload.get('phone'), field='phone', max_length=64),
        event_name=event_name,
        event_date=event_date,
        venue=_clean_text(payload.get('venue'), field='venue', max_length=255),
        quantity=quantity,
        seating_notes=_clean_text(payload.get('seating'), field='seating', max_length=500),
        budget=_clean_text(payload.get('budget'), field='budget', max_length=64),
        message=_clean_text(payload.get('message'), field='message', max_length=2000),
        event_id=_clean_text(payload.get('event_id'), field='event_id', max_length=64),
        entity_kind=_clean_text(payload.get('entity_kind'), field='entity_kind', max_length=32),
        entity_id=_clean_text(payload.get('entity_id'), field='entity_id', max_length=64),
        locale=_clean_text(payload.get('locale'), field='locale', max_length=8) or 'en',
    )
    _send_emails(row)
    return row


def _send_emails(row: TicketRequest) -> None:
    """Receipt to the customer and the full request to the team (after commit, in the background)."""
    context = {'ticket_request': row}
    try:
        send_later('ticket_request.received', [row.email], context=context, ref=f'ticket_request:{row.pk}',
                   idempotency_key=f'ticket_request:{row.pk}:received')
        team = team_recipients('ticket_request.team_alert', [settings.ORDER_ALERT_EMAIL or settings.EMAIL_TEST_RECIPIENT])
        if team:
            send_later('ticket_request.team_alert', team, context=context, reply_to=[row.email],
                       ref=f'ticket_request:{row.pk}')
    except Exception:  # noqa: BLE001 — the request is saved either way
        logger.exception('ticket request %s emails failed', row.pk)
