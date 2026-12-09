import json

from django.contrib import messages
from django.core.cache import cache
from django.db import transaction
from django.db.models import Case, CharField, Count, F, Q, Value, When
from django.db.models.functions import TruncMonth
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import slugify

from api.models import Category, City, Country, Event, Performer, Tournament, User, Venue
from checkout.booking import book_paid_order, booking_enabled, check_supplier_status, log_event, refund_booking
from checkout import supplier_webhooks
from checkout.models import Booking, BookingTicketFile, Cart
from dashboard.auth import admin_only_required, admin_required, orders_access_required, get_dashboard_user, login_user, logout_user
from dashboard.filters import (
    apply_category_list_filters,
    apply_event_list_filters,
    apply_performer_list_filters,
    apply_tournament_list_filters,
    apply_backend_user_list_filters,
    apply_user_list_filters,
    backend_user_list_filters,
    apply_venue_list_filters,
    category_list_filters,
    embedded_event_list_filters,
    performer_list_filters,
    tournament_list_filters,
    user_list_filters,
    venue_list_filters,
)
from dashboard.forms import (
    BackendUserForm,
    CategoryForm,
    EventForm,
    LoginForm,
    CityForm,
    CountryForm,
    EventCatalogEditForm,
    PerformerForm,
    StorefrontUserForm,
    TournamentForm,
    VenueForm,
)
from dashboard.breadcrumbs import build_breadcrumbs
from dashboard.query import list_context, paginate, querystring
from dashboard.orders import (
    STATUS_OPTIONS,
    enrich_order_rows,
    export_orders,
    filter_orders,
    order_currencies,
    order_stats,
    revenue_summary,
)


def login_view(request):
    if get_dashboard_user(request):
        return redirect('dashboard:home')
    form = LoginForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = User.objects.filter(email__iexact=form.cleaned_data['email']).first()
        if (
            user
            and user.is_active
            and user.role in User.BACKEND_ROLES
            and user.check_password(form.cleaned_data['password'])
        ):
            login_user(request, user)
            return redirect('dashboard:home')
        messages.error(request, 'Invalid credentials or account not authorized for the dashboard.')
    return render(request, 'dashboard/login.html', {'form': form})


def logout_view(request):
    logout_user(request)
    return redirect('dashboard:login')


_CATALOG_NAV_TREE_CACHE_KEY = 'dashboard:catalog_nav_tree:v1'
_CATALOG_NAV_TREE_TTL = 120


def _sidebar_tree():
    from redis.exceptions import RedisError
    cache_available = True
    try:
        cached = cache.get(_CATALOG_NAV_TREE_CACHE_KEY)
    except (RedisError, OSError):
        cached, cache_available = None, False
    if cached is not None:
        return cached
    parents = list(
        Category.objects.filter(parent__isnull=True)
        .prefetch_related('children__tournaments')
        .order_by('name')
    )
    if cache_available:
        try:
            cache.set(_CATALOG_NAV_TREE_CACHE_KEY, parents, _CATALOG_NAV_TREE_TTL)
        except (RedisError, OSError):
            pass  # Optional navigation cache; the fresh database rows remain usable.
    return parents


def _base_context(request, **extra):
    user = getattr(request, 'dashboard_user', None)
    from dashboard.navigation import admin_navigation
    context = {
        'admin_filter_errors': getattr(request, 'admin_filter_errors', []),
        'admin_navigation': admin_navigation(extra.get('active', ''), bool(user and user.role == User.ROLE_ADMIN), bool(user and user.role == User.ROLE_SUPPORT)),
        'dashboard_user': user,
        'dashboard_is_admin': bool(user and user.role == User.ROLE_ADMIN),
        'dashboard_is_marketing': bool(user and user.role == User.ROLE_MARKETING),
        'dashboard_is_support': bool(user and user.role == User.ROLE_SUPPORT),
        'dashboard_can_view_orders': bool(user and user.role in (User.ROLE_ADMIN, User.ROLE_SUPPORT)),
        'breadcrumbs': build_breadcrumbs(request, extra),
    }
    context.update(extra)
    from django.urls import reverse
    context['page_back_href'] = next(
        (crumb['url'] for crumb in reversed(context['breadcrumbs'])
         if crumb.get('url') and crumb['url'] != request.path),
        reverse('dashboard:home'),
    )
    if user and user.role in (User.ROLE_ADMIN, User.ROLE_MARKETING):
        from django.urls import reverse
        from cms.models import SitePage
        from dashboard.cms.views import _page_settings_href
        page = extra.get('cms_page') or extra.get('page')
        if not isinstance(page, SitePage):
            page = getattr(extra.get('page_section') or extra.get('section'), 'page', None)
        context['global_page_settings_href'] = (
            _page_settings_href(page, request) if isinstance(page, SitePage) and page.pk else None
        ) or reverse('dashboard:seo-manager')
        from dashboard.cms.arabic_panel import panel_for_request
        context['arabic_panel'] = panel_for_request(request, context)
    return context


_DONUT_COLORS = (
    '#1fb361',
    '#f03a50',
    '#4b8ef0',
    '#fa9445',
    '#16bec6',
    '#c4c9d3',
)

_CHART_BAR_MAX_HEIGHT = 156
_CHART_BAR_BASE_Y = 176


def _dashboard_category_segments(total_events: int, top_n: int = 5):
    if total_events <= 0:
        return []

    rows = list(
        Event.objects.annotate(
            bucket=Case(
                When(parent_category_name='', then=Value('Uncategorized')),
                default=F('parent_category_name'),
                output_field=CharField(),
            )
        )
        .values('bucket')
        .annotate(count=Count('event_id'))
        .order_by('-count')
    )
    if not rows:
        return []

    top = rows[:top_n]
    others_count = sum(row['count'] for row in rows[top_n:])
    segments = []
    offset = 0.0
    color_idx = 0
    for row in top:
        percent = round((row['count'] / total_events) * 100, 1)
        remainder = max(0.0, 100.0 - percent)
        segments.append(
            {
                'name': row['bucket'],
                'count': row['count'],
                'percent': percent,
                'color': _DONUT_COLORS[color_idx % len(_DONUT_COLORS)],
                'dasharray': f'{percent} {remainder}',
                'dashoffset': -offset,
            }
        )
        offset += percent
        color_idx += 1
    if others_count:
        percent = round((others_count / total_events) * 100, 1)
        remainder = max(0.0, 100.0 - percent)
        segments.append(
            {
                'name': 'Others',
                'count': others_count,
                'percent': percent,
                'color': _DONUT_COLORS[color_idx % len(_DONUT_COLORS)],
                'dasharray': f'{percent} {remainder}',
                'dashoffset': -offset,
            }
        )
    return segments


def _dashboard_event_timeline_bars(max_bars: int = 24):
    points = list(
        Event.objects.filter(match_date__isnull=False)
        .annotate(period=TruncMonth('match_date'))
        .values('period')
        .annotate(count=Count('event_id'))
        .order_by('period')
    )
    if not points:
        return []

    points = points[-max_bars:]
    max_count = max(point['count'] for point in points) or 1
    bar_count = len(points)
    gap = 4
    chart_width = 616
    bar_width = max(4.0, (chart_width - gap * (bar_count - 1)) / bar_count)

    bars = []
    x = 24.0
    for point in points:
        height = (point['count'] / max_count) * _CHART_BAR_MAX_HEIGHT
        bars.append(
            {
                'x': round(x, 2),
                'y': round(_CHART_BAR_BASE_Y - height, 2),
                'width': round(bar_width, 2),
                'height': round(height, 2),
                'count': point['count'],
                'label': point['period'].strftime('%b %Y') if point['period'] else '',
            }
        )
        x += bar_width + gap
    return bars


def _dashboard_top_venues(limit: int = 5):
    counts = list(Event.objects.exclude(venue_id=None).order_by()
                  .values('venue_id').annotate(total=Count('pk'))
                  .order_by('-total', 'venue_id')[:limit])
    records = Venue.objects.only('pk', 'name', 'image', 'city_name').in_bulk(
        row['venue_id'] for row in counts)
    venues = []
    for row in counts:
        venue = records.get(row['venue_id'])
        if venue is not None:
            venue.event_count = row['total']
            venues.append(venue)
    if not venues:
        return []
    max_events = venues[0].event_count or 1
    return [
        {
            'venue': venue,
            'event_count': venue.event_count,
            'bar_width': round((venue.event_count / max_events) * 100, 1),
        }
        for venue in venues
    ]


def _dashboard_top_performers(limit: int = 5):
    # Aggregate each side separately: joining home and away events multiplies
    # rows for prolific performers before DISTINCT can remove the duplicates.
    from collections import Counter
    totals = Counter()
    for field in ('performer_a_id', 'performer_b_id'):
        for row in Event.objects.exclude(**{field: None}).order_by().values(field).annotate(total=Count('pk')):
            totals[row[field]] += row['total']
    ranked = sorted(totals.items(), key=lambda item: (-item[1], item[0]))[:limit]
    records = Performer.objects.only('pk', 'name', 'image').in_bulk(pk for pk, _ in ranked)
    performers = []
    for pk, total in ranked:
        performer = records.get(pk)
        if performer is not None:
            performer.event_count = total
            performers.append(performer)
    if not performers:
        return []
    max_events = performers[0].event_count or 1
    return [
        {
            'performer': performer,
            'event_count': performer.event_count,
            'bar_width': round((performer.event_count / max_events) * 100, 1),
        }
        for performer in performers
    ]


REFUNDABLE = (Booking.STATUS_PAID, Booking.STATUS_FAILED, Booking.STATUS_AWAITING_CONFIRMATION,
              Booking.STATUS_CONFIRMED, Booking.STATUS_PARTIALLY_FULFILLED, Booking.STATUS_FULFILLED)

BOOKING_BADGES = {
    Booking.STATUS_PENDING_PAYMENT: 'dash-badge--pending',
    Booking.STATUS_PAID: 'dash-badge--shipped',
    Booking.STATUS_BOOKING: 'dash-badge--shipped',
    Booking.STATUS_AWAITING_CONFIRMATION: 'dash-badge--pending',
    Booking.STATUS_CONFIRMED: 'dash-badge--confirmed',
    Booking.STATUS_PARTIALLY_FULFILLED: 'dash-badge--shipped',
    Booking.STATUS_FULFILLED: 'dash-badge--confirmed',
    Booking.STATUS_FAILED: 'dash-badge--cancelled',
    Booking.STATUS_CANCELLED: 'dash-badge--cancelled',
    Booking.STATUS_REFUNDED: 'dash-badge--cancelled',
}


def _dashboard_order_rows(bookings):
    rows = []
    for booking in bookings:
        event = booking.event_snapshot if isinstance(booking.event_snapshot, dict) else {}
        ticket = booking.ticket_snapshot if isinstance(booking.ticket_snapshot, dict) else {}
        payment = booking.payments.first()
        rows.append({
            'booking': booking,
            'customer': f'{booking.first_name} {booking.last_name}'.strip(),
            'event': event.get('match_name') or booking.event_id,
            'event_date': event.get('match_date') or '',
            'ticket': ticket.get('category') or ticket.get('seat_category') or booking.ticket_id,
            'amount': booking.total,
            'currency': booking.currency,
            'status': booking.status,
            'status_label': booking.get_status_display(),
            'status_class': BOOKING_BADGES.get(booking.status, ''),
            'payment_status': payment.status if payment else '',
        })
    return rows


@admin_required
def dashboard_home(request):
    if request.dashboard_user.role == User.ROLE_SUPPORT:
        from dashboard.support import support_context
        return render(request, 'dashboard/home_support.html', _base_context(request, **support_context(request)))
    if request.dashboard_user.role == User.ROLE_MARKETING:
        from dashboard.marketing import marketing_context
        return render(request, 'dashboard/home_marketing.html', _base_context(request, **marketing_context(request)))
    total_events = Event.objects.count()
    stats = {
        'parents': Category.objects.filter(parent__isnull=True).count(),
        'subcategories': Category.objects.filter(parent__isnull=False).count(),
        'categories': Category.objects.count(),
        'tournaments': Tournament.objects.count(),
        'events': total_events,
        'venues': Venue.objects.count(),
        'performers': Performer.objects.count(),
        'users': User.objects.filter(role=User.ROLE_USER, is_active=True).count(),
    }
    recent_events = Event.objects.select_related('tournament', 'venue').order_by('-synced_at', 'event_id')[:5]
    recent_orders = _dashboard_order_rows(Booking.objects.prefetch_related('payments').order_by('-created_at')[:5])
    from dashboard.overview import event_calendar, overview_cards

    enrich_order_rows(recent_orders)
    return render(
        request,
        'dashboard/home.html',
        _base_context(
            request,
            stats=stats,
            recent_events=recent_events,
            recent_orders=recent_orders,
            category_segments=_dashboard_category_segments(total_events),
            event_calendar=event_calendar(request.GET.get('year')),
            overview_cards=overview_cards(stats),
            display_stats={key: f'{value:,}' for key, value in stats.items()},
            dashboard_today=timezone.localdate(),
            top_venues=_dashboard_top_venues(),
            top_performers=_dashboard_top_performers(),
            active='dashboard',
        ),
    )


@orders_access_required
def order_list(request):
    """Orders & reservations: bookings only (an order exists once the customer reaches payment)."""
    queryset, filters = filter_orders(request.GET)
    if request.GET.get('export') == 'csv':
        return export_orders(queryset, request.GET.getlist('selected'), _dashboard_order_rows)

    page_obj = paginate(request, queryset, per_page=filters['per_page'])
    rows = _dashboard_order_rows(page_obj.object_list)
    details = enrich_order_rows(rows)
    revenue_period, revenue_totals = revenue_summary(request.GET.get('revenue_period', 'all'))
    from dashboard.orders import order_activity, order_filter_options
    return render(
        request, 'dashboard/orders/list.html',
        _base_context(
            request, active='orders', orders=rows, order_details=details, order_stats=order_stats(),
            status_options=STATUS_OPTIONS, currencies=order_currencies(),
            orders_modern=True, dashboard_today=timezone.localdate(), order_activity=order_activity(), **order_filter_options(),
            tabs_querystring=querystring(request, exclude=('page', 'status', 'bucket', 'export', 'selected')),
            revenue_period=revenue_period, revenue_totals=revenue_totals,
            page_obj=page_obj, result_count=page_obj.paginator.count,
            page_range=page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=1, on_ends=1),
            page_sizes=(10, 25, 50, 100),
            querystring=querystring(request, exclude=('page', 'export', 'selected')),
            sort_querystring=querystring(request, exclude=('page', 'sort', 'export', 'selected')),
            **filters,
        ),
    )


@orders_access_required
def order_detail(request, pk):
    """One order with every step: customer, tickets, attendees, payments, SeatsBrokers, history."""
    booking = get_object_or_404(Booking.objects.select_related('user', 'cart').prefetch_related('payments', 'events'), pk=pk)
    if request.method == 'POST':
        action = request.POST.get('action')
        from_listing = booking.source == Cart.SOURCE_LISTING
        if booking.source == Cart.SOURCE_ONEBOX:
            messages.error(request, 'This partner / affiliate order is managed in the 1Boxoffice admin — '
                                    'payment, booking, emails and refunds happen there.')
        elif action == 'retry' and from_listing:
            messages.error(request, 'Customer-listing orders aren’t booked with SeatsBrokers — deliver them from Customer listings.')
        elif action == 'retry' and booking.status in (Booking.STATUS_PAID, Booking.STATUS_FAILED):
            if not booking_enabled():
                messages.error(request, 'Booking with SeatsBrokers is switched off (SEATSBROKERS_BOOKING_ENABLED).')
            else:
                if booking.status == Booking.STATUS_FAILED:
                    booking.status = Booking.STATUS_PAID
                    booking.save(update_fields=['status', 'updated_at'])
                log_event(booking, 'admin', f'Retry booking requested by {request.dashboard_user.email}.')
                book_paid_order(booking.pk, force=True)
                booking.refresh_from_db()
                messages.success(request, f'Booking attempt finished: {booking.get_status_display()}.')
        elif action == 'check_supplier' and booking.supplier_booking_no:
            status = check_supplier_status(booking)
            messages.success(request, f'SeatsBrokers status: {status}.') if status else messages.error(
                request, 'Could not read the status from SeatsBrokers — see the history below.')
        elif action == 'resend_tickets':
            latest = booking.deliveries.first()
            if latest and supplier_webhooks.send_tickets_email(latest.pk, force=True):
                log_event(booking, 'admin', f'Tickets email resent by {request.dashboard_user.email}.')
                messages.success(request, f'Tickets email sent to {booking.email}.')
            else:
                messages.error(request, 'The tickets email could not be sent — see the history below.')
        elif action == 'refund' and booking.status in REFUNDABLE:
            if refund_booking(booking, reason='Refunded from admin', by=request.dashboard_user.email):
                messages.success(request, f'{booking.booking_no} refunded in full.')
            else:
                messages.error(request, 'The refund did not go through — see the history below.')
        return redirect('dashboard:order-detail', pk=booking.pk)

    from dashboard.order_detail import order_detail_context
    return render(
        request,
        'dashboard/orders/detail.html',
        _base_context(
            request,
            **order_detail_context(booking),
            booking_enabled=booking_enabled(),
            listing_sale=getattr(booking, 'listing_sale', None) if booking.source == Cart.SOURCE_LISTING else None,
            can_retry=(request.dashboard_user.is_admin and booking.source == Cart.SOURCE_SEATSBROKERS
                       and booking.status in (Booking.STATUS_PAID, Booking.STATUS_FAILED)),
            can_refund=(request.dashboard_user.is_admin and booking.status in REFUNDABLE
                        and booking.source != Cart.SOURCE_ONEBOX),
            can_check_supplier=request.dashboard_user.is_admin and bool(booking.supplier_booking_no),
            can_resend_tickets=(request.dashboard_user.is_admin and booking.deliveries.exists()
                                and booking.source != Cart.SOURCE_ONEBOX),
            emails=list(booking.emails.order_by('-created_at', '-pk')[:50]),
            active='orders',
        ),
    )


@admin_only_required
def order_file(request, pk, file_id):
    """A delivered ticket / instructions / proof-of-delivery file of an order (admin only)."""
    file = get_object_or_404(BookingTicketFile, pk=file_id, delivery__booking_id=pk)
    if not file.path:
        raise Http404
    try:
        handle = supplier_webhooks.open_file(file)
    except FileNotFoundError as exc:
        raise Http404 from exc
    return FileResponse(handle, content_type=file.mime_type or 'application/octet-stream',
                        filename=file.file_name or 'ticket.pdf')


@admin_required
def category_list(request):
    queryset = Category.objects.select_related('parent').annotate(
        tournament_count=Count('tournaments', distinct=True),
        event_count=Count('events', distinct=True),
    )
    queryset = apply_category_list_filters(queryset, request)
    page_obj = paginate(request, queryset, per_page=50)
    filter_ctx = list_context(
        request,
        clear_url=request.path,
        filters=category_list_filters(request),
        page_obj=page_obj,
        result_count=page_obj.paginator.count,
    )
    return render(
        request,
        'dashboard/categories/list.html',
        _base_context(
            request,
            categories=page_obj.object_list,
            active='categories',
            **filter_ctx,
        ),
    )


@admin_required
def category_detail(request, pk):
    category = get_object_or_404(Category.objects.select_related('parent'), pk=pk)
    children = category.children.annotate(tournament_count=Count('tournaments'))
    tournaments = category.tournaments.all()
    event_scope = Event.objects.filter(Q(category=category) | Q(category__parent=category))
    events_qs = event_scope.select_related('tournament', 'venue')
    events_qs = apply_event_list_filters(events_qs, request)
    events_page = paginate(request, events_qs, per_page=25)
    filter_ctx = list_context(
        request,
        clear_url=request.path,
        filters=embedded_event_list_filters(request),
        page_obj=events_page,
        result_count=events_page.paginator.count,
    )
    return render(
        request,
        'dashboard/categories/detail.html',
        _base_context(
            request,
            category=category,
            children=children,
            tournaments=tournaments,
            events=events_page.object_list,
            active='categories',
            **filter_ctx,
        ),
    )


@admin_required
def category_edit(request, pk):
    category = get_object_or_404(Category.objects.select_related('parent'), pk=pk)
    form = CategoryForm(request.POST or None, instance=category)
    if request.method == 'POST' and form.is_valid():
        obj = form.save(commit=False)
        obj.slug = slugify(obj.name)
        obj.save()
        messages.success(request, 'Category updated.')
        return redirect('dashboard:category-detail', pk=obj.pk)
    return render(
        request,
        'dashboard/form.html',
        _base_context(
            request,
            form=form,
            category=category,
            title=f'Edit category · {category.name}',
            cancel_url=f'/admin/categories/{category.pk}/',
            active='categories',
        ),
    )


@admin_required
def tournament_list(request):
    from dashboard.tournament_catalog import tournament_catalog_context
    return render(request, 'dashboard/tournaments/list.html', _base_context(request, **tournament_catalog_context(request)))


@admin_required
def tournament_detail(request, pk):
    tournament = get_object_or_404(
        Tournament.objects.select_related('category', 'category__parent'),
        pk=pk,
    )
    event_scope = tournament.events.all()
    events_qs = event_scope.select_related('venue', 'performer_a', 'performer_b')
    events_qs = apply_event_list_filters(events_qs, request)
    events_page = paginate(request, events_qs, per_page=25)
    filter_ctx = list_context(
        request,
        clear_url=request.path,
        filters=embedded_event_list_filters(request),
        page_obj=events_page,
        result_count=events_page.paginator.count,
    )
    return render(
        request,
        'dashboard/tournaments/detail.html',
        _base_context(
            request,
            tournament=tournament,
            events=events_page.object_list,
            active='tournaments',
            **filter_ctx,
        ),
    )


@admin_required
def tournament_edit(request, pk):
    tournament = get_object_or_404(Tournament, pk=pk)
    form = TournamentForm(request.POST or None, request.FILES or None, instance=tournament, upload_request=request)
    if request.method == 'POST' and form.is_valid():
        obj = form.save(commit=False)
        if obj.category:
            obj.category_name = obj.category.name
            obj.parent_category_name = obj.category.parent.name if obj.category.parent else ''
        obj.save()
        from cms.pages.entity_storefront_href import clear_entity_page_href_index_cache
        from cms.public_cache import bump_public_cache

        clear_entity_page_href_index_cache()
        bump_public_cache()
        from dashboard.filters import invalidate_tournament_filter_options_cache

        invalidate_tournament_filter_options_cache()
        messages.success(request, 'Tournament updated.')
        if request.POST.get('_continue') == '1':
            return redirect('dashboard:tournament-edit', pk=obj.pk)
        return redirect('dashboard:tournament-detail', pk=obj.pk)
    from dashboard.tournament_catalog import tournament_editor_context
    return render(
        request,
        'dashboard/tournaments/edit.html',
        _base_context(
            request,
            form=form,
            tournament=tournament,
            title=f'Edit tournament · {tournament.tournament_name}',
            cancel_url=f'/admin/tournaments/{tournament.pk}/',
            active='tournaments',
            **tournament_editor_context(tournament, form),
        ),
    )


@admin_required
def event_list(request):
    from dashboard.event_directory import event_directory_context
    return render(request, 'dashboard/events/list.html', _base_context(
        request, event_form=EventForm(), open_add_modal=request.GET.get('add') == '1',
        **event_directory_context(request),
    ))


@admin_required
def event_default_images(request):
    from django.core.exceptions import ValidationError

    from cms.event_defaults import DEFAULTS, ensure_default_images, replace_default_image
    from cms.image_validation import validate_image

    if request.method == 'POST':
        changed = []
        for key, spec in DEFAULTS.items():
            upload = request.FILES.get(key)
            if not upload:
                continue
            try:
                validate_image(upload)
            except ValidationError as exc:
                messages.error(request, f'{spec["label"]}: {" ".join(exc.messages)}')
                continue
            replace_default_image(key, upload, request)
            changed.append(spec['label'])
        if changed:
            messages.success(request, f'Default image updated: {", ".join(changed)}.')
        elif not request.FILES:
            messages.error(request, 'Choose an image to upload.')
        return redirect('dashboard:event-default-images')
    try:
        rows = ensure_default_images(request)
    except Exception:
        messages.error(request, 'The default images could not be saved. Try the upload again.')
        rows = []
    return render(
        request,
        'dashboard/events/default_images.html',
        _base_context(
            request,
            rows=rows,
            active='event-default-images',
            title='Default event images',
        ),
    )


@admin_required
def event_add(request):
    form = EventForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        event = form.save()
        messages.success(request, f'Event “{event.match_name}” created.')
        return redirect('dashboard:event-detail', pk=event.pk)
    return render(
        request,
        'dashboard/form.html',
        _base_context(
            request,
            form=form,
            title='Add event',
            cancel_url='/admin/events/',
            active='events',
        ),
    )


@admin_required
def event_detail(request, pk):
    event = get_object_or_404(
        Event.objects.select_related(
            'tournament', 'category', 'category__parent', 'venue', 'performer_a', 'performer_b'
        ),
        pk=pk,
    )
    return render(
        request,
        'dashboard/events/detail.html',
        _base_context(request, event=event, active='events'),
    )


@admin_required
def event_edit(request, pk):
    from dashboard.event_editor import event_editor_context
    event = get_object_or_404(Event, pk=pk)
    form = EventCatalogEditForm(
        request.POST or None,
        request.FILES or None,
        instance=event,
        upload_request=request,
    )
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Event catalog updated. Changes apply across the site and sync will not overwrite them.')
        return redirect('dashboard:event-detail', pk=event.pk)
    return render(
        request,
        'dashboard/events/edit.html',
        _base_context(
            request,
            form=form,
            event=event,
            title=f'Edit catalog · {event.match_name}',
            cancel_url=f'/admin/events/{event.pk}/',
            active='events', **event_editor_context(form),
        ),
    )


@admin_required
def event_delete(request, pk):
    from dashboard.event_delete import delete_event, deletion_blockers, event_cms_pages
    event = get_object_or_404(Event, pk=pk)
    blockers = deletion_blockers(event)
    cms_pages = event_cms_pages(event)
    if request.method == 'POST':
        if blockers:
            messages.error(request, blockers[0])
            return redirect('dashboard:event-delete', pk=event.pk)
        label = event.match_name or event.pk
        try:
            delete_event(event)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect('dashboard:event-delete', pk=pk)
        messages.success(request, f'Event “{label}” deleted.')
        return redirect('dashboard:events')
    return render(
        request,
        'dashboard/events/delete.html',
        _base_context(
            request,
            event=event,
            blockers=blockers,
            cms_pages=cms_pages,
            active='events',
        ),
    )


@admin_required
def venue_list(request):
    from dashboard.venue_directory import venue_directory_context
    return render(request, 'dashboard/venues/list.html', _base_context(
        request, **venue_directory_context(request),
    ))


@admin_required
def venue_edit(request, pk):
    venue = get_object_or_404(Venue, pk=pk)
    form = VenueForm(request.POST or None, request.FILES or None, instance=venue, upload_request=request)
    if request.method == 'POST' and form.is_valid():
        form.save()
        from cms.public_cache import bump_public_cache

        bump_public_cache()
        messages.success(request, 'Venue updated.')
        return redirect('dashboard:venues')
    return render(
        request,
        'dashboard/form.html',
        _base_context(
            request,
            form=form,
            venue=venue,
            title=f'Edit venue · {venue.name}',
            cancel_url='/admin/venues/',
            active='venues',
        ),
    )


def _catalog_place_list(request, model, template, active, entity_kind=''):
    queryset = model.objects.all()
    query = (request.GET.get('q') or '').strip()
    if query:
        queryset = queryset.filter(name__icontains=query)
    page_obj = paginate(request, queryset, per_page=50)
    rows = list(page_obj.object_list)
    if entity_kind:
        # Each row's storefront detail page (seed_city_pages / seed_country_pages), for "Edit page".
        from cms.models import SitePage

        slugs = {
            str(catalog_id): slug for catalog_id, slug in SitePage.objects.filter(
                extra__entity_kind=entity_kind, extra__catalog_id__in=[str(row.pk) for row in rows],
            ).values_list('extra__catalog_id', 'slug')
        }
        for row in rows:
            row.cms_page_slug = slugs.get(str(row.pk), '')
    return render(
        request,
        template,
        _base_context(
            request,
            rows=rows,
            page_obj=page_obj,
            search=query,
            active=active,
        ),
    )


@admin_required
def city_list(request):
    return _catalog_place_list(request, City, 'dashboard/cities/list.html', 'cities', entity_kind='city')


@admin_required
def city_edit(request, pk=None):
    city = get_object_or_404(City, pk=pk) if pk else None
    form = CityForm(request.POST or None, request.FILES or None, instance=city, upload_request=request)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'City saved. Uploaded images are stored in S3.')
        return redirect('dashboard:cities')
    return render(
        request,
        'dashboard/form.html',
        _base_context(
            request,
            form=form,
            title='Edit city' if city else 'Add city',
            cancel_url='/admin/cities/',
            active='cities',
        ),
    )


@admin_required
def country_list(request):
    return _catalog_place_list(request, Country, 'dashboard/countries/list.html', 'countries', entity_kind='country')


@admin_required
def country_edit(request, pk=None):
    country = get_object_or_404(Country, pk=pk) if pk else None
    form = CountryForm(request.POST or None, request.FILES or None, instance=country, upload_request=request)
    if request.method == 'POST' and form.is_valid():
        from cms.content.place_pages import COUNTRY, seed_place_page

        # Directory cards must have a detail page, including countries without
        # fixtures. The helper preserves existing editorial content and SEO.
        with transaction.atomic():
            saved_country = form.save()
            seed_place_page(COUNTRY, saved_country, None)
        messages.success(request, 'Country saved. Uploaded images are stored in S3.')
        return redirect('dashboard:countries')
    return render(
        request,
        'dashboard/form.html',
        _base_context(
            request,
            form=form,
            title='Edit country' if country else 'Add country',
            cancel_url='/admin/countries/',
            active='countries',
        ),
    )


@admin_required
def performer_list(request):
    queryset = Performer.objects.all()
    queryset = apply_performer_list_filters(queryset, request)
    page_obj = paginate(request, queryset, per_page=50)
    filter_ctx = list_context(
        request,
        clear_url=request.path,
        filters=performer_list_filters(request),
        page_obj=page_obj,
        result_count=page_obj.paginator.count,
    )
    return render(
        request,
        'dashboard/performers/list.html',
        _base_context(
            request,
            performers=page_obj.object_list,
            active='performers',
            **filter_ctx,
        ),
    )


@admin_required
def performer_edit(request, pk):
    performer = get_object_or_404(Performer, pk=pk)
    form = PerformerForm(
        request.POST or None,
        request.FILES or None,
        instance=performer,
        upload_request=request,
    )
    if request.method == 'POST' and form.is_valid():
        from django.db import transaction
        with transaction.atomic():
            form.save()
        from cms.pages.entity_storefront_href import clear_entity_page_href_index_cache
        from cms.public_cache import bump_public_cache

        clear_entity_page_href_index_cache()
        bump_public_cache()
        messages.success(request, 'Performer updated.')
        return redirect('dashboard:performers')
    return render(
        request,
        'dashboard/form.html',
        _base_context(
            request,
            form=form,
            performer=performer,
            title=f'Edit performer · {performer.name}',
            cancel_url='/admin/performers/',
            active='performers',
        ),
    )


@admin_only_required
def user_list(request):
    queryset = User.objects.filter(role=User.ROLE_USER)
    queryset = apply_user_list_filters(queryset, request)
    page_obj = paginate(request, queryset, per_page=50)
    filter_ctx = list_context(
        request,
        clear_url=request.path,
        filters=user_list_filters(request),
        page_obj=page_obj,
        result_count=page_obj.paginator.count,
    )
    return render(
        request,
        'dashboard/users/list.html',
        _base_context(
            request,
            users=page_obj.object_list,
            active='users',
            **filter_ctx,
        ),
    )


@admin_only_required
def user_edit(request, pk):
    user = get_object_or_404(User, pk=pk, role=User.ROLE_USER)
    form = StorefrontUserForm(request.POST or None, instance=user)
    form.editor = request.dashboard_user
    if request.method == 'POST':
        form.editor = request.dashboard_user
        if form.is_valid():
            form.save()
            messages.success(request, 'User updated.')
            return redirect('dashboard:users')
    can_delete = True
    delete_blocked_reason = ''
    return render(
        request,
        'dashboard/users/edit.html',
        _base_context(
            request,
            form=form,
            managed_user=user,
            is_self=False,
            can_delete=can_delete,
            delete_blocked_reason=delete_blocked_reason,
            active='users',
        ),
    )


@admin_only_required
def user_delete(request, pk):
    user = get_object_or_404(User, pk=pk, role=User.ROLE_USER)
    if request.method == 'POST':
        label = user.email
        user.delete()
        messages.success(request, f'User {label} deleted.')
        return redirect('dashboard:users')
    return render(
        request,
        'dashboard/users/delete.html',
        _base_context(
            request,
            managed_user=user,
            active='users',
        ),
    )


@admin_only_required
def backend_user_list(request):
    queryset = User.objects.filter(role__in=User.BACKEND_ROLES).defer('password').order_by('email')
    stats = queryset.aggregate(total=Count('pk'), active=Count('pk', filter=Q(is_active=True)),
                               admins=Count('pk', filter=Q(role=User.ROLE_ADMIN)),
                               marketing=Count('pk', filter=Q(role=User.ROLE_MARKETING)),
                               support=Count('pk', filter=Q(role=User.ROLE_SUPPORT)))
    page_obj = paginate(request, apply_backend_user_list_filters(queryset, request), per_page=20)
    for user in page_obj:
        user.initials = ''.join(part[0] for part in (user.name or user.email).split()[:2]).upper()
    return render(request, 'dashboard/users/backend_list.html', _base_context(
        request, workspace=True, users=page_obj.object_list, user_stats=stats, active='backend-users',
        page_obj=page_obj, result_count=page_obj.paginator.count, querystring=querystring(request),
        filters=backend_user_list_filters(request), search=request.GET.get('q','').strip(),
        page_numbers=list(page_obj.paginator.get_elided_page_range(page_obj.number,on_each_side=1)),
        dashboard_today=timezone.localdate(),
    ))


@admin_only_required
def backend_user_add(request):
    form = BackendUserForm(request.POST or None)
    form.editor = request.dashboard_user
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Backend user created.')
        return redirect('dashboard:backend-users')
    return render(
        request,
        'dashboard/users/backend_edit.html',
        _base_context(
            request,
            form=form,
            managed_user=None,
            is_self=False,
            can_delete=False,
            title='Add backend user',
            active='backend-users',
        ),
    )


@admin_only_required
def backend_user_edit(request, pk):
    user = get_object_or_404(User, pk=pk, role__in=User.BACKEND_ROLES)
    form = BackendUserForm(request.POST or None, instance=user)
    form.editor = request.dashboard_user
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Backend user updated.')
        return redirect('dashboard:backend-users')
    is_self = request.dashboard_user.pk == user.pk
    can_delete = not is_self
    delete_blocked_reason = ''
    if can_delete and user.role == User.ROLE_ADMIN and user.is_active:
        if not User.objects.filter(role=User.ROLE_ADMIN, is_active=True).exclude(pk=user.pk).exists():
            can_delete = False
            delete_blocked_reason = 'This is the only active admin account and cannot be deleted.'
    return render(
        request,
        'dashboard/users/backend_edit.html',
        _base_context(
            request,
            form=form,
            managed_user=user,
            is_self=is_self,
            can_delete=can_delete,
            delete_blocked_reason=delete_blocked_reason,
            title=f'Edit backend user · {user.email}',
            active='backend-users',
        ),
    )


@admin_only_required
def backend_user_delete(request, pk):
    user = get_object_or_404(User, pk=pk, role__in=User.BACKEND_ROLES)
    editor = request.dashboard_user
    if editor.pk == user.pk:
        messages.error(request, 'You cannot delete your own account.')
        return redirect('dashboard:backend-users')
    if user.role == User.ROLE_ADMIN and user.is_active:
        other_admins = User.objects.filter(role=User.ROLE_ADMIN, is_active=True).exclude(pk=user.pk)
        if not other_admins.exists():
            messages.error(request, 'Cannot delete the only active admin account.')
            return redirect('dashboard:backend-users')
    if request.method == 'POST':
        label = user.email
        user.delete()
        messages.success(request, f'Backend user {label} deleted.')
        return redirect('dashboard:backend-users')
    return render(
        request,
        'dashboard/users/backend_delete.html',
        _base_context(
            request,
            managed_user=user,
            active='backend-users',
        ),
    )
