from django.db import models

from notifications import registry


class EmailMessage(models.Model):
    """One email: the log entry and the outbox row. ``notifications.services.send`` renders and
    saves it, then delivers it; a failed delivery is retried by ``process_email_outbox`` with
    backoff until ``EMAIL_MAX_ATTEMPTS``, after which it is ``failed`` and shows in /admin."""

    STATUS_QUEUED = 'queued'  # not tried yet
    STATUS_RETRYING = 'retrying'  # an attempt failed; tried again at next_attempt_at
    STATUS_SENT = 'sent'  # the mail server accepted it (not an inbox-delivery receipt)
    STATUS_FAILED = 'failed'  # gave up (or a one-time code, which is never retried)
    STATUS_CANCELLED = 'cancelled'  # an admin stopped the retries
    STATUS_CHOICES = (
        (STATUS_QUEUED, 'Queued'),
        (STATUS_RETRYING, 'Retrying'),
        (STATUS_SENT, 'Sent'),
        (STATUS_FAILED, 'Failed'),
        (STATUS_CANCELLED, 'Cancelled'),
    )
    PENDING_STATUSES = (STATUS_QUEUED, STATUS_RETRYING)

    key = models.CharField(max_length=64, db_index=True, help_text='Email type (notifications/registry.py)')
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_QUEUED, db_index=True)
    to = models.CharField(max_length=1000, help_text='Comma-separated recipients')
    cc = models.CharField(max_length=1000, blank=True, default='')
    bcc = models.CharField(max_length=1000, blank=True, default='')
    reply_to = models.CharField(max_length=500, blank=True, default='')
    from_email = models.CharField(max_length=255)
    subject = models.CharField(max_length=500)
    text_body = models.TextField(blank=True, default='')
    html_body = models.TextField(blank=True, default='')
    # References resolved at send time, e.g. [{"kind": "ticket_file", "id": 12}] (see attachments.py).
    attachments = models.JSONField(default=list, blank=True)
    locale = models.CharField(max_length=8, blank=True, default='en')
    # One-time codes are stored masked, so the stored copy can't be sent again.
    masked = models.BooleanField(default=False)
    # Sent from the template editor with sample data.
    is_test = models.BooleanField(default=False)
    template_version = models.ForeignKey('EmailTemplateVersion', null=True, blank=True, on_delete=models.SET_NULL,
                                         related_name='+', help_text='Empty = the built-in default')

    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=500, blank=True, default='')
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    redirected_to = models.CharField(max_length=255, blank=True, default='',
                                     help_text='EMAIL_TEST_RECIPIENT at send time (test environments)')

    booking = models.ForeignKey('checkout.Booking', null=True, blank=True, on_delete=models.SET_NULL, related_name='emails')
    cart = models.ForeignKey('checkout.Cart', null=True, blank=True, on_delete=models.SET_NULL, related_name='emails')
    user = models.ForeignKey('api.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='emails')
    seller_application = models.ForeignKey('api.SellerApplication', null=True, blank=True, on_delete=models.SET_NULL,
                                           related_name='emails')
    listing = models.ForeignKey('listings.Listing', null=True, blank=True, on_delete=models.SET_NULL, related_name='emails')
    ref = models.CharField(max_length=64, blank=True, default='', db_index=True,
                           help_text='Finer source record, e.g. delivery:12 (used by the sender\'s hooks)')
    idempotency_key = models.CharField(max_length=191, null=True, blank=True, unique=True)
    resend_of = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='resends')
    requested_by = models.CharField(max_length=255, blank=True, default='', help_text='Admin email; empty = system')

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'email_messages'
        ordering = ['-created_at', '-id']
        indexes = [models.Index(fields=['status', 'next_attempt_at'], name='email_outbox_due')]

    def __str__(self) -> str:
        return f'{self.key} → {self.to}'

    @property
    def type(self):
        return registry.TYPES.get(self.key)

    @property
    def type_name(self) -> str:
        return registry.label(self.key)

    @property
    def recipients(self) -> list[str]:
        return split_addresses(self.to)

    @property
    def can_retry(self) -> bool:
        """Send this same message again (only a stored, unmasked copy can be)."""
        return (self.status in (self.STATUS_QUEUED, self.STATUS_RETRYING, self.STATUS_FAILED)
                and not self.masked and bool(self.text_body or self.html_body)
                and bool(self.type and self.type.can_resend))

    @property
    def can_cancel(self) -> bool:
        return self.status in (self.STATUS_QUEUED, self.STATUS_RETRYING, self.STATUS_FAILED)

    @property
    def can_resend(self) -> bool:
        email_type = self.type
        if email_type is None or not email_type.can_resend:
            return False
        if email_type.resend == registry.RERENDER:
            return True
        return not self.masked and bool(self.text_body or self.html_body)


class EmailAction(models.Model):
    """An admin's retry / resend / cancel, shown in Audit logs."""

    ACTION_CHOICES = (('retry', 'Retry'), ('resend', 'Resend'), ('cancel', 'Cancel'))

    message = models.ForeignKey(EmailMessage, on_delete=models.CASCADE, related_name='actions')
    action = models.CharField(max_length=16, choices=ACTION_CHOICES)
    actor_id = models.CharField(max_length=64)
    actor_email = models.CharField(max_length=255, blank=True, default='')
    note = models.CharField(max_length=500, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'email_actions'
        ordering = ['-created_at', '-id']

    def __str__(self) -> str:
        return f'{self.action} {self.message_id}'


class EmailTemplateVersion(models.Model):
    """The wording of one email in one language, edited in Admin → Emails → Templates. Versions
    are never changed: saving, restoring or resetting adds one, and the latest is used. With no
    version, the built-in default (the template files named in the registry) is used. ``key``
    ``layout`` is the shared branded frame (``{{ content }}`` is where the email goes)."""

    LAYOUT = 'layout'

    key = models.CharField(max_length=64)
    locale = models.CharField(max_length=8, default='en')
    version = models.PositiveIntegerField()
    subject = models.CharField(max_length=500, blank=True, default='')
    text_body = models.TextField(blank=True, default='')
    html_body = models.TextField(blank=True, default='')
    use_layout = models.BooleanField(default=False, help_text='Wrap the HTML in the shared branded layout')
    # "Reset to default": from this version on the built-in default is used again (and follows
    # later code changes to it); the fields above are empty.
    is_reset = models.BooleanField(default=False)
    note = models.CharField(max_length=255, blank=True, default='')
    actor_id = models.CharField(max_length=64, blank=True, default='')
    created_by = models.CharField(max_length=255, blank=True, default='', help_text='Admin email')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'email_template_versions'
        ordering = ['-version']
        constraints = [models.UniqueConstraint(fields=['key', 'locale', 'version'], name='email_template_version_unique')]

    def __str__(self) -> str:
        return f'{self.key} {self.locale} v{self.version}'


class EmailTypeSetting(models.Model):
    """Per-email switches edited in Admin → Emails → Templates. No row = defaults."""

    key = models.CharField(max_length=64, unique=True)
    enabled = models.BooleanField(default=True)
    from_email = models.CharField(max_length=255, blank=True, default='',
                                  help_text='e.g. 1BoxOffice <noreply@1boxoffice.com>; empty = the default sender')
    reply_to = models.CharField(max_length=500, blank=True, default='')
    recipients = models.CharField(max_length=1000, blank=True, default='',
                                  help_text='Team emails only: comma-separated; empty = the server setting')
    bcc = models.CharField(max_length=1000, blank=True, default='',
                           help_text='Comma-separated; a hidden copy of every one of these emails goes to them')
    updated_by = models.CharField(max_length=255, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'email_type_settings'

    def __str__(self) -> str:
        return self.key


def split_addresses(value: str) -> list[str]:
    return [part.strip() for part in (value or '').split(',') if part.strip()]
