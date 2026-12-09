"""Customer listings (My Account → My Listings): review queue, listing detail, ticket files, sales
(delivering the seller's tickets to the buyer, the hold on the seller's card), the buyers' service
fee and the option lists the "List tickets" form offers. Admin role only."""
from decimal import Decimal

from django import forms
from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache

from dashboard.auth import admin_only_required
from dashboard.query import paginate, querystring
from dashboard.views import _base_context
from listings import emails as listing_emails, sales, sb_sync, seller_card, services
from listings.models import Listing, ListingFile, ListingOption, ListingReview, ListingSale, ListingSettings
from listings.sb_client import configured as sb_configured

STATUS_FILTERS = [('pending', 'In review'), ('active', 'Live'), ('sold', 'Sold'), ('to_deliver', 'Sold · to deliver'),
                  ('expired', 'Ended'), ('rejected', 'Rejected'), ('withdrawn', 'Withdrawn')]
STATUS_TONES = {'active': 'passed', 'sold': 'published', 'pending': 'pending', 'rejected': 'failed'}


def _decorate(listing):
    listing.effective = listing.effective_status
    listing.status_text = services.STATUS_LABELS.get(listing.effective, listing.effective)
    listing.tone = STATUS_TONES.get(listing.effective, '')
    return listing


class ListingReviewForm(forms.Form):
    status = forms.ChoiceField(choices=Listing.STATUS_CHOICES, label='Status')
    rejection_reason = forms.CharField(
        required=False, max_length=2000, widget=forms.Textarea(attrs={'rows': 3}),
        label='Reason shown to the seller (required when rejecting)')
    note = forms.CharField(required=False, max_length=10000, widget=forms.Textarea(attrs={'rows': 3}),
                           label='Internal note')
    revision = forms.IntegerField(widget=forms.HiddenInput, min_value=0)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'input'

    def clean(self):
        data = super().clean()
        if data.get('status') == Listing.STATUS_REJECTED and not (data.get('rejection_reason') or '').strip():
            self.add_error('rejection_reason', 'Tell the seller why the listing was rejected.')
        return data


@never_cache
@admin_only_required
def listing_list(request):
    now = timezone.now()
    to_deliver_q = Exists(ListingSale.objects.filter(listing=OuterRef('pk'), delivery_status=ListingSale.DELIVERY_PENDING))
    rows = Listing.objects.select_related('user', 'ticket_type').annotate(file_count=Count('files'), to_deliver=to_deliver_q)
    term = request.GET.get('q', '').strip()
    if term:
        rows = rows.filter(Q(public_ref__icontains=term) | Q(user__email__icontains=term) | Q(user__name__icontains=term)
                           | Q(event_id__iexact=term) | Q(event_snapshot__match_name__icontains=term)
                           | Q(seat_category__icontains=term) | Q(sales__booking__booking_no__iexact=term)).distinct()
    status = request.GET.get('status', '')
    if status in ('pending', 'active'):
        rows = rows.filter(status=status).exclude(event_starts_at__lte=now)
    elif status == 'expired':
        rows = rows.filter(status__in=Listing.OPEN_STATUSES, event_starts_at__lte=now)
    elif status == 'to_deliver':
        rows = rows.filter(to_deliver=True)
    elif status in dict(Listing.STATUS_CHOICES):
        rows = rows.filter(status=status)
    upcoming = Q(event_starts_at__isnull=True) | Q(event_starts_at__gt=now)
    stats = Listing.objects.aggregate(
        total=Count('pk'),
        pending=Count('pk', filter=Q(status=Listing.STATUS_PENDING) & upcoming),
        active=Count('pk', filter=Q(status=Listing.STATUS_ACTIVE) & upcoming),
    )
    stats['to_deliver'] = ListingSale.objects.filter(delivery_status=ListingSale.DELIVERY_PENDING).count()
    # Oldest first while reviewing or delivering, so nothing waits too long; newest first otherwise.
    ordering = ('created_at', 'pk') if status in ('pending', 'to_deliver') else ('-created_at', '-pk')
    page = paginate(request, rows.order_by(*ordering), per_page=25)
    for row in page:
        _decorate(row)
    return render(request, 'dashboard/listings/list.html', _base_context(request,
        title='Customer listings', active='listings', workspace=True, page_obj=page, querystring=querystring(request),
        search=term, status=status, statuses=STATUS_FILTERS, stats=stats))


class DeliverForm(forms.Form):
    files = forms.ModelMultipleChoiceField(queryset=ListingFile.objects.none(), required=False,
                                           widget=forms.CheckboxSelectMultiple, label='Ticket files to send')
    note = forms.CharField(required=False, max_length=500,
                           label='Note for the order history (e.g. "transferred in the club app")')
    release_hold = forms.BooleanField(required=False, initial=True, label='Release the hold on the seller’s card')

    def __init__(self, *args, listing=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['files'].queryset = listing.files.all() if listing else ListingFile.objects.none()
        self.fields['note'].widget.attrs['class'] = 'input'


class ChargeForm(forms.Form):
    amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'), label='Amount to charge')
    reason = forms.CharField(max_length=300, label='Reason (kept in the order history)')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'input'


def _sb_action(request, listing):
    """SeatsBrokers copy: send / stop sending, and "Sync now" (runs straight away, re-sends the details)."""
    from listings.sb_client import configured

    action = request.POST.get('action')
    if not configured():
        messages.error(request, 'SeatsBrokers publishing is switched off (LISTINGS_SB_SYNC_ENABLED / SEATSBROKERS_SELLER_API_KEY).')
        return
    if action in ('sb-send', 'sb-stop'):
        Listing.objects.filter(pk=listing.pk).update(send_to_sb=(action == 'sb-send'), sb_attempts=0)
    elif action == 'sb-sync':
        Listing.objects.filter(pk=listing.pk).update(sb_attempts=0)
    result = sb_sync.sync(listing.pk, force=(action == 'sb-sync'), actor_email=request.dashboard_user.email)
    if result is None:
        messages.error(request, 'A SeatsBrokers sync for this listing is already running. Try again in a moment.')
    elif result.sb_needs_sync or (result.sb_error and result.sb_attempts):
        messages.error(request, f'SeatsBrokers: {result.sb_error}')
    else:
        messages.success(request, f'SeatsBrokers: {result.get_sb_state_display()}.'
                                  + (f' {result.sb_error}' if result.sb_error else ''))


def _sale_action(request, listing):
    """Delivery / card-hold actions on one sale of the listing."""
    sale = get_object_or_404(ListingSale.objects.select_related('booking', 'listing'), pk=request.POST.get('sale'),
                             listing=listing)
    action, actor = request.POST.get('action'), request.dashboard_user
    try:
        if action == 'deliver':
            form = DeliverForm(request.POST, listing=listing)
            if not form.is_valid():
                messages.error(request, 'Choose the files to send.')
                return
            if sale.delivery_status != ListingSale.DELIVERY_PENDING:
                messages.error(request, 'This sale has already been delivered.')
                return
            values = form.cleaned_data
            sales.deliver(sale, list(values['files']), actor, note=values['note'], release_hold=values['release_hold'])
            messages.success(request, f'Tickets delivered for order {sale.booking.booking_no}; the buyer is being emailed.')
        elif action == 'release-hold':
            seller_card.release_hold(sale, actor)
            messages.success(request, 'The hold on the seller’s card was released.')
        elif action == 'renew-hold':
            sale = seller_card.renew_hold(sale, actor)
            if sale.hold_status == ListingSale.HOLD_AUTHORIZED:
                messages.success(request, f'Held {sale.currency} {sale.hold_amount} on the seller’s card again.')
            else:
                messages.error(request, f'The hold failed: {sale.hold_error}')
        elif action == 'charge-seller':
            form = ChargeForm(request.POST)
            if not form.is_valid():
                messages.error(request, 'Enter the amount and a reason.')
                return
            seller_card.capture_hold(sale, form.cleaned_data['amount'], actor, form.cleaned_data['reason'])
            messages.success(request, f'Charged the seller {sale.currency} {form.cleaned_data["amount"]}.')
    except (seller_card.CardError, sales.ListingUnavailable) as exc:
        messages.error(request, str(exc))


@never_cache
@admin_only_required
def listing_detail(request, pk):
    listing = get_object_or_404(
        Listing.objects.select_related('user', 'split', 'seating', 'ticket_type').prefetch_related('disclosures', 'attributes', 'files'),
        pk=pk)
    revision = listing.reviews.values_list('pk', flat=True).first() or 0
    form = ListingReviewForm(initial={'status': listing.status, 'rejection_reason': listing.rejection_reason, 'revision': revision})

    if request.method == 'POST' and request.POST.get('action') in ('deliver', 'release-hold', 'renew-hold', 'charge-seller'):
        _sale_action(request, listing)
        return redirect('dashboard:listing-detail', pk=pk)
    if request.method == 'POST' and request.POST.get('action') in ('sb-sync', 'sb-send', 'sb-stop'):
        _sb_action(request, listing)
        return redirect(reverse('dashboard:listing-detail', args=[pk]) + '#seatsbrokers')
    if request.method == 'POST':
        form = ListingReviewForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                listing = Listing.objects.select_for_update().get(pk=pk)
                latest = listing.reviews.values_list('pk', flat=True).first() or 0
                if latest != form.cleaned_data['revision']:
                    form.add_error(None, 'Another admin updated this listing. Reload before saving your review.')
                else:
                    new_status = form.cleaned_data['status']
                    review = ListingReview.objects.create(
                        listing=listing, actor_id=str(request.dashboard_user.pk), actor_email=request.dashboard_user.email,
                        previous_status=listing.status, status=new_status, note=form.cleaned_data['note'])
                    if new_status != listing.status:
                        listing.set_status(new_status)
                    listing.rejection_reason = (form.cleaned_data['rejection_reason'].strip()
                                                if new_status == Listing.STATUS_REJECTED else '')
                    listing.save(update_fields=['status', 'status_changed_at', 'rejection_reason', 'updated_at'])
                    if new_status != review.previous_status:
                        listing_emails.listing_reviewed(listing, review)  # live / not approved, after commit
                        sb_sync.schedule(listing.pk)  # publish to / take down from SeatsBrokers
                    messages.success(request, 'Review saved.')
                    return redirect('dashboard:listing-detail', pk=pk)
            listing = Listing.objects.select_related('user', 'split', 'seating', 'ticket_type').prefetch_related(
                'disclosures', 'attributes', 'files').get(pk=pk)

    _decorate(listing)
    other_listings = listing.user.listings.exclude(pk=listing.pk).aggregate(
        total=Count('pk'), rejected=Count('pk', filter=Q(status=Listing.STATUS_REJECTED)),
        sold=Count('pk', filter=Q(status=Listing.STATUS_SOLD)))
    sale_rows = [seller_card.refresh_hold(sale) for sale in listing.sales.select_related('booking')]
    for sale in sale_rows:
        sale.deliver_form = DeliverForm(listing=listing, initial={'files': list(listing.files.all()), 'release_hold': True})
        sale.charge_form = ChargeForm(initial={'amount': sale.hold_amount})
    test_mode = (settings.STRIPE_SECRET_KEY or '').startswith('sk_test')
    return render(request, 'dashboard/listings/detail.html', _base_context(request,
        title=f'Listing {listing.public_ref}', active='listings', workspace=True, listing=listing, form=form,
        reviews=listing.reviews.all(), files=listing.files.all(), seller_history=other_listings, sales=sale_rows,
        service_fee=sales.service_fee_percent(), buyer_price=sales.unit_price_with_fee(listing),
        emails=listing.emails.order_by('-created_at', '-pk')[:50],
        sb_enabled=sb_configured(), sb_logs=listing.sb_logs.all()[:15],
        sb_buyer_ref=sb_sync.ticket_ref(listing.sb_ticket_id) if listing.sb_ticket_id else '',
        stripe_dashboard='https://dashboard.stripe.com/' + ('test/' if test_mode else '')))


@admin_only_required
def listing_file(request, pk, file_id):
    """A ticket file the seller uploaded (admin only, never public)."""
    row = get_object_or_404(ListingFile, pk=file_id, listing_id=pk)
    try:
        handle = services.file_storage().open(row.path, 'rb')
    except (FileNotFoundError, OSError) as exc:
        raise Http404 from exc
    return FileResponse(handle, content_type=row.mime_type or 'application/octet-stream', filename=row.file_name)


class ListingOptionForm(forms.ModelForm):
    class Meta:
        model = ListingOption
        fields = ['kind', 'code', 'name', 'description', 'allows_upload', 'sort_order', 'is_active']
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            # The code is what the storefront relies on (e.g. the "pairs" rule); keep it fixed.
            self.fields['kind'].disabled = True
            self.fields['code'].disabled = True
        self.fields['code'].help_text = 'Lower-case key, e.g. "aisle_seat". It can’t be changed later.'
        self.fields['allows_upload'].help_text = 'Ticket types only: sellers can upload PDF / image tickets.'
        for name, field in self.fields.items():
            if name not in ('allows_upload', 'is_active'):
                field.widget.attrs['class'] = 'input'


@never_cache
@admin_only_required
def listing_options(request):
    listing_settings = ListingSettings.load()
    settings_form = ListingSettingsForm(request.POST or None, instance=listing_settings)
    if request.method == 'POST' and settings_form.is_valid():
        settings_form.save()
        messages.success(request, f'Service fee saved: {listing_settings.service_fee_percent}%.')
        return redirect('dashboard:listing-options')
    usage = {}
    for field in ('split', 'seating', 'ticket_type'):
        usage.update(dict(Listing.objects.values_list(field).annotate(total=Count('pk'))))
    for field in ('disclosures', 'attributes'):
        for option_id, total in Listing.objects.values_list(field).annotate(total=Count('pk')):
            if option_id:
                usage[option_id] = usage.get(option_id, 0) + total
    groups = []
    for kind, label in ListingOption.KIND_CHOICES:
        options = list(ListingOption.objects.filter(kind=kind))
        for option in options:
            option.usage = usage.get(option.pk, 0)
        groups.append({'kind': kind, 'label': label, 'options': options})
    return render(request, 'dashboard/listings/options.html', _base_context(request,
        title='Listing form options', active='listing-options', workspace=True, groups=groups,
        settings_form=settings_form))


class ListingSettingsForm(forms.ModelForm):
    class Meta:
        model = ListingSettings
        fields = ['service_fee_percent']
        labels = {'service_fee_percent': 'Booking & service fee (%)'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields['service_fee_percent']
        field.widget.attrs.update({'class': 'input', 'min': '0', 'max': '100', 'step': '0.01'})
        field.help_text = ('Buyers pay the seller’s price plus this percentage on customer listings, shown at checkout '
                           'as "Booking & service fee". Sellers get their full price.')

    def clean_service_fee_percent(self):
        value = self.cleaned_data['service_fee_percent']
        if value < 0 or value > 100:
            raise forms.ValidationError('Enter a percentage between 0 and 100.')
        return value


@never_cache
@admin_only_required
def listing_option_edit(request, pk=None):
    option = get_object_or_404(ListingOption, pk=pk) if pk else None
    initial = {} if option else {'kind': request.GET.get('kind') if request.GET.get('kind') in dict(ListingOption.KIND_CHOICES) else None}
    form = ListingOptionForm(request.POST or None, instance=option, initial=initial)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Option saved.')
        return redirect('dashboard:listing-options')
    return render(request, 'dashboard/listings/option_form.html', _base_context(request,
        title='Edit option' if option else 'Add option', active='listing-options', workspace=True, form=form, option=option))
