import secrets
import uuid
from decimal import Decimal

from django.db import models
from django.utils import timezone

from api.models import User


class ListingOption(models.Model):
    """The choices on the "List tickets" form: delivery types, split types, seating arrangements,
    restrictions (``disclosure``) and benefits (``attribute``). Kept in our own table (editable in Django admin) rather than read from SeatsBrokers,
    whose lookup lists are only available to seller accounts. ``code`` is what the code relies on
    (e.g. the ``pairs`` split); the name and description are the customer-facing copy."""

    KIND_TICKET_TYPE = 'ticket_type'
    KIND_SPLIT = 'split'
    KIND_DISCLOSURE = 'disclosure'
    KIND_ATTRIBUTE = 'attribute'
    KIND_SEATING = 'seating'
    KIND_CHOICES = (
        (KIND_TICKET_TYPE, 'Ticket type (delivery)'),
        (KIND_SPLIT, 'Split type'),
        (KIND_SEATING, 'Seating arrangement'),
        (KIND_DISCLOSURE, 'Restriction'),
        (KIND_ATTRIBUTE, 'Benefit'),
    )

    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    code = models.SlugField(max_length=48, help_text='Stable key used by the code, e.g. "pairs" or "e_ticket".')
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, default='', help_text='Shown under the option on the form.')
    allows_upload = models.BooleanField(
        default=False,
        help_text='Ticket types only: the seller can upload ticket files (PDF / image) for this type.',
    )
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True, help_text='Inactive options are hidden on the form.')

    class Meta:
        db_table = 'listing_options'
        ordering = ['kind', 'sort_order', 'name']
        constraints = [models.UniqueConstraint(fields=['kind', 'code'], name='listing_option_kind_code_unique')]

    def __str__(self) -> str:
        return f'{self.get_kind_display()}: {self.name}'


def _public_ref() -> str:
    alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    return '1BL-' + ''.join(secrets.choice(alphabet) for _ in range(6))


class Listing(models.Model):
    """Tickets a signed-in customer offers for sale. Stored only in our database: nothing is sent to
    SeatsBrokers. The event comes from our SeatsBrokers-synced ``events`` table and is snapshotted,
    so the listing still reads well if the event row changes or disappears."""

    STATUS_PENDING = 'pending'
    STATUS_ACTIVE = 'active'
    STATUS_REJECTED = 'rejected'
    STATUS_WITHDRAWN = 'withdrawn'
    STATUS_SOLD = 'sold'
    STATUS_EXPIRED = 'expired'  # derived: event date passed while pending / active (never stored)
    STATUS_CHOICES = (
        (STATUS_PENDING, 'In review'),
        (STATUS_ACTIVE, 'Live'),
        (STATUS_REJECTED, 'Rejected'),
        (STATUS_WITHDRAWN, 'Withdrawn'),
        (STATUS_SOLD, 'Sold'),
    )
    OPEN_STATUSES = (STATUS_PENDING, STATUS_ACTIVE)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    public_ref = models.CharField(max_length=12, unique=True, default=_public_ref, editable=False)
    user = models.ForeignKey(User, related_name='listings', on_delete=models.CASCADE)

    event_id = models.CharField(max_length=64, db_index=True)
    event_snapshot = models.JSONField(default=dict, blank=True)
    event_starts_at = models.DateTimeField(
        null=True, blank=True,
        help_text="The event's date as stored on the events table (venue wall time tagged UTC).",
    )

    quantity = models.PositiveSmallIntegerField()
    split = models.ForeignKey(ListingOption, related_name='+', on_delete=models.PROTECT)
    seating = models.ForeignKey(ListingOption, related_name='+', on_delete=models.PROTECT, null=True, blank=True)
    seat_category_id = models.CharField(max_length=32, blank=True, default='')
    seat_category = models.CharField(max_length=160)
    block = models.CharField(max_length=64, blank=True, default='')
    row = models.CharField(max_length=16, blank=True, default='')
    seats = models.CharField(max_length=64, blank=True, default='', help_text='Seat numbers, for our records only.')
    disclosures = models.ManyToManyField(ListingOption, related_name='+', blank=True)
    attributes = models.ManyToManyField(ListingOption, related_name='+', blank=True)

    ticket_type = models.ForeignKey(ListingOption, related_name='+', on_delete=models.PROTECT)
    upload_later = models.BooleanField(default=True)
    in_hand_date = models.DateField()

    currency = models.CharField(max_length=3)
    price = models.DecimalField(max_digits=10, decimal_places=2,
                                help_text='Seller price per ticket. Buyers pay this plus the service fee (ListingSettings).')
    quantity_sold = models.PositiveSmallIntegerField(default=0)

    # The seller's guarantee card (saved with Stripe on the checkout account for this currency). When
    # the tickets sell, the sale value is held on it until the tickets are delivered (ListingSale).
    card_account = models.CharField(max_length=16, blank=True, default='', help_text='STRIPE_ACCOUNTS entry of the card.')
    card_payment_method_id = models.CharField(max_length=64, blank=True, default='')
    card_brand = models.CharField(max_length=20, blank=True, default='')
    card_last4 = models.CharField(max_length=4, blank=True, default='')
    card_exp_month = models.PositiveSmallIntegerField(null=True, blank=True)
    card_exp_year = models.PositiveSmallIntegerField(null=True, blank=True)

    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    status_changed_at = models.DateTimeField(default=timezone.now)
    rejection_reason = models.TextField(blank=True, default='', help_text='Shown to the seller when rejected.')

    # Copy published to SeatsBrokers (listings/sb_sync.py). Our row stays the source of truth; the
    # copy follows it: live while we're live with stock, paused at 0 available, removed when over.
    SB_NOT_SENT = 'not_sent'
    SB_LIVE = 'live'
    SB_PAUSED = 'paused'
    SB_REMOVED = 'removed'
    SB_STATES = (
        (SB_NOT_SENT, 'Not sent'),
        (SB_LIVE, 'Live on SeatsBrokers'),
        (SB_PAUSED, 'Paused on SeatsBrokers'),
        (SB_REMOVED, 'Removed from SeatsBrokers'),
    )
    send_to_sb = models.BooleanField(default=True, help_text='Publish to SeatsBrokers once approved.')
    sb_state = models.CharField(max_length=12, choices=SB_STATES, default=SB_NOT_SENT)
    sb_ticket_id = models.CharField(max_length=32, blank=True, default='', db_index=True,
                                    help_text='SeatsBrokers sell_tickets id (s_no).')
    sb_match_id = models.PositiveIntegerField(null=True, blank=True, help_text='SeatsBrokers match id of the event.')
    sb_quantity = models.PositiveSmallIntegerField(null=True, blank=True, help_text='Quantity last sent.')
    sb_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
                                   help_text='Price last sent: the seller’s price (SeatsBrokers adds its own markup).')
    sb_needs_sync = models.BooleanField(default=False, db_index=True)
    sb_attempts = models.PositiveSmallIntegerField(default=0, help_text='Failed tries since the last success.')
    sb_error = models.TextField(blank=True, default='')
    sb_synced_at = models.DateTimeField(null=True, blank=True)

    terms_accepted_at = models.DateTimeField()
    locale = models.CharField(max_length=8, blank=True, default='en')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'listings'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['user', 'status'], name='listings_user_status_idx')]

    def __str__(self) -> str:
        return f'{self.public_ref} · {self.event_snapshot.get("match_name") or self.event_id}'

    @property
    def event_passed(self) -> bool:
        return self.event_starts_at is not None and self.event_starts_at <= timezone.now()

    @property
    def effective_status(self) -> str:
        if self.status in self.OPEN_STATUSES and self.event_passed:
            return self.STATUS_EXPIRED
        return self.status

    def set_status(self, status: str) -> None:
        self.status = status
        self.status_changed_at = timezone.now()


class ListingFile(models.Model):
    """A ticket file the seller uploaded. Stored under settings.LISTING_FILES_ROOT (private, never
    served from /media)."""

    listing = models.ForeignKey(Listing, related_name='files', on_delete=models.CASCADE)
    file_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=100)
    path = models.CharField(max_length=512, help_text='Relative to LISTING_FILES_ROOT.')
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64, db_index=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'listing_files'
        ordering = ['uploaded_at', 'id']

    def __str__(self) -> str:
        return self.file_name


class ListingReview(models.Model):
    """A status change made by an admin in the dashboard (approve, reject, mark sold, …)."""

    listing = models.ForeignKey(Listing, related_name='reviews', on_delete=models.CASCADE)
    actor_id = models.CharField(max_length=80)
    actor_email = models.EmailField()
    previous_status = models.CharField(max_length=16)
    status = models.CharField(max_length=16)
    note = models.TextField(blank=True, default='', help_text='Internal note, never shown to the seller.')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'listing_reviews'
        ordering = ['-created_at', '-pk']


class ListingSettings(models.Model):
    """Settings for customer listings, edited in the dashboard (one row)."""

    service_fee_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('20.00'),
        help_text='Booking & service fee buyers pay on top of the seller’s price, in percent.')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'listing_settings'

    @classmethod
    def load(cls) -> 'ListingSettings':
        row, _ = cls.objects.get_or_create(pk=1)
        return row


class ListingSale(models.Model):
    """A paid order for a customer listing: what was sold, its delivery (done by an admin, never by
    SeatsBrokers) and the hold on the seller's card that guarantees it."""

    DELIVERY_PENDING = 'pending'
    DELIVERY_DELIVERED = 'delivered'
    DELIVERY_CANCELLED = 'cancelled'
    DELIVERY_CHOICES = (
        (DELIVERY_PENDING, 'Awaiting delivery'),
        (DELIVERY_DELIVERED, 'Delivered'),
        (DELIVERY_CANCELLED, 'Cancelled'),
    )

    HOLD_NONE = 'none'
    HOLD_AUTHORIZED = 'authorized'
    HOLD_FAILED = 'failed'
    HOLD_RELEASED = 'released'
    HOLD_CAPTURED = 'captured'
    HOLD_EXPIRED = 'expired'
    HOLD_CHOICES = (
        (HOLD_NONE, 'Not placed'),
        (HOLD_AUTHORIZED, 'Held'),
        (HOLD_FAILED, 'Failed'),
        (HOLD_RELEASED, 'Released'),
        (HOLD_CAPTURED, 'Charged'),
        (HOLD_EXPIRED, 'Expired'),
    )

    listing = models.ForeignKey(Listing, related_name='sales', on_delete=models.PROTECT)
    booking = models.OneToOneField('checkout.Booking', related_name='listing_sale', on_delete=models.PROTECT)
    quantity = models.PositiveSmallIntegerField()
    amount = models.DecimalField(max_digits=12, decimal_places=2, help_text='Seller price × quantity.')
    currency = models.CharField(max_length=3)

    delivery_status = models.CharField(max_length=16, choices=DELIVERY_CHOICES, default=DELIVERY_PENDING, db_index=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    hold_status = models.CharField(max_length=16, choices=HOLD_CHOICES, default=HOLD_NONE)
    hold_payment_intent_id = models.CharField(max_length=64, blank=True, default='')
    hold_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    hold_authorized_at = models.DateTimeField(null=True, blank=True)
    hold_expires_at = models.DateTimeField(null=True, blank=True, help_text='Stripe must capture before this.')
    hold_error = models.CharField(max_length=500, blank=True, default='')
    hold_attempts = models.PositiveSmallIntegerField(default=0)
    captured_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    captured_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'listing_sales'
        ordering = ['-created_at', '-pk']

    def __str__(self) -> str:
        return f'{self.listing.public_ref} → {self.booking.booking_no}'


class ListingSbLog(models.Model):
    """Every call made to the SeatsBrokers Seller API for a listing (support and debugging)."""

    listing = models.ForeignKey(Listing, related_name='sb_logs', on_delete=models.CASCADE)
    action = models.CharField(max_length=16)  # create / edit / pause / resume / remove / lookup
    ok = models.BooleanField(default=False)
    http_status = models.PositiveSmallIntegerField(null=True, blank=True)
    message = models.TextField(blank=True, default='')
    request = models.JSONField(default=dict, blank=True)
    response = models.JSONField(default=dict, blank=True)
    actor_email = models.CharField(max_length=254, blank=True, default='', help_text='Admin who asked, if any.')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'listing_sb_logs'
        ordering = ['-created_at', '-pk']
