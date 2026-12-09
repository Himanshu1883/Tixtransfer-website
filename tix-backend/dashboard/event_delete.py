"""Remove one catalog event and its CMS page. Orders and live listings are kept."""
from django.db import transaction

from api.models import Event, TicketRequest
from checkout.models import Booking
from cms.models import (
    EditionEvent,
    EditorialRevision,
    EventLifecycle,
    InventorySnapshot,
    LiveContentModule,
    SitePage,
    TranslationReview,
)
from cms.pages.kinds import ENTITY_EVENT
from cms.public_cache import bump_public_cache
from listings.models import Listing

CLOSED_BOOKINGS = (Booking.STATUS_CANCELLED, Booking.STATUS_REFUNDED, Booking.STATUS_PENDING_PAYMENT)


def event_cms_pages(event: Event):
    event_id = str(event.pk)
    pages = []
    for page in SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind=ENTITY_EVENT):
        extra = page.extra or {}
        identity = str(extra.get('catalog_id') or extra.get('event_id') or extra.get('entity_id') or '')
        if identity == event_id:
            pages.append(page)
    return pages


def deletion_blockers(event: Event) -> list[str]:
    event_id = str(event.pk)
    orders = Booking.objects.filter(event_id=event_id).exclude(status__in=CLOSED_BOOKINGS).count()
    listings = Listing.objects.filter(event_id=event_id, status__in=Listing.OPEN_STATUSES).count()
    blockers = []
    if orders:
        blockers.append(
            f'This event has {orders} order{"s" if orders != 1 else ""} that are not cancelled or refunded. '
            'Use Event lifecycle to cancel it instead of deleting the catalog record.'
        )
    if listings:
        blockers.append(
            f'This event has {listings} live or in-review listing{"s" if listings != 1 else ""}. '
            'Withdraw or reject those listings first.'
        )
    return blockers


@transaction.atomic
def delete_event(event: Event) -> None:
    blockers = deletion_blockers(event)
    if blockers:
        raise ValueError(blockers[0])
    event_id = str(event.pk)
    pages = event_cms_pages(event)
    page_ids = [page.pk for page in pages]
    EditorialRevision.objects.filter(page_id__in=page_ids).delete()
    TranslationReview.objects.filter(page_id__in=page_ids).delete()
    for page in pages:
        page.delete()
    EventLifecycle.objects.filter(event_id=event_id).delete()
    InventorySnapshot.objects.filter(event_id=event_id).delete()
    EditionEvent.objects.filter(event_id=event_id).delete()
    TicketRequest.objects.filter(event_id=event_id).delete()
    for module in LiveContentModule.objects.iterator(chunk_size=200):
        ids = [str(value) for value in (module.event_ids or [])]
        updates = []
        if event_id in ids:
            module.event_ids = [value for value in ids if value != event_id]
            updates.append('event_ids')
        if module.entity_id == event_id:
            module.entity_id = ''
            updates.append('entity_id')
        if updates:
            module.save(update_fields=updates)
    from api.services.inventory_invalidation import invalidate_event_inventory
    invalidate_event_inventory(event_id)
    event.delete()
    bump_public_cache()
