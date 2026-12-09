"""Customer ticket listings: form options, venue sections, payout details and ticket files.

Listings live only in our database. Events and venue sections come from the SeatsBrokers-synced
``events`` / ``venues`` tables; the other form choices from ``ListingOption``."""
from __future__ import annotations

import hashlib
import re
import uuid
from datetime import timezone as dt_timezone

from django.conf import settings
from django.core.files.storage import FileSystemStorage, Storage
from django.db.models import Count, Q
from django.utils import timezone

from api.models import Event
from api.services.venue_blocks import humanize_block_segment

from .models import Listing, ListingFile, ListingOption, ListingSale

DEFAULT_CURRENCY = 'GBP'
ALLOWED_FILE_TYPES = {'application/pdf': 'pdf', 'image/png': 'png', 'image/jpeg': 'jpg'}


# Events ---------------------------------------------------------------------------------------

def upcoming_events():
    """Events a customer can still list for: the event's start (UTC when known, else the venue
    wall time) is in the future."""
    now = timezone.now()
    return Event.objects.filter(Q(event_date_utc__gt=now) | Q(event_date_utc__isnull=True, match_date__gt=now))


def wall_time(value) -> str:
    # Event dates are stored as the venue's wall time tagged UTC (see parse_api_datetime).
    return value.astimezone(dt_timezone.utc).strftime('%Y-%m-%d %H:%M:%S') if value else ''


def event_summary(event: Event) -> dict:
    return {
        'event_id': event.event_id,
        'match_name': event.match_name,
        'match_date': wall_time(event.match_date),
        'tournament_name': event.tournament_name,
        'category_name': event.parent_category_name or event.category_name,
        'stadium_name': event.stadium_name,
        'city_name': event.city_name,
        'country_name': event.country_name,
    }


def event_starts_at(event: Event):
    return event.event_date_utc or event.match_date


# Form options ---------------------------------------------------------------------------------

def option_payload(option: ListingOption) -> dict:
    data = {'id': option.pk, 'code': option.code, 'name': option.name, 'description': option.description}
    if option.kind == ListingOption.KIND_TICKET_TYPE:
        data['allows_upload'] = option.allows_upload
    return data


def active_options() -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {kind: [] for kind, _ in ListingOption.KIND_CHOICES}
    for option in ListingOption.objects.filter(is_active=True):
        grouped[option.kind].append(option_payload(option))
    return {
        'ticket_types': grouped[ListingOption.KIND_TICKET_TYPE],
        'splits': grouped[ListingOption.KIND_SPLIT],
        'seatings': grouped[ListingOption.KIND_SEATING],
        'disclosures': grouped[ListingOption.KIND_DISCLOSURE],
        'attributes': grouped[ListingOption.KIND_ATTRIBUTE],
    }


SYMBOL_CURRENCIES = {'£': 'GBP', '€': 'EUR', '$': 'USD', 'US$': 'USD', 'CHF': 'CHF', 'AED': 'AED', 'د.إ': 'AED'}


def event_currency(event: Event) -> str:
    """The event's own currency from SeatsBrokers (``currency``, e.g. "GBP"); listings are always
    priced in it. Falls back to the event's currency symbol (``icon``), then GBP, for rows synced
    before the currency was stored."""
    code = (event.currency or '').strip().upper()
    if re.fullmatch(r'[A-Z]{3}', code):
        return code
    return SYMBOL_CURRENCIES.get((event.icon or '').strip(), DEFAULT_CURRENCY)


def _block_label(full_block_name: str) -> tuple[str, str]:
    """('141', 'Longside Lower Tier') from 'longside-lower-tier_141'. Blocks that only repeat the
    category (e.g. 'Category A_Category A') have no block of their own."""
    tier, _, block = (full_block_name or '').partition('_')
    if not block or block.strip().lower() == tier.strip().lower():
        return '', ''
    return block.strip(), humanize_block_segment(tier)


def seat_categories(event: Event) -> list[dict]:
    """The venue's seat categories (SeatsBrokers-synced), each with its own blocks."""
    venue = event.venue if event.venue_id else None
    if venue is None:
        return []
    categories: dict[str, dict] = {}
    for row in venue.seat_categories or []:
        if isinstance(row, dict) and row.get('category_id') and row.get('category_name'):
            key = str(row['category_id'])
            categories[key] = {'id': key, 'name': str(row['category_name']).strip(), 'color': '', 'blocks': []}
    for row in venue.blocks or []:
        if not isinstance(row, dict) or not row.get('category_id'):
            continue
        key = str(row['category_id'])
        category = categories.setdefault(key, {
            'id': key, 'name': str(row.get('category_name') or '').strip(), 'color': '', 'blocks': [],
        })
        if not category['name']:
            continue
        category['color'] = category['color'] or str(row.get('block_color') or '')
        block, tier = _block_label(str(row.get('full_block_name') or ''))
        if block and all(b['name'] != block for b in category['blocks']):
            category['blocks'].append({'name': block, 'tier': tier})
    result = [c for c in categories.values() if c['name']]
    for category in result:
        category['blocks'].sort(key=lambda b: (len(b['name']), b['name']))
    result.sort(key=lambda c: c['name'].lower())
    return result


def seat_categories_for_event_id(event_id: str) -> list[dict]:
    event = Event.objects.select_related('venue').filter(pk=event_id).first()
    return seat_categories(event) if event else []


# Ticket files ---------------------------------------------------------------------------------

def file_storage() -> Storage:
    """Same switch as delivered tickets (TICKET_STORAGE): LISTING_FILES_ROOT on this server, or a
    ``listings`` folder inside the private ticket prefix on S3."""
    if settings.TICKET_STORAGE == 's3':
        from checkout.supplier_webhooks import _s3_storage
        return _s3_storage(settings.TICKET_S3_BUCKET, f'{settings.TICKET_S3_PREFIX}/listings', settings.AWS_S3_REGION_NAME,
                           settings.AWS_ACCESS_KEY_ID, settings.AWS_SECRET_ACCESS_KEY)
    return FileSystemStorage(location=settings.LISTING_FILES_ROOT)


def sniff_type(head: bytes) -> str:
    """The real file type from its first bytes (never trust the name or the browser's type)."""
    if head.startswith(b'%PDF-'):
        return 'application/pdf'
    if head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if head.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    return ''


def save_ticket_file(listing: Listing, upload, mime_type: str) -> ListingFile:
    digest = hashlib.sha256()
    for chunk in upload.chunks():
        digest.update(chunk)
    upload.seek(0)
    name = f'{listing.pk}/{uuid.uuid4().hex}.{ALLOWED_FILE_TYPES[mime_type]}'
    path = file_storage().save(name, upload)
    original = re.sub(r'[^\w.\- ]+', '_', upload.name or 'ticket')[-120:] or 'ticket'
    return ListingFile.objects.create(
        listing=listing, file_name=original, mime_type=mime_type, path=path,
        size=upload.size, sha256=digest.hexdigest(),
    )


def delete_ticket_file(row: ListingFile) -> None:
    file_storage().delete(row.path)
    row.delete()


# Serialisation --------------------------------------------------------------------------------

STATUS_LABELS = dict(Listing.STATUS_CHOICES) | {Listing.STATUS_EXPIRED: 'Ended'}


def listing_payload(listing: Listing, detail: bool = False) -> dict:
    status = listing.effective_status
    data = {
        'id': str(listing.pk),
        'ref': listing.public_ref,
        'status': status,
        'status_label': STATUS_LABELS.get(status, status),
        'event': listing.event_snapshot,
        'event_id': listing.event_id,
        'quantity': listing.quantity,
        'seat_category': listing.seat_category,
        'block': listing.block,
        'row': listing.row,
        'currency': listing.currency,
        'price': str(listing.price),
        'quantity_sold': listing.quantity_sold,
        'ticket_type': listing.ticket_type.name,
        'file_count': getattr(listing, 'file_count', None) if not detail else listing.files.count(),
        'created_at': listing.created_at.isoformat(),
        'editable': status == Listing.STATUS_PENDING,
        'can_withdraw': status in Listing.OPEN_STATUSES,
    }
    if detail:
        data.update({
            'seat_category_id': listing.seat_category_id,
            'seats': listing.seats,
            'split': option_payload(listing.split),
            'seating': option_payload(listing.seating) if listing.seating_id else None,
            'ticket_type': option_payload(listing.ticket_type),
            'disclosures': [option_payload(o) for o in listing.disclosures.all()],
            'attributes': [option_payload(o) for o in listing.attributes.all()],
            'upload_later': listing.upload_later,
            'in_hand_date': listing.in_hand_date.isoformat(),
            'rejection_reason': listing.rejection_reason if listing.status == Listing.STATUS_REJECTED else '',
            'status_changed_at': listing.status_changed_at.isoformat(),
            'files': [
                {'id': f.pk, 'file_name': f.file_name, 'mime_type': f.mime_type, 'size': f.size,
                 'uploaded_at': f.uploaded_at.isoformat()}
                for f in listing.files.all()
            ],
            'can_upload': status in Listing.OPEN_STATUSES + (Listing.STATUS_SOLD,) and listing.ticket_type.allows_upload,
            'card': card_payload(listing),
            'sales': [sale_payload(sale) for sale in listing.sales.select_related('booking')],
        })
    return data


def card_payload(listing: Listing) -> dict | None:
    if not listing.card_payment_method_id:
        return None
    return {'brand': listing.card_brand, 'last4': listing.card_last4,
            'exp_month': listing.card_exp_month, 'exp_year': listing.card_exp_year}


def sale_payload(sale: ListingSale) -> dict:
    """What the seller sees about one sale: delivery and the hold on their card."""
    return {
        'quantity': sale.quantity, 'amount': str(sale.amount), 'currency': sale.currency,
        'delivery_status': sale.delivery_status, 'delivered_at': sale.delivered_at.isoformat() if sale.delivered_at else None,
        'hold_status': sale.hold_status, 'hold_amount': str(sale.hold_amount),
        'captured_amount': str(sale.captured_amount), 'created_at': sale.created_at.isoformat(),
    }


def status_counts(user) -> dict[str, int]:
    """Counts per effective status (open listings for past events count as ended)."""
    now = timezone.now()
    open_q = Q(status__in=Listing.OPEN_STATUSES)
    passed = Q(event_starts_at__lte=now)
    rows = Listing.objects.filter(user=user).aggregate(
        all=Count('pk'),
        pending=Count('pk', filter=Q(status=Listing.STATUS_PENDING) & ~passed),
        active=Count('pk', filter=Q(status=Listing.STATUS_ACTIVE) & ~passed),
        expired=Count('pk', filter=open_q & passed),
        sold=Count('pk', filter=Q(status=Listing.STATUS_SOLD)),
        rejected=Count('pk', filter=Q(status=Listing.STATUS_REJECTED)),
        withdrawn=Count('pk', filter=Q(status=Listing.STATUS_WITHDRAWN)),
    )
    return {key: value or 0 for key, value in rows.items()}
