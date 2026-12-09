"""My Account → My Listings: private endpoints for a signed-in customer's own ticket listings.

Every query is scoped to request.user; another customer's listing id answers 404."""
import re

import stripe
from django.conf import settings
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status as http
from rest_framework.exceptions import APIException, NotFound, PermissionDenied
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from api.services.search import event_search_q
from api.views.account import PrivateAccountView
from checkout.saved_cards import PaymentUnavailable

from . import emails as listing_emails, sales, sb_sync, seller_card, services
from .models import Listing, ListingFile, ListingOption

MAX_QUANTITY = 50
MAX_PRICE = 100000


class Conflict(APIException):
    status_code = http.HTTP_409_CONFLICT
    default_code = 'conflict'

    def __init__(self, detail, code):
        super().__init__({'detail': detail, 'code': code})


def _client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    return (forwarded.split(',')[0].strip() or request.META.get('REMOTE_ADDR')) or None


def _option(kind, value, field):
    option = ListingOption.objects.filter(kind=kind, pk=value, is_active=True).first()
    if option is None:
        raise serializers.ValidationError({field: 'Choose one of the listed options.'})
    return option


class ListingInput(serializers.Serializer):
    event_id = serializers.RegexField(r'^[0-9a-f]{32}$')
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_QUANTITY)
    split = serializers.IntegerField()
    seating = serializers.IntegerField(required=False, allow_null=True, default=None)
    seat_category_id = serializers.CharField(max_length=32, required=False, allow_blank=True, default='')
    seat_category = serializers.CharField(max_length=160, required=False, allow_blank=True, default='')
    block = serializers.CharField(max_length=64, required=False, allow_blank=True, default='')
    row = serializers.CharField(max_length=16, required=False, allow_blank=True, default='')
    seats = serializers.CharField(max_length=64, required=False, allow_blank=True, default='')
    disclosures = serializers.ListField(child=serializers.IntegerField(), required=False, default=list, max_length=30)
    attributes = serializers.ListField(child=serializers.IntegerField(), required=False, default=list, max_length=30)
    ticket_type = serializers.IntegerField()
    upload_later = serializers.BooleanField(default=True)
    in_hand_date = serializers.DateField()
    price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=1, max_value=MAX_PRICE)
    payment_method_id = serializers.RegexField(r'^pm_[A-Za-z0-9_]{1,64}$', required=False, allow_blank=True, allow_null=True,
                                               error_messages={'invalid': 'Choose your guarantee card again.'})
    terms = serializers.BooleanField()

    def validate(self, attrs):
        # "currency" used to be sent by the form; it's ignored now (the event's currency applies).
        unknown = set(self.initial_data) - set(self.fields) - {'currency'}
        if unknown:
            raise serializers.ValidationError({key: 'Unknown field.' for key in unknown})
        if not attrs['terms']:
            raise serializers.ValidationError({'terms': 'Please accept the seller terms.'})

        event = services.upcoming_events().select_related('venue').filter(pk=attrs['event_id']).first()
        if event is None:
            raise serializers.ValidationError({'event_id': 'This event is not open for listings.'})
        attrs['event'] = event

        attrs['split'] = _option(ListingOption.KIND_SPLIT, attrs['split'], 'split')
        if attrs['split'].code == 'pairs' and attrs['quantity'] % 2:
            raise serializers.ValidationError({'quantity': 'Tickets sold in pairs need an even quantity.'})
        if attrs['split'].code == 'no_single' and attrs['quantity'] < 2:
            raise serializers.ValidationError({'split': 'This rule needs at least 2 tickets.'})
        if attrs['seating'] is not None:
            attrs['seating'] = _option(ListingOption.KIND_SEATING, attrs['seating'], 'seating')
        attrs['ticket_type'] = _option(ListingOption.KIND_TICKET_TYPE, attrs['ticket_type'], 'ticket_type')
        if not attrs['ticket_type'].allows_upload:
            attrs['upload_later'] = True
        for field, kind in (('disclosures', ListingOption.KIND_DISCLOSURE), ('attributes', ListingOption.KIND_ATTRIBUTE)):
            ids = set(attrs[field])
            options = list(ListingOption.objects.filter(kind=kind, pk__in=ids, is_active=True))
            if len(options) != len(ids):
                raise serializers.ValidationError({field: 'Choose from the listed options.'})
            attrs[field] = options

        categories = services.seat_categories(event)
        if categories:
            category = next((c for c in categories if c['id'] == attrs['seat_category_id']), None)
            if category is None:
                raise serializers.ValidationError({'seat_category_id': 'Choose a section for this venue.'})
            attrs['seat_category'] = category['name']
        else:
            attrs['seat_category_id'] = ''
            if not attrs['seat_category'].strip():
                raise serializers.ValidationError({'seat_category': 'Enter the section on your tickets.'})
        for field in ('seat_category', 'block', 'row', 'seats'):
            attrs[field] = attrs[field].strip()

        starts = services.event_starts_at(event)
        if attrs['in_hand_date'] < timezone.localdate():
            raise serializers.ValidationError({'in_hand_date': 'The in-hand date cannot be in the past.'})
        if starts and attrs['in_hand_date'] > starts.date():
            raise serializers.ValidationError({'in_hand_date': 'The in-hand date must be on or before the event date.'})

        # Always the event's own SeatsBrokers currency; sellers don't choose it.
        attrs['currency'] = services.event_currency(event)
        return attrs


class ListingUpdateInput(serializers.Serializer):
    """Changes to a live listing: price and quantity only (everything else needs a new review)."""
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_QUANTITY, required=False)
    price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=1, max_value=MAX_PRICE, required=False)

    def validate(self, attrs):
        unknown = set(self.initial_data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({key: 'This can only be changed while the listing is in review.' for key in unknown})
        return attrs


class ListingFilters(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=['all', 'pending', 'active', 'sold', 'expired', 'rejected', 'withdrawn'], default='all')
    page = serializers.IntegerField(min_value=1, default=1)
    per_page = serializers.IntegerField(min_value=1, max_value=50, default=10)


def _apply(listing, values, user):
    event = values['event']
    listing.event_id = event.event_id
    listing.event_snapshot = services.event_summary(event)
    listing.event_starts_at = services.event_starts_at(event)
    for field in ('quantity', 'split', 'seating', 'seat_category_id', 'seat_category', 'block', 'row', 'seats',
                  'ticket_type', 'upload_later', 'in_hand_date', 'currency', 'price'):
        setattr(listing, field, values[field])
    if values.get('payment_method_id'):
        try:
            seller_card.attach_to_listing(listing, user, values['payment_method_id'])
        except NotFound:
            raise serializers.ValidationError({'payment_method_id': ['Choose one of your saved cards.']})
        except stripe.error.StripeError:
            raise serializers.ValidationError({'payment_method_id': ['We couldn’t check your card. Please try again.']})
    if not listing.card_payment_method_id:
        raise serializers.ValidationError({'payment_method_id': ['Add a card to guarantee your listing.']})
    listing.save()
    listing.disclosures.set(values['disclosures'])
    listing.attributes.set(values['attributes'])
    return listing


def _owned(request, pk):
    return get_object_or_404(
        Listing.objects.select_related('split', 'seating', 'ticket_type').prefetch_related('disclosures', 'attributes', 'files'),
        pk=pk, user=request.user,
    )


class ListingWriteThrottleMixin:
    throttle_classes = [ScopedRateThrottle]

    def get_throttles(self):
        # Reading the list stays unthrottled; creating / changing listings is rate limited.
        if self.request.method in ('GET', 'HEAD'):
            return []
        self.throttle_scope = 'listing_write'
        return super().get_throttles()


class ListingsView(ListingWriteThrottleMixin, PrivateAccountView):
    def get(self, request):
        form = ListingFilters(data=request.query_params)
        form.is_valid(raise_exception=True)
        params = form.validated_data
        now = timezone.now()
        qs = Listing.objects.filter(user=request.user).select_related('ticket_type').annotate(file_count=Count('files'))
        status = params['status']
        if status in ('pending', 'active'):
            qs = qs.filter(status=status).exclude(event_starts_at__lte=now)
        elif status == 'expired':
            qs = qs.filter(status__in=Listing.OPEN_STATUSES, event_starts_at__lte=now)
        elif status != 'all':
            qs = qs.filter(status=status)
        total = qs.count()
        start = (params['page'] - 1) * params['per_page']
        rows = qs.order_by('-created_at', '-pk')[start:start + params['per_page']]
        return Response({
            'data': [services.listing_payload(row) for row in rows],
            'meta': {'total': total, 'page': params['page'], 'per_page': params['per_page'],
                     'has_next': start + params['per_page'] < total,
                     'status_counts': services.status_counts(request.user)},
        })

    def post(self, request):
        user = request.user
        if user.email_verified_at is None:
            raise PermissionDenied({'detail': 'Verify your email address before listing tickets.', 'code': 'email_unverified'})
        form = ListingInput(data=request.data)
        form.is_valid(raise_exception=True)
        with transaction.atomic():
            listing = Listing(
                user=user, terms_accepted_at=timezone.now(), ip_address=_client_ip(request),
                locale=getattr(request, 'locale', 'en') or 'en',
            )
            _apply(listing, form.validated_data, user)
            listing_emails.listing_submitted(listing)  # after commit
        return Response({'data': services.listing_payload(_owned(request, listing.pk), detail=True)}, status=201)


class ListingDetailView(ListingWriteThrottleMixin, PrivateAccountView):
    def get(self, request, pk):
        return Response({'data': services.listing_payload(_owned(request, pk), detail=True)})

    def patch(self, request, pk):
        listing = _owned(request, pk)
        status = listing.effective_status
        if status == Listing.STATUS_PENDING:
            data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
            data.setdefault('event_id', listing.event_id)
            data['terms'] = True
            form = ListingInput(data=data)
            form.is_valid(raise_exception=True)
            with transaction.atomic():
                _apply(listing, form.validated_data, request.user)
        elif status == Listing.STATUS_ACTIVE:
            form = ListingUpdateInput(data=request.data)
            form.is_valid(raise_exception=True)
            values = form.validated_data
            if 'price' in values:
                listing.price = values['price']
            if 'quantity' in values:
                if listing.split.code == 'pairs' and values['quantity'] % 2:
                    raise serializers.ValidationError({'quantity': ['Tickets sold in pairs need an even quantity.']})
                if values['quantity'] <= listing.quantity_sold:
                    raise serializers.ValidationError({'quantity': [f'You have already sold {listing.quantity_sold}; the quantity must be more than that.']})
                listing.quantity = values['quantity']
            listing.save()
            sb_sync.schedule(listing.pk)  # new price / stock on SeatsBrokers
        else:
            raise Conflict('This listing can no longer be changed.', 'not_editable')
        return Response({'data': services.listing_payload(_owned(request, pk), detail=True)})


class ListingWithdrawView(ListingWriteThrottleMixin, PrivateAccountView):
    def post(self, request, pk):
        listing = _owned(request, pk)
        if listing.effective_status not in Listing.OPEN_STATUSES:
            raise Conflict('Only listings in review or live can be withdrawn.', 'not_withdrawable')
        listing.set_status(Listing.STATUS_WITHDRAWN)
        listing.save(update_fields=['status', 'status_changed_at', 'updated_at'])
        sb_sync.schedule(listing.pk)  # take it down from SeatsBrokers
        return Response({'data': services.listing_payload(_owned(request, pk), detail=True)})


class ListingFilesView(PrivateAccountView):
    parser_classes = [MultiPartParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'listing_upload'

    def post(self, request, pk):
        listing = _owned(request, pk)
        payload = services.listing_payload(listing, detail=True)
        if not payload['can_upload']:
            raise Conflict('Tickets can’t be uploaded for this listing.', 'upload_not_allowed')
        upload = request.FILES.get('file')
        if upload is None:
            raise serializers.ValidationError({'file': ['Choose a file to upload.']})
        if upload.size > settings.LISTING_MAX_FILE_BYTES:
            limit = settings.LISTING_MAX_FILE_BYTES // (1024 * 1024)
            raise serializers.ValidationError({'file': [f'Files can be up to {limit} MB.']})
        if listing.files.count() >= listing.quantity:
            raise serializers.ValidationError({'file': ['You’ve already uploaded a file for every ticket.']})
        mime_type = services.sniff_type(upload.read(16))
        upload.seek(0)
        if not mime_type:
            raise serializers.ValidationError({'file': ['Upload a PDF, PNG or JPG file.']})
        services.save_ticket_file(listing, upload, mime_type)
        if listing.upload_later:
            listing.upload_later = False
            listing.save(update_fields=['upload_later', 'updated_at'])
        return Response({'data': services.listing_payload(_owned(request, pk), detail=True)}, status=201)


class ListingFileDetailView(PrivateAccountView):
    def delete(self, request, pk, file_id):
        listing = _owned(request, pk)
        if listing.effective_status not in Listing.OPEN_STATUSES:
            raise Conflict('Files can only be removed while the listing is in review or live.', 'not_editable')
        row = get_object_or_404(ListingFile, pk=file_id, listing=listing)
        services.delete_ticket_file(row)
        return Response({'data': services.listing_payload(_owned(request, pk), detail=True)})


class ListingEventSearchView(PrivateAccountView):
    def get(self, request):
        q = (request.query_params.get('q') or '').strip()[:80]
        if len(q) < 2:
            return Response({'data': []})
        events = services.upcoming_events().filter(event_search_q(q)).order_by('match_date', 'match_name').distinct()[:30]
        return Response({'data': [services.event_summary(e) for e in events]})


class ListingEventOptionsView(PrivateAccountView):
    def get(self, request, event_id):
        event = get_object_or_404(services.upcoming_events().select_related('venue'), pk=event_id)
        starts = services.event_starts_at(event)
        return Response({'data': {
            'event': services.event_summary(event),
            'seat_categories': services.seat_categories(event),
            **services.active_options(),
            'currency': services.event_currency(event),
            'service_fee_percent': str(sales.service_fee_percent()),
            'max_quantity': MAX_QUANTITY,
            'latest_in_hand_date': starts.date().isoformat() if starts else None,
            'today': timezone.localdate().isoformat(),
            'max_file_bytes': settings.LISTING_MAX_FILE_BYTES,
        }})


# Guarantee card (Stripe card pre-authorisation) ---------------------------------------------------

class CardCurrencyInput(serializers.Serializer):
    currency = serializers.RegexField(r'^[A-Za-z]{3}$', default='GBP')


class ListingCardsView(PrivateAccountView):
    """GET: the seller's saved cards on the Stripe account for ``currency`` (the listing's).
    POST: start saving a new card for off-session holds (returns a SetupIntent for Stripe.js)."""
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'cart_payment'

    def get(self, request):
        form = CardCurrencyInput(data=request.query_params)
        form.is_valid(raise_exception=True)
        try:
            return Response({'data': seller_card.saved_cards(request.user, form.validated_data['currency'])})
        except stripe.error.StripeError as exc:
            raise PaymentUnavailable() from exc

    def post(self, request):
        form = CardCurrencyInput(data=request.data)
        form.is_valid(raise_exception=True)
        try:
            return Response({'data': seller_card.start_setup(request.user, form.validated_data['currency'])}, status=201)
        except stripe.error.StripeError as exc:
            raise PaymentUnavailable() from exc


class PublicEventListingsView(APIView):
    """GET /api/cms/listings/?event_id=<32 hex> — live customer listings for an event, in the same
    shape as SeatsBrokers GET /api/tickets rows, so the event page shows them next to SeatsBrokers
    tickets. Public (x-api-key only); never cached, stock changes with every sale.

    `hide_ticket_ids`: SeatsBrokers rows that are our own listings published there (sb_sync) — the
    event page drops them so the same tickets aren't shown twice."""
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        event_id = (request.query_params.get('event_id') or '').strip().lower()
        if not re.fullmatch(r'[0-9a-f]{32}', event_id):
            return Response({'error': {'message': 'Invalid event_id'}}, status=400)
        response = Response({'data': sales.public_tickets(event_id), 'hide_ticket_ids': sb_sync.own_refs(event_id)})
        response['Cache-Control'] = 'no-store'
        return response
