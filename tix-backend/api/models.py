from django.contrib.auth.hashers import check_password, make_password
from django.db import models
from django.core.validators import RegexValidator


class User(models.Model):
    ROLE_USER = 0
    ROLE_ADMIN = 1
    ROLE_MARKETING = 2
    ROLE_SUPPORT = 3
    ROLE_CHOICES = (
        (ROLE_USER, 'Customer'),
        (ROLE_ADMIN, 'Admin'),
        (ROLE_MARKETING, 'Marketing'),
        (ROLE_SUPPORT, 'Customer Support'),
    )
    BACKEND_ROLES = (ROLE_ADMIN, ROLE_MARKETING, ROLE_SUPPORT)

    email = models.EmailField(unique=True)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    google_subject = models.CharField(max_length=255, null=True, blank=True, unique=True)
    name = models.CharField(max_length=255, blank=True, default='')
    first_name = models.CharField(max_length=100, blank=True, default='')
    last_name = models.CharField(max_length=100, blank=True, default='')
    dialing_code = models.CharField(max_length=8, blank=True, default='')
    mobile = models.CharField(max_length=20, blank=True, default='')
    # Postal address (My Account → My Profile). Optional; country is an ISO code (api.countries).
    address_line1 = models.CharField(max_length=200, blank=True, default='')
    address_line2 = models.CharField(max_length=200, blank=True, default='')
    city = models.CharField(max_length=100, blank=True, default='')
    state = models.CharField(max_length=100, blank=True, default='', help_text='State, county or region.')
    postal_code = models.CharField(max_length=20, blank=True, default='')
    country = models.CharField(max_length=2, blank=True, default='')
    password = models.CharField(max_length=128)
    role = models.PositiveSmallIntegerField(choices=ROLE_CHOICES, default=ROLE_USER)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'users'
        ordering = ['email']

    is_authenticated = True
    is_anonymous = False

    def __str__(self):
        return self.email

    @property
    def role_name(self) -> str:
        if self.role == self.ROLE_ADMIN:
            return 'admin'
        if self.role == self.ROLE_MARKETING:
            return 'marketing'
        if self.role == self.ROLE_SUPPORT:
            return 'support'
        return 'user'

    @property
    def is_marketing(self) -> bool:
        return self.role == self.ROLE_MARKETING and self.is_active

    @property
    def is_backend_staff(self) -> bool:
        return self.role in self.BACKEND_ROLES and self.is_active

    def save(self, *args, **kwargs):
        if self.pk and self.email_verified_at:
            previous_email = type(self).objects.filter(pk=self.pk).values_list('email', flat=True).first()
            if previous_email and previous_email.strip().lower() != self.email.strip().lower():
                self.email_verified_at = None
                if kwargs.get('update_fields') is not None:
                    kwargs['update_fields'] = set(kwargs['update_fields']) | {'email_verified_at'}
        super().save(*args, **kwargs)

    def set_password(self, raw_password: str) -> None:
        self.password = make_password(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password(raw_password, self.password)

    @property
    def is_admin(self) -> bool:
        return self.role == self.ROLE_ADMIN and self.is_active


class Category(models.Model):
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, blank=True, default='')
    parent = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        related_name='children',
        on_delete=models.CASCADE,
    )
    encrypted_id = models.CharField(max_length=64, blank=True, default='')
    external_id = models.CharField(max_length=64, blank=True, default='')
    source_numeric_id = models.PositiveIntegerField(null=True, blank=True)
    bg_image = models.CharField(
        max_length=1024,
        blank=True,
        default='',
        help_text='Optional card background image for category CMS cards and navigation.',
    )
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'categories'
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['parent', 'name'],
                name='uniq_category_parent_name',
            ),
        ]

    def __str__(self):
        return self.name

    @property
    def is_parent(self) -> bool:
        return self.parent_id is None


class Venue(models.Model):
    venue_id = models.CharField(max_length=64, primary_key=True)
    name = models.CharField(max_length=255, blank=True, default='')
    address = models.CharField(max_length=1024, blank=True, default='', help_text='Street address shown in the venue directory.')
    country_code = models.CharField(max_length=2, blank=True, default='', help_text='ISO 3166-1 alpha-2 country code.')
    postal_code = models.CharField(max_length=32, blank=True, default='')
    address_region = models.CharField(max_length=255, blank=True, default='')
    timezone = models.CharField(max_length=64, blank=True, default='', help_text='IANA timezone, for example Europe/London.')
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    capacity = models.PositiveIntegerField(null=True, blank=True)
    image = models.CharField(max_length=1024, blank=True, default='')
    bg_image = models.CharField(
        max_length=1024,
        blank=True,
        default='',
        help_text='Optional card background image for venue CMS cards (logo/photo stays in image).',
    )
    image_locked = models.BooleanField(
        default=False,
        help_text='When set, SeatsBrokers sync will not replace image.',
    )
    city_name = models.CharField(max_length=255, blank=True, default='')
    country_name = models.CharField(max_length=255, blank=True, default='')
    external_numeric_id = models.PositiveIntegerField(null=True, blank=True)
    blocks = models.JSONField(default=list, blank=True)
    block_categories = models.JSONField(default=dict, blank=True)
    seat_categories = models.JSONField(
        default=list,
        blank=True,
        help_text='Seat category id/name pairs from SeatsBrokers venues API (category=true).',
    )
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'venues'
        ordering = ['name']
        indexes = [
            models.Index(fields=['name'], name='venues_name_idx'),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        errors = {}
        if self.timezone:
            try:
                ZoneInfo(self.timezone)
            except (ZoneInfoNotFoundError, ValueError):
                errors['timezone'] = 'Enter a valid IANA timezone.'
        if self.country_code and (len(self.country_code) != 2 or not self.country_code.isascii() or not self.country_code.isalpha()):
            errors['country_code'] = 'Enter a two-letter ISO country code.'
        self.country_code = self.country_code.upper()
        if self.latitude is not None and not -90 <= self.latitude <= 90:
            errors['latitude'] = 'Latitude must be between -90 and 90.'
        if self.longitude is not None and not -180 <= self.longitude <= 180:
            errors['longitude'] = 'Longitude must be between -180 and 180.'
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.name or self.venue_id


class City(models.Model):
    """Curated city card for the cities directory (image stored as an S3/media URL)."""

    slug = models.SlugField(max_length=120, unique=True)
    name = models.CharField(max_length=255)
    subtitle = models.CharField(max_length=255, blank=True, default='')
    body = models.TextField(blank=True, default='')
    image = models.CharField(max_length=1024, blank=True, default='')
    image_locked = models.BooleanField(
        default=False,
        help_text='When set, seed will not replace the image URL.',
    )
    is_published = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = 'cities'
        ordering = ['sort_order', 'name']
        verbose_name_plural = 'cities'
        indexes = [
            models.Index(fields=['is_published', 'sort_order'], name='cities_pub_sort_idx'),
        ]

    def __str__(self):
        return self.name


class Country(models.Model):
    """Curated country card for the countries directory (image stored as an S3/media URL)."""

    slug = models.SlugField(max_length=120, unique=True)
    name = models.CharField(max_length=255)
    body = models.TextField(blank=True, default='')
    image = models.CharField(max_length=1024, blank=True, default='')
    image_locked = models.BooleanField(
        default=False,
        help_text='When set, seed will not replace the image URL.',
    )
    is_published = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = 'countries'
        ordering = ['sort_order', 'name']
        verbose_name_plural = 'countries'
        indexes = [
            models.Index(fields=['is_published', 'sort_order'], name='countries_pub_sort_idx'),
        ]

    def __str__(self):
        return self.name


class Performer(models.Model):
    performer_id = models.CharField(max_length=64, primary_key=True)
    source_url = models.URLField(max_length=1024, blank=True, default='',
        help_text='Verified public source for a reconciled identity; not a supplier identifier.')
    schema_type = models.CharField(max_length=16, blank=True, default='', choices=[
        ('person', 'Person'), ('music_group', 'Music group'), ('sports_team', 'Sports team'),
        ('other', 'Other'),
    ], help_text='Entity type used for structured data. Leave blank when unknown.')
    categories = models.ManyToManyField(Category, blank=True, related_name='performers')
    name = models.CharField(max_length=255, blank=True, default='')
    image = models.CharField(max_length=1024, blank=True, default='')
    bg_image = models.CharField(
        max_length=1024,
        blank=True,
        default='',
        help_text='Optional card background image for team/club CMS cards (logo stays in image).',
    )
    storefront_href = models.CharField(
        max_length=512,
        blank=True,
        default='',
        help_text='Canonical storefront path, e.g. /teams/arsenal. Used in all CMS APIs.',
    )
    name_locked = models.BooleanField(
        default=False,
        help_text='When set, SeatsBrokers sync will not replace name.',
    )
    image_locked = models.BooleanField(
        default=False,
        help_text='When set, SeatsBrokers sync will not replace image.',
    )
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'performers'
        ordering = ['name']

    def __str__(self):
        return self.name or self.performer_id


class Tournament(models.Model):
    tournament_id = models.CharField(max_length=64, primary_key=True)
    category = models.ForeignKey(
        Category,
        null=True,
        blank=True,
        related_name='tournaments',
        on_delete=models.SET_NULL,
    )
    category_group_id = models.PositiveIntegerField(null=True, blank=True)
    category_name = models.CharField(max_length=255, blank=True, default='')
    parent_category_name = models.CharField(max_length=255, blank=True, default='')
    tournament_name = models.CharField(max_length=255, blank=True, default='')
    tournament_image = models.CharField(max_length=1024, blank=True, default='')
    bg_image = models.CharField(
        max_length=1024,
        blank=True,
        default='',
        help_text='Optional card background image (admin/catalog). Exposed as bg_image on tournament API and CMS cards.',
    )
    accent_color = models.CharField(
        max_length=7, default='#08111f',
        validators=[RegexValidator(r'^#[0-9a-fA-F]{6}$', 'Enter a six-digit hex color, such as #37003C.')],
        help_text='Competition accent for storefront hero badges. Choose a color or enter #RRGGBB.',
    )
    storefront_href = models.CharField(
        max_length=512,
        blank=True,
        default='',
        help_text='Canonical storefront path, e.g. /premier-league-tickets. Used in all CMS APIs.',
    )
    checkout_attendees = models.BooleanField(
        default=False,
        help_text=(
            "Ask for attendee details (the fields SeatsBrokers lists for the event) at checkout for "
            "this tournament's events. Off: no attendee step. An event can override it."
        ),
    )
    total_match = models.PositiveIntegerField(default=0)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'tournaments'
        ordering = ['tournament_name']

    def __str__(self):
        return self.tournament_name or self.tournament_id


class Event(models.Model):
    event_id = models.CharField(max_length=64, primary_key=True)
    external_numeric_id = models.PositiveBigIntegerField(null=True, blank=True, unique=True)
    is_olympic_session = models.BooleanField(default=False)
    session_label = models.CharField(max_length=255, blank=True, default='')
    tournament = models.ForeignKey(
        Tournament,
        null=True,
        blank=True,
        related_name='events',
        on_delete=models.SET_NULL,
    )
    category = models.ForeignKey(
        Category,
        null=True,
        blank=True,
        related_name='events',
        on_delete=models.SET_NULL,
    )
    venue = models.ForeignKey(
        Venue,
        null=True,
        blank=True,
        related_name='events',
        on_delete=models.SET_NULL,
    )
    performer_a = models.ForeignKey(
        Performer,
        null=True,
        blank=True,
        related_name='home_events',
        on_delete=models.SET_NULL,
    )
    performer_b = models.ForeignKey(
        Performer,
        null=True,
        blank=True,
        related_name='away_events',
        on_delete=models.SET_NULL,
    )
    tournament_id_external = models.CharField(max_length=64, blank=True, default='')
    stadium_id = models.CharField(max_length=64, blank=True, default='')
    team_image_a = models.CharField(max_length=1024, blank=True, default='')
    team_image_b = models.CharField(max_length=1024, blank=True, default='')
    supplier_tickets_available = models.BooleanField(null=True, default=None, editable=False)
    inventory_checked_at = models.DateTimeField(null=True, default=None, editable=False)
    price_start_from = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    match_name = models.CharField(max_length=512, blank=True, default='')
    team_name_a = models.CharField(max_length=255, blank=True, default='')
    team_name_b = models.CharField(max_length=255, blank=True, default='')
    team_id_a = models.CharField(max_length=64, blank=True, default='')
    team_id_b = models.CharField(max_length=64, blank=True, default='')
    match_date = models.DateTimeField(null=True, blank=True)
    match_time = models.CharField(max_length=32, blank=True, default='')
    event_type = models.CharField(max_length=64, blank=True, default='')
    category_name = models.CharField(max_length=255, blank=True, default='')
    subcategory_name = models.CharField(max_length=255, blank=True, default='')
    parent_category_name = models.CharField(max_length=255, blank=True, default='')
    tournament_name = models.CharField(max_length=255, blank=True, default='')
    stadium_name = models.CharField(max_length=255, blank=True, default='')
    stadium_image = models.CharField(max_length=1024, blank=True, default='')
    bg_image = models.CharField(
        max_length=1024,
        blank=True,
        default='',
        help_text='Optional card background image (admin/catalog). Exposed as bg_image on event API and CMS cards.',
    )
    country_name = models.CharField(max_length=255, blank=True, default='')
    city_name = models.CharField(max_length=255, blank=True, default='')
    timezone = models.CharField(max_length=64, blank=True, default='')
    additional_time = models.CharField(max_length=255, null=True, blank=True)
    timezone_name = models.CharField(max_length=255, null=True, blank=True)
    timezone_offset = models.CharField(max_length=16, blank=True, default='')
    additional_time_value = models.CharField(max_length=255, null=True, blank=True)
    price_with_symbol = models.CharField(max_length=64, blank=True, default='')
    icon = models.CharField(max_length=16, blank=True, default='')
    currency = models.CharField(max_length=16, blank=True, default='')
    event_date_formatted = models.CharField(max_length=64, blank=True, default='')
    event_date_utc = models.DateTimeField(null=True, blank=True)
    event_date_utc_formatted = models.CharField(max_length=64, blank=True, default='')
    event_date_expiry = models.DateTimeField(null=True, blank=True)
    event_date_utc_expiry = models.DateTimeField(null=True, blank=True)
    catalog_locked = models.BooleanField(
        default=False,
        help_text='When set, SeatsBrokers sync will not overwrite this event row.',
    )
    checkout_attendees = models.BooleanField(
        null=True,
        blank=True,
        default=None,
        help_text='Attendee details at checkout: empty = as its tournament; yes / no = always / never for this event.',
    )
    synced_at = models.DateTimeField(auto_now=True)

    def asks_checkout_attendees(self) -> bool:
        """Whether checkout asks for attendee details: this event's override, else its tournament's
        switch (off by default, as on the old storefront)."""
        if self.checkout_attendees is not None:
            return self.checkout_attendees
        tournament = self.tournament if self.tournament_id else None
        return bool(tournament and tournament.checkout_attendees)

    class Meta:
        db_table = 'events'
        ordering = ['match_date']
        indexes = [
            models.Index(fields=['match_date'], name='events_match_date_idx'),
            models.Index(fields=['parent_category_name'], name='events_parent_cat_idx'),
            models.Index(fields=['tournament_id_external'], name='events_tid_ext_idx'),
            models.Index(fields=['team_id_a'], name='events_team_id_a_idx'),
            models.Index(fields=['team_id_b'], name='events_team_id_b_idx'),
            models.Index(fields=['supplier_tickets_available', 'inventory_checked_at'], name='events_ticket_stock_idx'),
        ]

    def __str__(self):
        return self.match_name or self.event_id


class TicketRequest(models.Model):
    """Customer ticket sourcing requests (events not listed on the marketplace)."""

    store_id = models.PositiveIntegerField(default=1)
    full_name = models.CharField(max_length=255)
    email = models.EmailField(max_length=255)
    phone = models.CharField(max_length=64, blank=True, default='')
    event_name = models.CharField(max_length=500)
    event_date = models.CharField(max_length=128)
    venue = models.CharField(max_length=255, blank=True, default='')
    quantity = models.PositiveSmallIntegerField()
    seating_notes = models.CharField(max_length=500, blank=True, default='')
    budget = models.CharField(max_length=64, blank=True, default='')
    message = models.TextField(blank=True, default='')
    event_id = models.CharField(max_length=64, blank=True, default='')
    entity_kind = models.CharField(max_length=32, blank=True, default='')
    entity_id = models.CharField(max_length=64, blank=True, default='')
    locale = models.CharField(max_length=8, blank=True, default='en')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'ticket_requests'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.event_name} ({self.email})'


class Subscribe(models.Model):
    """Newsletter / marketing email signups (per storefront)."""

    email = models.EmailField(max_length=255)
    store_id = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'subscribes'
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['email', 'store_id'],
                name='uniq_subscribe_email_store',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.email} (store {self.store_id})'


class EmailOtp(models.Model):
    PURPOSE_ACCOUNT_VERIFY = 'account_verify'
    PURPOSE_SIGNUP = 'signup'
    PURPOSE_PASSWORD_RESET = 'password_reset'
    PURPOSE_CHOICES = (
        (PURPOSE_ACCOUNT_VERIFY, 'Account email verification'),
        (PURPOSE_SIGNUP, 'Signup'),
        (PURPOSE_PASSWORD_RESET, 'Password reset'),
    )

    email = models.EmailField(db_index=True)
    purpose = models.CharField(max_length=32, choices=PURPOSE_CHOICES)
    code_hash = models.CharField(max_length=64)
    payload = models.JSONField(default=dict, blank=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'email_otps'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['email', 'purpose', '-created_at']),
        ]

    @property
    def is_active(self) -> bool:
        from django.utils import timezone

        return self.used_at is None and self.expires_at > timezone.now()


class RefreshToken(models.Model):
    """Hashed refresh JWT so logout and rotation can revoke a session."""

    user = models.ForeignKey(User, related_name='refresh_tokens', on_delete=models.CASCADE)
    jti = models.CharField(max_length=64, unique=True)
    token_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'refresh_tokens'
        ordering = ['-created_at']

    @property
    def is_active(self) -> bool:
        from django.utils import timezone

        return self.revoked_at is None and self.expires_at > timezone.now()


class PasswordResetToken(models.Model):
    user = models.ForeignKey(User, related_name='password_reset_tokens', on_delete=models.CASCADE)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'password_reset_tokens'
        ordering = ['-created_at']

    @property
    def is_active(self) -> bool:
        from django.utils import timezone

        return self.used_at is None and self.expires_at > timezone.now()


class ApiConnection(models.Model):
    key = models.SlugField(unique=True, default='seatsbrokers')
    name = models.CharField(max_length=120, default='Catalog API')
    base_url = models.URLField(max_length=500)
    token_encrypted = models.TextField(blank=True, default='')
    enabled = models.BooleanField(default=True)
    automated = models.BooleanField(default=False)
    interval_minutes = models.PositiveIntegerField(default=60)
    next_run_at = models.DateTimeField(null=True, blank=True)
    worker_seen_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'api_connections'

    def set_token(self, token):
        from api.services.connection_secrets import cipher
        self.token_encrypted = cipher().encrypt(token.encode()).decode()

    def get_token(self):
        from api.services.connection_secrets import cipher
        return cipher().decrypt(self.token_encrypted.encode()).decode() if self.token_encrypted else ''


class CatalogSyncRun(models.Model):
    connection = models.ForeignKey(ApiConnection, on_delete=models.PROTECT, related_name='runs')
    status = models.CharField(max_length=16, default='queued', db_index=True)
    trigger = models.CharField(max_length=16, default='manual')
    scope = models.CharField(max_length=16, default='all')
    start_page = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    heartbeat_at = models.DateTimeField(null=True, blank=True)
    counts = models.JSONField(default=dict)
    progress = models.CharField(max_length=500, blank=True, default='')
    error = models.CharField(max_length=500, blank=True, default='')

    class Meta:
        db_table = 'catalog_sync_runs'
        ordering = ['-id']


class SellerApplication(models.Model):
    STATUS_CHOICES = [('pending', 'Pending'), ('reviewing', 'Under review'), ('approved', 'Approved'), ('rejected', 'Rejected')]
    seller_type = models.CharField(max_length=10, choices=[('individual', 'Individual'), ('business', 'Business')])
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    email = models.EmailField()
    phone = models.CharField(max_length=40)
    address = models.CharField(max_length=500)
    country = models.CharField(max_length=100)
    postal_code = models.CharField(max_length=32)
    city = models.CharField(max_length=100)
    selling_history = models.TextField()
    terms = models.BooleanField(default=False)
    locale = models.CharField(max_length=2, default='en')
    status = models.CharField(max_length=20, default='pending', db_index=True, choices=STATUS_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'seller_applications'
        ordering = ['-created_at']


class SellerApplicationReview(models.Model):
    application = models.ForeignKey(SellerApplication, on_delete=models.CASCADE, related_name='reviews')
    actor_id = models.CharField(max_length=80)
    actor_email = models.EmailField()
    previous_status = models.CharField(max_length=20)
    status = models.CharField(max_length=20)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'seller_application_reviews'
        ordering = ['-created_at', '-pk']


class Currency(models.Model):
    """A currency visitors can pick on the storefront, with its exchange rate.

    SeatsBrokers prices every event in the event's own currency (mostly GBP) and can't convert,
    so 1boxV3 converts card prices itself: ``rate`` is units of this currency per 1 GBP (the base),
    plus an optional ``markup_percent``. Rates are updated daily from a live source
    (api/services/currency.py) unless ``auto_update`` is off, when the admin's rate stays.
    Event ticket pages always show the event's own currency (as on the old storefront).
    """

    BASE = 'GBP'

    code = models.CharField(max_length=3, primary_key=True, help_text='ISO code, e.g. EUR.')
    name = models.CharField(max_length=64, blank=True, default='')
    symbol = models.CharField(max_length=8, help_text='Shown before prices, e.g. €.')
    rate = models.DecimalField(
        max_digits=14, decimal_places=6, null=True, blank=True,
        help_text='Units of this currency per 1 GBP. Empty: not offered until a rate is set.',
    )
    markup_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=0,
        help_text='Added to the rate when converting to this currency (covers conversion costs).',
    )
    auto_update = models.BooleanField(default=True, help_text='Update the rate daily from live rates.')
    is_enabled = models.BooleanField(default=True, help_text='Offered in the storefront currency menu.')
    is_default = models.BooleanField(default=False, help_text='Selected for visitors who haven\'t chosen one.')
    sort_order = models.PositiveSmallIntegerField(default=0)
    rate_source = models.CharField(max_length=32, blank=True, default='')
    rate_updated_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'currencies'
        ordering = ['sort_order', 'code']

    def __str__(self):
        return self.code

    def effective_rate(self):
        """Units per 1 GBP used for conversion (rate plus markup); None without a rate."""
        from decimal import Decimal

        if self.code == self.BASE:
            return Decimal('1')
        if not self.rate:
            return None
        return self.rate * (1 + (self.markup_percent or 0) / Decimal('100'))


class CatalogResetBackup(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    payload = models.JSONField(default=list)
    counts = models.JSONField(default=dict)
    run = models.ForeignKey(CatalogSyncRun, null=True, on_delete=models.PROTECT)
    restored = models.BooleanField(default=False)
    completed = models.BooleanField(default=False)


class ContactEnquiry(models.Model):
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    email = models.EmailField()
    phone = models.CharField(max_length=64)
    country = models.CharField(max_length=100)
    message = models.TextField()
    terms = models.BooleanField(default=False)
    locale = models.CharField(max_length=2, default='en')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
