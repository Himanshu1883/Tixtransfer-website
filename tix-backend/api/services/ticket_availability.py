"""Database-only ticket availability filtering before counting and pagination."""
from datetime import timedelta
from django.conf import settings
from django.db.models import CharField, Exists, F, IntegerField, OuterRef, Q, Subquery, Sum, Value
from django.db import connections
from django.db.models.functions import Cast, Coalesce, Collate, Replace
from django.utils import timezone


def events_with_tickets(queryset):
    from checkout.models import Cart
    from listings.models import Listing
    from cms.event_lifecycle import upcoming_events

    def compatible_ref(name):
        ref = OuterRef(name)
        if connections[queryset.db].vendor == 'mysql':
            return Collate(ref, 'utf8mb4_unicode_ci')
        return ref

    now = timezone.now()
    # Match the card summary retention window; unknown/expired checks are not availability.
    max_age = int(getattr(settings, 'EVENT_PRICE_KEEP_SECONDS', 6 * 3600))
    supplier = Q(supplier_tickets_available=True,
                 inventory_checked_at__gte=now - timedelta(seconds=max_age))
    # Cart ticket IDs use UUID hex on both MySQL and SQLite. Subtract active checkout holds.
    held = (Cart.objects.filter(source=Cart.SOURCE_LISTING, status=Cart.STATUS_ACTIVE,
                ticket_id=compatible_ref('_ticket_hex'), hold_expires_at__gt=now)
            .order_by().values('ticket_id').annotate(total=Sum('quantity')).values('total'))
    listings = (Listing.objects.filter(event_id=compatible_ref('event_id'), status=Listing.STATUS_ACTIVE, price__gt=0)
        .exclude(event_starts_at__lte=now)
        .annotate(_ticket_hex=Replace(Cast('pk', output_field=CharField()), Value('-'), Value('')))
        .annotate(_held=Coalesce(Subquery(held[:1], output_field=IntegerField()), Value(0)))
        .filter(quantity__gt=F('quantity_sold') + F('_held')))
    return (upcoming_events(queryset, now=now)
            .alias(_has_seller_tickets=Exists(listings))
            .filter(supplier | Q(_has_seller_tickets=True)))
