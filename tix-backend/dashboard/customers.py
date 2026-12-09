"""Read-only customer summaries from order contacts and payment evidence."""
from django.db import connections
from django.db.models import Case, CharField, Count, Exists, F, Max, OuterRef, Q, Value, When
from django.db.models.functions import Cast, Coalesce, Collate, Concat, Lower, NullIf, Replace, Trim
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from api.models import User
from checkout.models import Booking, Payment
from dashboard.auth import orders_access_required
from dashboard.query import paginate, querystring
from notifications.models import EmailMessage


def customer_orders():
    queryset = Booking.objects.all()
    def text(expression):
        # Production columns can have different collations. Normalize inputs before
        # NULLIF/COALESCE/CONCAT and the resulting identity before comparisons.
        return Collate(expression, 'utf8mb4_bin') if connections[queryset.db].vendor == 'mysql' else expression
    email = text(Lower(Trim(Coalesce(NullIf(Trim(text('email')), Value('')), text('user__email'), Value('')))))
    phone = text(Concat(Trim(text('dialing_code')), Trim(text('mobile'))))
    for character in (' ', '-', '(', ')', '+', '.'):
        phone = Replace(phone, Value(character), Value(''))
    return queryset.annotate(
        contact_email=email, contact_phone=text(phone), contact_name=text(Concat(text('first_name'), Value(' '), text('last_name'))),
        successful_payment=Exists(Payment.objects.filter(booking_id=OuterRef('pk'), status='succeeded')),
    ).annotate(customer_key=text(Case(
        When(~Q(contact_email=''), then=Concat(Value('email:'), F('contact_email'))),
        When(user_id__isnull=False, then=Concat(Value('user:'), Cast('user_id', CharField()))),
        When(~Q(mobile='') & ~Q(contact_phone=''), then=Concat(Value('phone:'), F('contact_phone'))),
        default=Concat(Value('order:'), Cast('pk', CharField())), output_field=CharField(),
    )))


def payment_counts(queryset):
    return queryset.aggregate(total=Count('pk'), unpaid=Count('pk', filter=Q(paid_at__isnull=True, successful_payment=False)))


def contact_for(order):
    name = ' '.join(filter(None, [order.first_name.strip(), order.last_name.strip()]))
    return {'name': name or (order.user.name if order.user else '') or 'Guest customer',
            'email': order.email.strip() or (order.user.email if order.user else ''),
            'phone': ' '.join(filter(None, [order.dialing_code.strip(), order.mobile.strip()])) if order.mobile.strip() else '',
            'initials': ''.join(part[0] for part in (name or 'Guest').split()[:2]).upper()}


@orders_access_required
def customer_list(request):
    from dashboard.views import _base_context
    orders = customer_orders()
    groups = orders.order_by().values('customer_key').annotate(
        total_orders=Count('pk'), unpaid_orders=Count('pk', filter=Q(paid_at__isnull=True, successful_payment=False)),
        last_order=Max('created_at'), contact_id=Max('pk'),
    )
    stats = payment_counts(orders)
    stats['customers'] = groups.count()
    stats['paid'] = stats['total'] - stats['unpaid']
    search = request.GET.get('q', '').strip()
    if search:
        matching = orders.filter(Q(contact_name__icontains=search)
                                 | Q(email__icontains=search) | Q(mobile__icontains=search)
                                 | Q(user__name__icontains=search) | Q(user__email__icontains=search)).order_by().values('customer_key')
        groups = groups.filter(customer_key__in=matching)
    payment = request.GET.get('payment', '')
    if payment == 'unpaid':
        groups = groups.filter(unpaid_orders__gt=0)
    elif payment == 'paid':
        groups = groups.filter(unpaid_orders=0)
    else:
        payment = ''
    ordering = request.GET.get('ordering', 'recent')
    orderings = {'recent': '-last_order', 'orders': '-total_orders', 'unpaid': '-unpaid_orders'}
    if ordering not in orderings:
        ordering = 'recent'
    groups = groups.order_by(orderings[ordering], 'customer_key')
    page_obj = paginate(request, groups, per_page=25)
    rows = list(page_obj.object_list)
    contacts = Booking.objects.select_related('user').in_bulk([r['contact_id'] for r in rows])
    for row in rows:
        row.update(contact_for(contacts[row['contact_id']]))
        row['paid_orders'] = row['total_orders'] - row['unpaid_orders']
    emails = {row['email'].strip().lower() for row in rows if row['email']}
    verified_emails = set(User.objects.annotate(normalized_email=Lower(Trim('email'))).filter(
        normalized_email__in=emails, email_verified_at__isnull=False,
    ).values_list('normalized_email', flat=True))
    for row in rows:
        row['email_verified'] = row['email'].strip().lower() in verified_emails
    return render(request, 'dashboard/customers/list.html', _base_context(
        request, active='customers', team_directory=True, title='Customers', rows=rows, stats=stats,
        search=search, payment_filter=payment, ordering=ordering, page_obj=page_obj,
        result_count=page_obj.paginator.count, querystring=querystring(request),
        page_numbers=list(page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=1)),
        dashboard_today=timezone.localdate(),
    ))


@orders_access_required
def customer_detail(request, pk):
    from dashboard.views import _base_context
    orders = customer_orders()
    anchor = get_object_or_404(orders, pk=pk)
    orders = orders.filter(customer_key=anchor.customer_key).order_by('-created_at', '-pk')
    contact = contact_for(orders.select_related('user').first())
    stats = payment_counts(orders)
    stats['paid'] = stats['total'] - stats['unpaid']
    page_obj = paginate(request, orders, per_page=25)
    # Emails to this customer: by address, or by their account (set on customer-facing emails only).
    user_ids = [pk for pk in orders.values_list('user_id', flat=True).distinct() if pk]
    emails = EmailMessage.objects.filter((Q(to__iexact=contact['email']) if contact['email'] else Q(pk__in=[]))
                                         | Q(user_id__in=user_ids)).order_by('-created_at', '-pk')[:30]
    return render(request, 'dashboard/customers/detail.html', _base_context(
        request, active='customers', team_directory=True, title=contact['name'], contact=contact, stats=stats,
        emails=emails,
        page_obj=page_obj, orders=page_obj.object_list, result_count=page_obj.paginator.count,
        querystring=querystring(request), dashboard_today=timezone.localdate(),
        page_numbers=list(page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=1)),
    ))
