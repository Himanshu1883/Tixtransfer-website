import uuid

from django.db import models
from django.utils import timezone

from api.models import User


class Cart(models.Model):
    """A customer's checkout for one listing (ticket × quantity).

    Buy Now creates it as ``pending`` (no hold yet). When the customer submits their contact
    details (checkout step 1) the tickets are held with SeatsBrokers for 10 minutes and the cart
    becomes ``active``. The public ``id`` is in the checkout URL;
    reading it also needs the cart's access token (kept in an httpOnly cookie by the storefront)
    unless the cart belongs to the logged-in customer. Event / ticket details are snapshotted so
    the checkout still renders if the listing changes or disappears."""

    STATUS_PENDING = 'pending'
    STATUS_ACTIVE = 'active'
    STATUS_RELEASED = 'released'
    STATUS_CONVERTED = 'converted'
    STATUS_EXPIRED = 'expired'  # derived: active + hold expired (never stored)
    CART_EMAIL_NOT_STARTED = 0
    CART_EMAIL_INTERNAL_SENT = 1
    CART_EMAIL_REMINDER_PROCESSED = 2
    STATUS_CHOICES = (
        (STATUS_PENDING, 'Pending (not held yet)'),
        (STATUS_ACTIVE, 'Active (held)'),
        (STATUS_RELEASED, 'Released'),
        (STATUS_CONVERTED, 'Converted to booking'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    access_token_hash = models.CharField(max_length=64)
    user = models.ForeignKey(User, null=True, blank=True, related_name='carts', on_delete=models.SET_NULL)
    # Where the tickets come from: a SeatsBrokers listing, or a customer listing (listings app; the
    # ticket_id is then the listing's id). Customer listings are held, booked and delivered by us.
    SOURCE_SEATSBROKERS = 'seatsbrokers'
    SOURCE_LISTING = 'listing'
    # Partner / affiliate buyers: the whole checkout runs on the 1Boxoffice storefront API
    # (Listmyticket-Seller-Api, checkout/onebox.py), which works out the partner fee and commission
    # and owns the order. This row only links our checkout page to that cart / booking.
    SOURCE_ONEBOX = 'onebox'
    SOURCE_CHOICES = (
        (SOURCE_SEATSBROKERS, 'SeatsBrokers'),
        (SOURCE_LISTING, 'Customer listing'),
        (SOURCE_ONEBOX, '1Boxoffice (partner / affiliate)'),
    )
    source = models.CharField(max_length=16, choices=SOURCE_CHOICES, default=SOURCE_SEATSBROKERS)

    event_id = models.CharField(max_length=64, db_index=True)
    ticket_id = models.CharField(max_length=64)
    quantity = models.PositiveSmallIntegerField()

    hold_id = models.CharField(max_length=64, blank=True, default='')
    hold_expires_at = models.DateTimeField(null=True, blank=True)
    held_at = models.DateTimeField(null=True, blank=True)
    currency = models.CharField(max_length=8, blank=True, default='')
    supplier_price = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            'ticket_amount, tax_fees, delivery_fee, total, currency — estimated from the listing '
            'until the hold confirms it (price_confirmed).'
        ),
    )
    price_confirmed = models.BooleanField(default=False)
    # Refund protection (XCover / InsuranceHub, checkout/refund_protection.py): the latest quote
    # ({key, offer, quoted_at}) and whether the customer took it for this order.
    refund_protection = models.JSONField(default=dict, blank=True)
    refund_protection_selected = models.BooleanField(default=False)
    event_snapshot = models.JSONField(default=dict, blank=True)
    ticket_snapshot = models.JSONField(default=dict, blank=True)
    snapshot_verified = models.BooleanField(
        default=True,
        help_text=(
            'False while the snapshots are the copy the storefront sent at Buy Now (fast path); '
            'set once re-read from SeatsBrokers, alongside the hold.'
        ),
    )
    attendee_fields = models.JSONField(
        default=list,
        blank=True,
        help_text='Attendee form fields for the event (SeatsBrokers attendee-post), fetched on checkout load.',
    )
    attendee_fields_checked_at = models.DateTimeField(null=True, blank=True)
    attendees = models.JSONField(
        default=list,
        blank=True,
        help_text='One {field key: value} per ticket, from checkout step 2.',
    )
    attendees_saved_at = models.DateTimeField(null=True, blank=True)

    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING)
    cart_email_status = models.PositiveSmallIntegerField(default=CART_EMAIL_NOT_STARTED)
    # Abandoned-cart email link (/go-to-cart?token=…): the token is only in the email; this is its
    # hash. Opening it creates a new cart for the same tickets (``recovered_from`` points back here).
    recovery_token_hash = models.CharField(max_length=64, blank=True, default='', db_index=True)
    recovery_expires_at = models.DateTimeField(null=True, blank=True)
    recovered_from = models.ForeignKey(
        'self', null=True, blank=True, related_name='recoveries', on_delete=models.SET_NULL
    )

    # Contact details from checkout step 1 (they trigger the hold).
    first_name = models.CharField(max_length=100, blank=True, default='')
    last_name = models.CharField(max_length=100, blank=True, default='')
    email = models.EmailField(max_length=255, blank=True, default='')
    dialing_code = models.CharField(max_length=8, blank=True, default='')
    mobile = models.CharField(max_length=20, blank=True, default='')
    newsletter = models.BooleanField(default=False)
    terms_accepted_at = models.DateTimeField(null=True, blank=True)

    # Partner / affiliate attribution (same fields the old storefront sent to add-to-cart).
    partner_token = models.CharField(max_length=255, blank=True, default='')
    click_ref = models.CharField(max_length=255, blank=True, default='')
    affiliate_token = models.CharField(max_length=255, blank=True, default='')
    affiliate_utm_medium = models.CharField(max_length=255, blank=True, default='')
    affiliate_utm_content = models.CharField(max_length=255, blank=True, default='')
    # Resolved from affiliate_token via External-Api get-affiliate-details (checkout/partners.py),
    # as the old add-to-cart did; attribution only — an affiliate cart uses our own SeatsBrokers key.
    affiliate_id = models.PositiveIntegerField(null=True, blank=True)
    affiliate_name = models.CharField(max_length=255, blank=True, default='')
    reference_url = models.CharField(max_length=1024, blank=True, default='')
    # The partner checkout link itself (/checkout?token=…&m_id=…) — the old add-to-cart's checkout_url.
    checkout_url = models.CharField(max_length=1024, blank=True, default='')
    # Resolved from partner_token via SeatsBrokers get-partner-details (checkout/partners.py).
    # A partner cart holds and books with the partner's api_key, kept encrypted here.
    partner_id = models.PositiveIntegerField(null=True, blank=True)
    partner_name = models.CharField(max_length=255, blank=True, default='')
    partner_api_key_encrypted = models.TextField(blank=True, default='', editable=False)
    # The ids as the partner link carried them (base64-decoded): the live site's numeric m_id and
    # ticket s_no. event_id / ticket_id are SeatsBrokers' ids = md5 of these numbers.
    source_event_ref = models.CharField(max_length=20, blank=True, default='')
    source_ticket_ref = models.CharField(max_length=20, blank=True, default='')
    # SOURCE_ONEBOX: the 1Boxoffice cart (add-to-cart's cart_id) and, from checkout step 1, its
    # booking (bg_id / 1BX… number). The order, its partner fee and commission live there.
    onebox_cart_id = models.CharField(max_length=64, blank=True, default='')
    onebox_booking_id = models.PositiveIntegerField(null=True, blank=True)
    onebox_booking_no = models.CharField(max_length=32, blank=True, default='')
    onebox_payment_started_at = models.DateTimeField(null=True, blank=True)

    locale = models.CharField(max_length=8, blank=True, default='en')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'carts'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'hold_expires_at'], name='carts_status_expiry_idx'),
            models.Index(fields=['cart_email_status', 'created_at'], name='cart_reminder_due_idx'),
        ]

    def __str__(self) -> str:
        return f'Cart {self.id} ({self.ticket_id} × {self.quantity})'

    @property
    def is_held(self) -> bool:
        return bool(self.hold_id) and self.hold_expires_at is not None

    @property
    def is_partner(self) -> bool:
        return bool(self.partner_id and self.partner_api_key_encrypted)

    def set_partner_api_key(self, api_key: str) -> None:
        from api.services.connection_secrets import cipher

        self.partner_api_key_encrypted = cipher().encrypt(api_key.encode()).decode() if api_key else ''

    def get_partner_api_key(self) -> str:
        from api.services.connection_secrets import cipher

        if not self.partner_api_key_encrypted:
            return ''
        try:
            return cipher().decrypt(self.partner_api_key_encrypted.encode()).decode()
        except Exception:  # SECRET_KEY rotated — the key can be re-resolved from partner_token
            from checkout.partners import resolve_partner

            partner = resolve_partner(self.partner_token)
            return partner.api_key if partner and partner.admin_id == self.partner_id else ''

    @property
    def is_expired(self) -> bool:
        return self.is_held and self.hold_expires_at <= timezone.now()

    @property
    def effective_status(self) -> str:
        if self.status == self.STATUS_ACTIVE and self.is_expired:
            return self.STATUS_EXPIRED
        return self.status


class Booking(models.Model):
    """An order: created when the customer reaches payment (one per cart), paid through Stripe,
    then booked with SeatsBrokers. ``booking_no`` is our reference: shown to the customer, sent to
    Stripe as ``metadata.order_id`` and (at booking) to SeatsBrokers as ``externalOrderId``.

    Contact, attendees, event / ticket details and amounts are copied from the cart when payment
    starts, so the order keeps what the customer actually paid for."""

    STATUS_PENDING_PAYMENT = 'pending_payment'
    STATUS_PAID = 'paid'  # payment received; booking with SeatsBrokers comes next
    STATUS_BOOKING = 'booking'  # booking with SeatsBrokers in progress
    # SeatsBrokers created the order but its booking_status is still "Pending".
    STATUS_AWAITING_CONFIRMATION = 'awaiting_confirmation'
    STATUS_CONFIRMED = 'confirmed'  # SeatsBrokers booking_status "Confirmed"
    STATUS_PARTIALLY_FULFILLED = 'partially_fulfilled'  # some tickets delivered (fulfilment webhook)
    STATUS_FULFILLED = 'fulfilled'  # tickets delivered (fulfilment webhook)
    STATUS_FAILED = 'failed'  # paid but SeatsBrokers refused the booking (refund needed)
    STATUS_CANCELLED = 'cancelled'
    STATUS_REFUNDED = 'refunded'
    STATUS_CHOICES = (
        (STATUS_PENDING_PAYMENT, 'Awaiting payment'),
        (STATUS_PAID, 'Paid'),
        (STATUS_BOOKING, 'Booking with seller'),
        (STATUS_AWAITING_CONFIRMATION, 'Awaiting seller confirmation'),
        (STATUS_CONFIRMED, 'Confirmed'),
        (STATUS_PARTIALLY_FULFILLED, 'Partly delivered'),
        (STATUS_FULFILLED, 'Tickets delivered'),
        (STATUS_FAILED, 'Failed'),
        (STATUS_CANCELLED, 'Cancelled'),
        (STATUS_REFUNDED, 'Refunded'),
    )

    booking_no = models.CharField(max_length=16, unique=True)
    cart = models.OneToOneField(Cart, related_name='booking', on_delete=models.PROTECT)
    user = models.ForeignKey(User, null=True, blank=True, related_name='bookings', on_delete=models.SET_NULL)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default=STATUS_PENDING_PAYMENT)
    # Copied from the cart. Customer-listing orders are never booked with SeatsBrokers: an admin
    # delivers the seller's tickets (Customer listings in the dashboard).
    source = models.CharField(max_length=16, choices=Cart.SOURCE_CHOICES, default=Cart.SOURCE_SEATSBROKERS, db_index=True)

    first_name = models.CharField(max_length=100, blank=True, default='')
    last_name = models.CharField(max_length=100, blank=True, default='')
    email = models.EmailField(max_length=255, blank=True, default='')
    dialing_code = models.CharField(max_length=8, blank=True, default='')
    mobile = models.CharField(max_length=20, blank=True, default='')
    attendees = models.JSONField(default=list, blank=True)

    event_id = models.CharField(max_length=64, db_index=True)
    ticket_id = models.CharField(max_length=64)
    quantity = models.PositiveSmallIntegerField()
    event_snapshot = models.JSONField(default=dict, blank=True)
    ticket_snapshot = models.JSONField(default=dict, blank=True)

    currency = models.CharField(max_length=8)
    ticket_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_fees = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    delivery_fee = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    booking_protect_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # Refund protection taken (booking_protect_price > 0): the InsuranceHub offer and whether the
    # policy has been issued — {offer, status: pending|submitting|sold|failed, attempts, error, sold_at}.
    refund_protection = models.JSONField(default=dict, blank=True)

    # SeatsBrokers booking (order/create), filled in by the booking step.
    supplier_booking_no = models.CharField(max_length=32, blank=True, default='')
    supplier_status = models.CharField(max_length=32, blank=True, default='')
    supplier_response = models.JSONField(default=dict, blank=True)
    supplier_error = models.TextField(blank=True, default='')
    booking_attempts = models.PositiveSmallIntegerField(default=0)
    next_booking_attempt_at = models.DateTimeField(null=True, blank=True)
    attendees_synced_at = models.DateTimeField(null=True, blank=True)
    # Last time booking_status was read from SeatsBrokers (order/order-history).
    supplier_checked_at = models.DateTimeField(null=True, blank=True)
    refunded_at = models.DateTimeField(null=True, blank=True)
    fulfilled_at = models.DateTimeField(null=True, blank=True)

    # source = onebox: a read-only copy of the 1Boxoffice booking (booking_no is its 1BX… number),
    # refreshed from External-Api get-booking-summary (checkout/onebox.py). 1Boxoffice owns it —
    # payment, booking, emails and refunds happen there — so nothing here acts on it.
    partner_fee = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    partner_commission = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    onebox_summary = models.JSONField(default=dict, blank=True)
    onebox_synced_at = models.DateTimeField(null=True, blank=True)

    paid_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    # Storefront language at checkout (from the cart): the language of the order's emails.
    locale = models.CharField(max_length=8, blank=True, default='en')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'bookings'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['email', 'user'], name='bookings_email_user_idx'),
                   models.Index(fields=['status', 'created_at'], name='bookings_status_created_idx'),
                   models.Index(fields=['user', 'created_at'], name='bookings_user_created_idx'),
                   models.Index(fields=['user', 'status', 'created_at'], name='bookings_user_status_idx')]

    def __str__(self) -> str:
        return self.booking_no


class Payment(models.Model):
    """One Stripe PaymentIntent for a booking (a booking can have several, e.g. after a change of
    amount). ``status`` mirrors the PaymentIntent's status."""

    PROVIDER_STRIPE = 'stripe'

    booking = models.ForeignKey(Booking, related_name='payments', on_delete=models.CASCADE)
    provider = models.CharField(max_length=16, default=PROVIDER_STRIPE)
    stripe_account = models.CharField(max_length=16, help_text='Which Stripe account: default, gbp or eur.')
    payment_intent_id = models.CharField(max_length=64, unique=True)
    amount = models.PositiveIntegerField(help_text='In minor units (pence / cents).')
    currency = models.CharField(max_length=8)
    status = models.CharField(max_length=32, default='requires_payment_method')
    last_error = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payments'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return self.payment_intent_id


class WebhookEvent(models.Model):
    """Every webhook we receive, stored before it's processed. ``external_id`` is unique per
    source, so a retried delivery is recognised and skipped."""

    source = models.CharField(max_length=32)
    external_id = models.CharField(max_length=128)
    event_type = models.CharField(max_length=64)
    payload = models.JSONField(default=dict, blank=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'webhook_events'
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['source', 'external_id'], name='uniq_webhook_source_event'),
        ]

    def __str__(self) -> str:
        return f'{self.source}:{self.event_type}:{self.external_id}'


class BookingEvent(models.Model):
    """One step in an order's history (shown on the admin order page): created, payment started,
    paid, booking attempted, booked, attendees sent, emails, failure, refund…"""

    booking = models.ForeignKey(Booking, related_name='events', on_delete=models.CASCADE)
    kind = models.CharField(max_length=32)
    message = models.CharField(max_length=500)
    data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'booking_events'
        ordering = ['created_at', 'id']

    def __str__(self) -> str:
        return f'{self.booking_id} {self.kind}'


class BookingDelivery(models.Model):
    """One SeatsBrokers "ticket fulfilment" webhook for an order: tickets (files / QR links), the
    courier's tracking, instructions. A seller can send more than one (corrections, the rest of
    the tickets); the latest file per ticket serial is the one the customer gets."""

    booking = models.ForeignKey(Booking, related_name='deliveries', on_delete=models.CASCADE)
    event = models.CharField(max_length=64, help_text='e.g. ticketfullfillment.eticket / .mobile / .paper')
    delivery_provider = models.CharField(max_length=100, blank=True, default='')
    tracking_number = models.CharField(max_length=100, blank=True, default='')
    tracking_link = models.CharField(max_length=1024, blank=True, default='')
    triggered_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)
    emailed_at = models.DateTimeField(null=True, blank=True)
    email_error = models.TextField(blank=True, default='')

    class Meta:
        db_table = 'booking_deliveries'
        ordering = ['-received_at', '-id']

    def __str__(self) -> str:
        return f'{self.booking_id} {self.event}'

    @property
    def kind_label(self) -> str:
        return self.event.rsplit('.', 1)[-1].replace('localdelivery', 'local delivery').replace(
            'externaltransfer', 'external transfer').replace('seasoncard', 'season card').replace(
            'eticket', 'e-ticket').capitalize()


class BookingTicketFile(models.Model):
    """A ticket (or the instructions / courier proof of delivery) from a fulfilment webhook. The
    file itself is stored under settings.TICKET_FILES_ROOT (``path``); mobile tickets may only have
    QR links."""

    KIND_TICKET = 'ticket'
    KIND_INSTRUCTIONS = 'instructions'
    KIND_PROOF_OF_DELIVERY = 'pod'
    KIND_CHOICES = (
        (KIND_TICKET, 'Ticket'),
        (KIND_INSTRUCTIONS, 'Instructions'),
        (KIND_PROOF_OF_DELIVERY, 'Proof of delivery'),
    )

    delivery = models.ForeignKey(BookingDelivery, related_name='files', on_delete=models.CASCADE)
    kind = models.CharField(max_length=16, choices=KIND_CHOICES, default=KIND_TICKET)
    serial = models.PositiveIntegerField(null=True, blank=True)
    file_name = models.CharField(max_length=255, blank=True, default='')
    mime_type = models.CharField(max_length=100, blank=True, default='')
    path = models.CharField(max_length=512, blank=True, default='', help_text='Relative to TICKET_FILES_ROOT.')
    size = models.PositiveIntegerField(default=0)
    qr_link_android = models.CharField(max_length=1024, blank=True, default='')
    qr_link_ios = models.CharField(max_length=1024, blank=True, default='')

    class Meta:
        db_table = 'booking_ticket_files'
        ordering = ['kind', 'serial', 'id']

    def __str__(self) -> str:
        return f'{self.kind} {self.serial or ""} {self.file_name}'.strip()


class StripeCustomer(models.Model):
    """Customer references are isolated per configured Stripe account."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='stripe_customers')
    account = models.CharField(max_length=16)
    customer_id = models.CharField(max_length=64, blank=True, default='')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'account'], name='unique_user_stripe_account')]
