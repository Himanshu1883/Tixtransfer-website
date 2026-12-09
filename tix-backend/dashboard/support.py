"""Read-only support queue built from actual customer orders."""
from datetime import timedelta

from django.db.models import Count
from django.utils import timezone

from checkout.models import Booking
from dashboard.customers import customer_orders
from dashboard.orders import order_stats


def support_context(request):
    stats = order_stats()
    stats['customers'] = customer_orders().order_by().values('customer_key').annotate(n=Count('pk')).count()
    stats['today'] = Booking.objects.filter(created_at__gte=timezone.now()-timedelta(hours=24)).count()
    stats['awaiting_seller'] = Booking.objects.filter(status=Booking.STATUS_AWAITING_CONFIRMATION).count()
    rows = list(Booking.objects.order_by('-created_at', '-pk')[:8])
    for row in rows:
        snapshot = row.event_snapshot if isinstance(row.event_snapshot, dict) else {}
        row.event_name = snapshot.get('match_name') or row.event_id
        row.customer_name = f'{row.first_name} {row.last_name}'.strip() or 'Guest'
        row.tone = 'green' if row.status == 'confirmed' else 'red' if row.status in ('failed','cancelled','refunded') else 'amber'
    return {'workspace':True, 'active':'dashboard', 'stats':stats, 'recent_orders':rows,
            'dashboard_today':timezone.localdate(), 'search_action':'/admin/orders/'}
