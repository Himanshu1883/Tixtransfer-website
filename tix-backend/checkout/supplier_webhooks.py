"""SeatsBrokers webhooks (checkout phase 5) — configured per event in the partner console
(Connections tab) as https://<api-host>/api/webhooks/seatsbrokers/<SEATSBROKERS_WEBHOOK_SECRET>/<kind>/.

* ``order-status`` (console ``orderstatus.update``) — SeatsBrokers changed an order's status
  (Pending → Confirmed / Cancelled). The payload is only a hint: the status is re-read from
  ``order/order-history`` (read-only) and applied with ``booking.apply_supplier_status``, so a
  forged or out-of-order webhook can't confirm or cancel anything. Done in the background (the
  read takes seconds); ``process_bookings`` retries events that didn't finish.
* ``ticket-fullfillment`` (console ``ticketfullfillment.*``, one URL for all six kinds) — the seller
  delivered: ticket PDFs (base64), QR links for mobile tickets, courier tracking, instructions. Files
  are stored privately (TICKET_FILES_ROOT, or S3 with TICKET_STORAGE=s3), the order becomes *fulfilled* (or *partly delivered*) and the
  customer is emailed their tickets (background; ``process_bookings`` resends if that failed).
* ``ticket-created`` / ``ticket-updated`` / ``ticket-deleted`` — acknowledged and logged only.

Nothing here books, changes or cancels anything at SeatsBrokers.
"""

from __future__ import annotations

import base64
import binascii
import functools
import hashlib
import json
import logging
import mimetypes
import re
import threading
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core import signing
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, Storage
from django.db import close_old_connections, transaction
from django.utils import timezone

from api.services.seatsbrokers import parse_api_datetime
from checkout.booking import (
    _CLOSED_STATUSES,
    check_supplier_status,
    email_context,
    log_event,
)
from checkout.models import Booking, BookingDelivery, BookingTicketFile, Cart, WebhookEvent
from notifications.attachments import ticket_file
from notifications.models import EmailMessage
from notifications.services import send as send_email

logger = logging.getLogger(__name__)

SOURCE = 'seatsbrokers'
KIND_ORDER_STATUS = 'order-status'
KIND_FULFILMENT = 'ticket-fullfillment'
LISTING_KINDS = ('ticket-created', 'ticket-updated', 'ticket-deleted')
KINDS = (KIND_ORDER_STATUS, KIND_FULFILMENT, *LISTING_KINDS)

# Headers kept with each event (to see what SeatsBrokers sends — e.g. a signature header).
_KEPT_HEADERS = ('CONTENT_TYPE', 'HTTP_USER_AGENT', 'HTTP_X_FORWARDED_FOR', 'REMOTE_ADDR')
_SIGNATURE_HINT = re.compile(r'^HTTP_X_.*(SIGN|HMAC|TOKEN|HASH|SECRET)', re.I)
_DOWNLOAD_SALT = 'checkout.ticket-file'
_DOWNLOAD_MAX_AGE = timedelta(days=400)
_UNSAFE_NAME = re.compile(r'[^A-Za-z0-9._-]+')


class WebhookRejected(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


# --------------------------------------------------------------------------------------------
# Receiving
# --------------------------------------------------------------------------------------------

def _headers(meta: dict) -> dict:
    return {
        key: str(value)[:300] for key, value in meta.items()
        if key in _KEPT_HEADERS or _SIGNATURE_HINT.match(key)
    }


def _strip_files(payload: Any) -> Any:
    """The payload without base64 file contents (they're stored as files, not in the event log)."""
    if isinstance(payload, dict):
        return {
            key: (f'<{len(value)} base64 chars>' if key == 'file_content' and isinstance(value, str) and value
                  else _strip_files(value))
            for key, value in payload.items()
        }
    if isinstance(payload, list):
        return [_strip_files(item) for item in payload]
    return payload


def receive(kind: str, raw: bytes, meta: dict) -> WebhookEvent | None:
    """Store a webhook and handle it. Returns the stored event (None for a repeated delivery).
    Raises WebhookRejected for an unreadable body."""
    try:
        payload = json.loads(raw.decode('utf-8') or '{}')
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WebhookRejected(400, 'Body is not JSON.') from exc
    if not isinstance(payload, dict):
        raise WebhookRejected(400, 'Body must be a JSON object.')

    digest = hashlib.sha256(raw).hexdigest()
    event, created = WebhookEvent.objects.get_or_create(
        source=SOURCE,
        external_id=f'{kind}:{digest}',
        defaults={
            'event_type': str(payload.get('event') or kind)[:64],
            'payload': {**_strip_files(payload), '_kind': kind, '_headers': _headers(meta)},
        },
    )
    if not created:
        return None  # identical delivery already received

    if kind == KIND_FULFILMENT:
        handle_fulfilment(event, payload)
    elif kind == KIND_ORDER_STATUS:
        _in_background(lambda: process_order_status(event.pk))
    else:
        _done(event, 'Logged (listing change).')
    return event


def _done(event: WebhookEvent, note: str = '', *, error: str = '') -> None:
    event.processed_at = timezone.now()
    event.error = error or (f'note: {note}' if note else '')
    event.save(update_fields=['processed_at', 'error'])


def _in_background(task) -> None:
    def run() -> None:
        try:
            task()
        except Exception:  # noqa: BLE001 — process_bookings retries
            logger.exception('SeatsBrokers webhook task failed')

    def run_in_thread() -> None:
        try:
            run()
        finally:
            close_old_connections()

    if getattr(settings, 'BOOKING_RUN_IN_BACKGROUND', True):
        transaction.on_commit(lambda: threading.Thread(target=run_in_thread, daemon=True).start())
    else:
        transaction.on_commit(run)


def _booked_partner_id(booking: Booking) -> str:
    """The SeatsBrokers partner a partner checkout (checkout/partners.py) was booked under."""
    partner_id = Cart.objects.filter(pk=booking.cart_id).values_list('partner_id', flat=True).first()
    return str(partner_id) if partner_id else ''


def find_booking(payload: dict) -> Booking | None:
    """Our order for a webhook: by our reference (externalOrderId). SeatsBrokers' booking_no is used only
    when the payload carries no reference at all — a reference that isn't ours means not our order."""
    ours = str(payload.get('external_order_id') or payload.get('externalOrderId') or '').strip()
    if ours:
        return Booking.objects.filter(booking_no=ours).first()
    theirs = str(payload.get('booking_no') or '').strip()
    return Booking.objects.filter(supplier_booking_no=theirs).first() if theirs else None


# --------------------------------------------------------------------------------------------
# Order Status Updated
# --------------------------------------------------------------------------------------------

def process_order_status(event_id: int) -> None:
    event = WebhookEvent.objects.filter(pk=event_id, processed_at__isnull=True).first()
    if event is None:
        return
    payload = event.payload
    booking = find_booking(payload)
    if booking is None:
        _done(event, 'Not one of our orders — ignored.')
        return
    label = str(payload.get('booking_status_label') or payload.get('booking_status') or '?')
    log_event(booking, 'webhook', f'SeatsBrokers webhook: order status "{label}".', webhook_event=event.pk)
    if not booking.supplier_booking_no:
        _done(event, 'Order not booked with SeatsBrokers yet — the booking step reads the status itself.')
        return
    # Never trust the payload: the status is re-read from SeatsBrokers (read-only).
    status = check_supplier_status(booking)
    if status is None:
        event.error = 'Could not read the order from SeatsBrokers — will retry.'
        event.save(update_fields=['error'])
        return
    _done(event, f'Verified with order-history: {status}.')


def retry_order_status_events(now=None) -> int:
    """Order-status webhooks that didn't finish (thread died, SeatsBrokers was unreachable)."""
    now = now or timezone.now()
    pending = WebhookEvent.objects.filter(
        source=SOURCE, processed_at__isnull=True, payload___kind=KIND_ORDER_STATUS,
        created_at__lte=now - timedelta(minutes=2), created_at__gte=now - timedelta(days=2),
    ).values_list('pk', flat=True)
    count = 0
    for event_id in list(pending):
        process_order_status(event_id)
        count += 1
    return count


# --------------------------------------------------------------------------------------------
# Ticket Fulfillment
# --------------------------------------------------------------------------------------------

def ticket_storage() -> Storage:
    """Where delivered files live: TICKET_FILES_ROOT on this server, or the private S3 prefix
    (TICKET_STORAGE=s3). Uploaded without an ACL, so S3 objects stay private."""
    if settings.TICKET_STORAGE == 's3':
        return _s3_storage(settings.TICKET_S3_BUCKET, settings.TICKET_S3_PREFIX, settings.AWS_S3_REGION_NAME,
                           settings.AWS_ACCESS_KEY_ID, settings.AWS_SECRET_ACCESS_KEY)
    return FileSystemStorage(location=settings.TICKET_FILES_ROOT)


@functools.lru_cache(maxsize=4)
def _s3_storage(bucket: str, prefix: str, region: str, access_key: str, secret_key: str) -> Storage:
    from storages.backends.s3 import S3Storage

    return S3Storage(
        bucket_name=bucket, location=prefix, region_name=region, access_key=access_key, secret_key=secret_key,
        default_acl=None, querystring_auth=True, file_overwrite=False, custom_domain=None,
    )


def _decode(content: Any) -> bytes | None:
    if not isinstance(content, str) or not content.strip():
        return None
    data = content.split(',', 1)[1] if content.startswith('data:') else content
    try:
        return base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        return None


def _save_file(delivery: BookingDelivery, kind: str, spec: Any, *, serial=None, links=None) -> BookingTicketFile | None:
    spec = spec if isinstance(spec, dict) else {}
    links = links or {}
    content = _decode(spec.get('file_content'))
    name = str(spec.get('file_name') or '').strip()
    if content is None and not (links.get('qr_link_android') or links.get('qr_link_ios')):
        if spec.get('file_content'):
            log_event(delivery.booking, 'delivery_warning',
                      f'{kind.capitalize()} {serial or ""} file "{name}" could not be decoded — skipped.')
        return None
    mime = str(spec.get('mime_type') or '') or (mimetypes.guess_type(name)[0] if name else '') or 'application/octet-stream'
    record = BookingTicketFile(
        delivery=delivery, kind=kind, serial=serial, file_name=name[:255], mime_type=mime[:100],
        qr_link_android=str(links.get('qr_link_android') or '')[:1024],
        qr_link_ios=str(links.get('qr_link_ios') or '')[:1024],
    )
    if content is not None:
        safe = _UNSAFE_NAME.sub('_', name)[-120:] or f'{kind}.bin'
        relative = f'{delivery.booking.booking_no}/{delivery.pk}/{kind}-{serial or 0}-{safe}'
        record.path = ticket_storage().save(relative, ContentFile(content))
        record.size = len(content)
    record.save()
    return record


def delivered_serials(booking: Booking) -> set[int]:
    """Ticket serials delivered so far (any delivery for the order)."""
    return set(BookingTicketFile.objects.filter(
        delivery__booking=booking, kind=BookingTicketFile.KIND_TICKET, serial__isnull=False,
    ).values_list('serial', flat=True))


def handle_fulfilment(event: WebhookEvent, payload: dict) -> BookingDelivery | None:
    """Store the delivery and its files, update the order, email the customer (in the background)."""
    booking = find_booking(payload)
    if booking is None:
        _done(event, 'Not one of our orders — ignored.')
        return None
    partner = str(payload.get('partner_id') or '')
    if (
        settings.SEATSBROKERS_PARTNER_ID and partner and partner != settings.SEATSBROKERS_PARTNER_ID
        and partner != _booked_partner_id(booking)  # a partner checkout is booked under the partner
    ):
        _done(event, error=f'partner_id {partner} is not ours ({settings.SEATSBROKERS_PARTNER_ID}) — ignored.')
        return None

    info = payload.get('delivery_information') if isinstance(payload.get('delivery_information'), dict) else {}
    with transaction.atomic():
        delivery = BookingDelivery.objects.create(
            booking=booking,
            event=str(payload.get('event') or 'ticketfullfillment')[:64],
            delivery_provider=str(info.get('delivery_provider') or '')[:100],
            tracking_number=str(info.get('tracking_number') or '')[:100],
            tracking_link=str(info.get('tracking_link') or '')[:1024],
            triggered_at=parse_api_datetime(payload.get('triggered_at')),
        )
        tickets = [t for t in payload.get('tickets') or [] if isinstance(t, dict)]
        saved = 0
        for index, ticket in enumerate(tickets, start=1):
            serial = ticket.get('serial') if str(ticket.get('serial') or '').isdigit() else index
            if _save_file(delivery, BookingTicketFile.KIND_TICKET, ticket, serial=int(serial), links=ticket):
                saved += 1
        _save_file(delivery, BookingTicketFile.KIND_INSTRUCTIONS, payload.get('instruction_files'))
        _save_file(delivery, BookingTicketFile.KIND_PROOF_OF_DELIVERY, info.get('pod_file'))

        what = ', '.join(p for p in (
            f'{saved} ticket(s)' if tickets else '',
            f'{delivery.delivery_provider} {delivery.tracking_number}'.strip() if delivery.tracking_number else '',
        ) if p) or 'no files'
        log_event(booking, 'delivery', f'SeatsBrokers delivered tickets ({delivery.kind_label}): {what}.',
                  webhook_event=event.pk, delivery=delivery.pk)

        if booking.status in _CLOSED_STATUSES or booking.status == Booking.STATUS_PENDING_PAYMENT:
            log_event(booking, 'attention', f'Tickets delivered but the order is {booking.get_status_display().lower()} — '
                      'not sent to the customer.')
            _done(event, 'Stored; order not active — customer not emailed.')
            return delivery

        # Tickets without files (e.g. external transfer, courier) count as a complete delivery.
        complete = not tickets or len(delivered_serials(booking)) >= booking.quantity
        new_status = Booking.STATUS_FULFILLED if complete else Booking.STATUS_PARTIALLY_FULFILLED
        if booking.status != new_status:
            booking.status = new_status
            booking.fulfilled_at = timezone.now() if complete else booking.fulfilled_at
            booking.save(update_fields=['status', 'fulfilled_at', 'updated_at'])
        _done(event, f'Stored delivery {delivery.pk}; order {booking.get_status_display().lower()}.')
        _in_background(lambda: send_tickets_email(delivery.pk))
    return delivery


# --------------------------------------------------------------------------------------------
# Customer email + download links
# --------------------------------------------------------------------------------------------

def download_token(file: BookingTicketFile) -> str:
    return signing.dumps({'f': file.pk, 'b': file.delivery.booking.booking_no}, salt=_DOWNLOAD_SALT, compress=True)


def download_url(file: BookingTicketFile) -> str:
    """Link the customer can open without logging in (storefront proxies it to the API)."""
    return f'{settings.FRONTEND_URL}/tickets/{download_token(file)}'


def file_for_token(token: str) -> BookingTicketFile | None:
    try:
        data = signing.loads(token, salt=_DOWNLOAD_SALT, max_age=_DOWNLOAD_MAX_AGE)
    except signing.BadSignature:
        return None
    file = BookingTicketFile.objects.select_related('delivery__booking').filter(pk=data.get('f')).first()
    if file is None or not file.path or file.delivery.booking.booking_no != data.get('b'):
        return None
    return file


def open_file(file: BookingTicketFile):
    return ticket_storage().open(file.path, 'rb')


def current_files(booking: Booking) -> dict[str, list[BookingTicketFile]]:
    """The files the customer should have now: the latest file per ticket serial, latest
    instructions, latest proof of delivery."""
    files = BookingTicketFile.objects.filter(delivery__booking=booking).select_related('delivery').order_by(
        '-delivery__received_at', '-id')
    tickets: dict[int, BookingTicketFile] = {}
    instructions = pod = None
    for file in files:
        if file.kind == BookingTicketFile.KIND_TICKET:
            tickets.setdefault(file.serial or 0, file)
        elif file.kind == BookingTicketFile.KIND_INSTRUCTIONS and instructions is None:
            instructions = file
        elif file.kind == BookingTicketFile.KIND_PROOF_OF_DELIVERY and pod is None:
            pod = file
    return {
        'tickets': [tickets[serial] for serial in sorted(tickets)],
        'instructions': [instructions] if instructions else [],
        'pod': [pod] if pod else [],
    }


def delivery_payload(booking: Booking) -> dict | None:
    """What the confirmation page shows once tickets are delivered."""
    latest = booking.deliveries.first()
    if latest is None:
        return None
    files = current_files(booking)

    def item(file: BookingTicketFile) -> dict:
        return {
            'serial': file.serial, 'file_name': file.file_name,
            'download_path': f'/tickets/{download_token(file)}' if file.path else None,
            'qr_link_android': file.qr_link_android or None, 'qr_link_ios': file.qr_link_ios or None,
        }

    return {
        'kind': latest.kind_label,
        'delivered_at': latest.received_at.isoformat().replace('+00:00', 'Z'),
        'delivery_provider': latest.delivery_provider,
        'tracking_number': latest.tracking_number,
        'tracking_link': latest.tracking_link,
        'tickets': [item(f) for f in files['tickets']],
        'instructions': [item(f) for f in files['instructions'] if f.path],
    }


def send_tickets_email(delivery_id: int, *, force: bool = False) -> bool:
    """Email the customer their tickets (attached when small enough, always as links). Without
    ``force`` each delivery is emailed once; the email outbox retries a failed send and records
    ``emailed_at`` (checkout/email_hooks.py). True when the mail server accepted it."""
    message = _tickets_email(delivery_id, force=force)
    return bool(message and message.status == EmailMessage.STATUS_SENT)


def rerender_tickets_email(message: EmailMessage, to: list[str], requested_by: str) -> EmailMessage | None:
    """Resend from /admin → Emails: the order's latest tickets, with fresh links."""
    latest = message.booking.deliveries.first() if message.booking_id else None
    if latest is None:
        return None
    return _tickets_email(latest.pk, force=True, to=to, requested_by=requested_by, resend_of=message)


def _tickets_email(delivery_id: int, *, force: bool, to: list[str] | None = None, requested_by: str = '',
                   resend_of: EmailMessage | None = None) -> EmailMessage | None:
    delivery = BookingDelivery.objects.select_related('booking').filter(pk=delivery_id).first()
    if delivery is None or (delivery.emailed_at and not force):
        return None
    once_key = None if force else f'delivery:{delivery.pk}'
    if once_key and EmailMessage.objects.filter(idempotency_key=once_key).exists():
        return None  # already in the outbox, which retries it
    booking = delivery.booking
    if booking.status in _CLOSED_STATUSES:
        return None
    files = current_files(booking)
    earlier = booking.deliveries.exclude(pk=delivery.pk).filter(emailed_at__isnull=False).exists()
    context = {
        **email_context(booking),
        'delivery': delivery,
        'updated': earlier,
        'partial': booking.status == Booking.STATUS_PARTIALLY_FULFILLED,
        'tickets': [{'file': f, 'url': download_url(f) if f.path else ''} for f in files['tickets']],
        'instructions': [{'file': f, 'url': download_url(f)} for f in files['instructions'] if f.path],
    }
    attachable = [f for f in files['tickets'] + files['instructions'] if f.path]
    attach = attachable and sum(f.size for f in attachable) <= settings.TICKET_EMAIL_ATTACH_LIMIT
    try:
        return send_email(
            'order.tickets', to or [booking.email], context=context,
            attachments=[ticket_file(f) for f in attachable] if attach else [],
            booking=booking, user=booking.user, ref=f'delivery:{delivery.pk}', idempotency_key=once_key,
            requested_by=requested_by, resend_of=resend_of,
        )
    except Exception as exc:  # noqa: BLE001 — a template problem; unsent_deliveries tries again
        logger.exception('tickets email for %s failed', booking.booking_no)
        delivery.email_error = f'{type(exc).__name__}: the email could not be prepared.'
        delivery.save(update_fields=['email_error'])
        log_event(booking, 'email_failed', f'The tickets email could not be prepared: {type(exc).__name__}')
        return None


def unsent_deliveries(now=None) -> list[int]:
    now = now or timezone.now()
    return list(BookingDelivery.objects.filter(
        emailed_at__isnull=True, received_at__lte=now - timedelta(minutes=5),
        received_at__gte=now - timedelta(days=7),
    ).exclude(booking__status__in=_CLOSED_STATUSES).values_list('pk', flat=True))
