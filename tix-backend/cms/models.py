from __future__ import annotations

import secrets
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.text import slugify

from cms.api_key import invalidate_api_key_cache
from cms.upload_paths import cms_media_upload_to


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class CmsMediaAsset(TimeStampedModel):
    """Uploaded image/file referenced by CMS URL fields (seo_image_url, image_url, etc.)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    file = models.FileField(upload_to=cms_media_upload_to)
    original_name = models.CharField(max_length=255, blank=True, default='')
    title = models.CharField(max_length=255, blank=True, default='')
    title_ar = models.CharField(max_length=255, blank=True, default='')
    seo_filename = models.CharField(
        max_length=120,
        blank=True,
        default='',
        help_text='SEO-friendly name (used in the stored file name). Editable in Media library.',
    )
    alt_text = models.CharField(
        max_length=255,
        blank=True,
        default='',
        help_text='Accessibility / image alt text for the storefront.',
    )
    alt_text_ar = models.CharField(max_length=255, blank=True, default='')
    caption = models.TextField(blank=True, default='')
    caption_ar = models.TextField(blank=True, default='')
    decorative = models.BooleanField(default=False)
    rights = models.TextField(blank=True, default='')
    rights_owner = models.CharField(max_length=200, blank=True, default='')
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    variants = models.JSONField(default=list)
    content_type = models.CharField(max_length=128, blank=True, default='')
    byte_size = models.PositiveIntegerField(default=0)
    library_path = models.CharField(
        max_length=512,
        blank=True,
        null=True,
        unique=True,
        db_index=True,
        help_text='Relative path under site_images/ (maps to GET /images/<path>).',
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='cms_media_uploads',
    )

    class Meta:
        db_table = 'cms_media_assets'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return self.title or self.seo_filename or self.original_name or str(self.pk)

    @property
    def public_url(self) -> str:
        if not self.file:
            return ''
        from cms.storage import cms_media_storage

        self.file.storage = cms_media_storage()
        return self.file.url


class NotFoundURL(models.Model):
    """Aggregated observed misses, without cookies, credentials or visitor identity."""
    CAUSES = (
        ('missing_route', 'No matching route'), ('unpublished', 'Page is unpublished'),
        ('missing_media', 'Image or file not found'), ('intentional', 'Intentional removal'),
        ('pagination', 'Page number out of range'), ('published_route', 'Published page could not be served'),
        ('not_found', 'Resource not found'),
    )
    STATES = (('open', 'Open'), ('resolved', 'Resolved'), ('ignored', 'Ignored'))
    fingerprint = models.CharField(max_length=64, unique=True)
    source = models.CharField(max_length=16, choices=(('storefront', 'Storefront'), ('backend', 'Backend / API')))
    path = models.CharField(max_length=2048)
    method = models.CharField(max_length=10, default='GET')
    cause = models.CharField(max_length=24, choices=CAUSES, default='not_found')
    detail = models.CharField(max_length=500, blank=True)
    referrer = models.CharField(max_length=2048, blank=True)
    view_name = models.CharField(max_length=160, blank=True)
    hits = models.PositiveBigIntegerField(default=1)
    first_seen = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField()
    state = models.CharField(max_length=16, choices=STATES, default='open')
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'cms_not_found_urls'
        ordering = ['-last_seen', '-pk']
        indexes = [models.Index(fields=['state', '-last_seen'], name='cms_404_state_seen_idx'),
                   models.Index(fields=['source', 'cause'], name='cms_404_source_cause_idx')]


class SitePage(TimeStampedModel):
    """A frontend page whose copy, nav, and sections live in the database."""

    TYPE_SECTION_LIBRARY = 'section_library'
    TYPE_CONTENT = 'content'
    TYPE_TOPBAR = 'topbar'
    TYPE_HOMEPAGE = 'homepage'
    TYPE_FOOTER = 'footer'
    TYPE_AUTH = 'auth'
    TYPE_CATEGORY_HUB = 'category_hub'
    TYPE_DIRECTORY = 'directory'
    TYPE_ENTITY_DETAIL = 'entity_detail'
    TYPE_REQUEST_TICKET = 'request_ticket'
    TYPE_CHOICES = (
        (TYPE_SECTION_LIBRARY, 'Common sections (internal)'),
        (TYPE_CONTENT, 'Content / company page'),
        (TYPE_TOPBAR, 'Topbar'),
        (TYPE_HOMEPAGE, 'Homepage'),
        (TYPE_FOOTER, 'Footer'),
        (TYPE_AUTH, 'Auth modals'),
        (TYPE_CATEGORY_HUB, 'Category hub'),
        (TYPE_DIRECTORY, 'Directory (teams / tournaments / artists)'),
        (TYPE_ENTITY_DETAIL, 'Entity detail (team / tournament / artist)'),
        (TYPE_REQUEST_TICKET, 'Request ticket form'),
    )

    slug = models.SlugField(max_length=80, unique=True)
    title = models.CharField(max_length=255)
    page_type = models.CharField(max_length=32, choices=TYPE_CHOICES)
    is_published = models.BooleanField(default=True)
    search_index_approved = models.BooleanField(default=False)
    seo_title = models.CharField(max_length=255, blank=True, default='')
    seo_description = models.TextField(blank=True, default='')
    seo_image_url = models.URLField(max_length=1024, blank=True, default='')
    extra = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = 'cms_pages'
        ordering = ['page_type']
        indexes = [
            models.Index(fields=['page_type'], name='cms_pages_page_type_idx'),
            models.Index(fields=['is_published', 'slug'], name='cms_pages_pub_slug_idx'),
            models.Index(fields=['page_type', 'is_published'], name='cms_pages_type_pub_idx'),
        ]

    def __str__(self) -> str:
        return f'{self.title} ({self.slug})'

    def clean(self) -> None:
        self.slug = slugify(self.slug) or self.slug
        if not self.slug:
            raise ValidationError({'slug': 'Slug is required.'})
        from cms.placeholder_text import placeholder_errors
        extra_seo = (self.extra or {}).get('seo') if isinstance(self.extra, dict) else None
        extra_seo = extra_seo if isinstance(extra_seo, dict) else {}
        errors = placeholder_errors({
            'title': self.title, 'seo_title': self.seo_title, 'seo_description': self.seo_description,
        })
        extra_errors = placeholder_errors({'SEO title': extra_seo.get('title'), 'SEO description': extra_seo.get('description')})
        if extra_errors:
            errors['extra'] = ' '.join(extra_errors.values())
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs) -> None:
        self.slug = slugify(self.slug) or self.slug
        old_slug = getattr(self, '_admin_old_slug', None)
        from django.db import transaction
        with transaction.atomic():
            if old_slug and old_slug != self.slug:
                from cms.pages.rename import rename_page
                del self._admin_old_slug
                rename_page(self, old_slug)
            super().save(*args, **kwargs)
        if self.page_type == self.TYPE_TOPBAR:
            from django.core.cache import cache

            cache.delete('dashboard:topbar_logo_url:v1')

    @classmethod
    def topbar(cls) -> SitePage | None:
        return cls.objects.filter(page_type=cls.TYPE_TOPBAR).first()

    @classmethod
    def homepage(cls) -> SitePage | None:
        return cls.objects.filter(page_type=cls.TYPE_HOMEPAGE).first()

    @classmethod
    def footer(cls) -> SitePage | None:
        return cls.objects.filter(page_type=cls.TYPE_FOOTER).first()

    @classmethod
    def auth(cls) -> SitePage | None:
        return cls.objects.filter(page_type=cls.TYPE_AUTH).first()

    @classmethod
    def request_ticket(cls) -> SitePage | None:
        return cls.objects.filter(page_type=cls.TYPE_REQUEST_TICKET).first()


class NavMenu(TimeStampedModel):
    """A named group of links (utility bar, primary nav, footer column, etc.)."""

    page = models.ForeignKey(SitePage, related_name='menus', on_delete=models.CASCADE)
    key = models.SlugField(max_length=64)
    label = models.CharField(max_length=255)
    slug = models.SlugField(max_length=80)
    is_visible = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    extra = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = 'cms_nav_menus'
        ordering = ['sort_order', 'id']
        indexes = [
            models.Index(fields=['page', 'sort_order'], name='cms_nav_menus_page_sort_idx'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['page', 'key'], name='uniq_cms_menu_page_key'),
            models.UniqueConstraint(fields=['page', 'slug'], name='uniq_cms_menu_page_slug'),
        ]

    def __str__(self) -> str:
        return self.label

    def siblings(self):
        return NavMenu.objects.filter(page_id=self.page_id)

    def save(self, *args, **kwargs) -> None:
        self.key = slugify(self.key) or self.key
        self.slug = slugify(self.slug) or slugify(self.label) or self.slug
        super().save(*args, **kwargs)


class NavItem(TimeStampedModel):
    """A main nav link or nested subnav entry."""

    menu = models.ForeignKey(NavMenu, related_name='items', on_delete=models.CASCADE)
    parent = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        related_name='children',
        on_delete=models.CASCADE,
    )
    label = models.CharField(max_length=255)
    slug = models.SlugField(max_length=80)
    href = models.CharField(max_length=512, blank=True, default='')
    description = models.CharField(max_length=512, blank=True, default='')
    icon = models.CharField(max_length=64, blank=True, default='')
    badge = models.CharField(max_length=64, blank=True, default='')
    image_url = models.URLField(max_length=1024, blank=True, default='')
    open_in_new_tab = models.BooleanField(default=False)
    is_visible = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    extra = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = 'cms_nav_items'
        ordering = ['sort_order', 'id']
        indexes = [
            models.Index(fields=['menu', 'parent', 'sort_order'], name='cms_nav_items_menu_tree_idx'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['menu', 'slug'], name='uniq_cms_nav_item_menu_slug'),
        ]

    def __str__(self) -> str:
        return self.label

    def siblings(self):
        return NavItem.objects.filter(menu_id=self.menu_id, parent_id=self.parent_id)

    def clean(self) -> None:
        if self.parent_id and self.parent_id == self.pk:
            raise ValidationError('A nav item cannot be its own parent.')
        if self.parent_id and self.parent and self.parent.menu_id != self.menu_id:
            raise ValidationError('Parent must belong to the same menu.')

    def save(self, *args, **kwargs) -> None:
        self.slug = slugify(self.slug) or slugify(self.label) or self.slug
        super().save(*args, **kwargs)


class PageSection(TimeStampedModel):
    """One homepage (or page) block: hero, reviews, competitions, etc."""

    page = models.ForeignKey(SitePage, related_name='sections', on_delete=models.CASCADE)
    key = models.SlugField(max_length=64)
    heading = models.CharField(max_length=255, blank=True, default='')
    subheading = models.CharField(max_length=512, blank=True, default='')
    body = models.TextField(blank=True, default='')
    cta_label = models.CharField(max_length=128, blank=True, default='')
    cta_href = models.CharField(max_length=512, blank=True, default='')
    background_image_url = models.URLField(max_length=1024, blank=True, default='')
    is_visible = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    extra = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = 'cms_page_sections'
        ordering = ['sort_order', 'id']
        indexes = [
            models.Index(fields=['page', 'sort_order'], name='cms_ps_page_sort_idx'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['page', 'key'], name='uniq_cms_section_page_key'),
        ]

    def __str__(self) -> str:
        return self.heading or self.key

    def siblings(self):
        return PageSection.objects.filter(page_id=self.page_id)

    def save(self, *args, **kwargs) -> None:
        self.key = slugify(self.key) or self.key
        super().save(*args, **kwargs)


class SectionItem(TimeStampedModel):
    """A card, link, review, team, or other row inside a page section."""

    section = models.ForeignKey(PageSection, related_name='items', on_delete=models.CASCADE)
    title = models.CharField(max_length=255)
    subtitle = models.CharField(max_length=255, blank=True, default='')
    body = models.TextField(blank=True, default='')
    slug = models.SlugField(max_length=80, blank=True, default='')
    href = models.CharField(max_length=512, blank=True, default='')
    image_url = models.URLField(max_length=1024, blank=True, default='')
    bg_image = models.URLField(
        max_length=1024,
        blank=True,
        default='',
        help_text='Card background photo (API: bg_image). Use image_url for logos/icons only.',
    )
    badge = models.CharField(max_length=64, blank=True, default='')
    is_visible = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    extra = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = 'cms_section_items'
        ordering = ['sort_order', 'id']
        indexes = [
            models.Index(fields=['section', 'sort_order'], name='cms_si_sec_sort_idx'),
        ]

    def __str__(self) -> str:
        return self.title

    def siblings(self):
        return SectionItem.objects.filter(section_id=self.section_id)

    def save(self, *args, **kwargs) -> None:
        if self.slug:
            self.slug = slugify(self.slug)
        super().save(*args, **kwargs)


class SiteLocale(TimeStampedModel):
    """Published storefront languages — drives ?lang= validation and RTL/LTR."""

    code = models.CharField(max_length=16, unique=True)
    label = models.CharField(max_length=64)
    direction = models.CharField(
        max_length=3,
        choices=(('ltr', 'Left-to-right'), ('rtl', 'Right-to-left')),
        default='ltr',
    )
    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = 'cms_site_locales'
        ordering = ['sort_order', 'code']

    def __str__(self) -> str:
        return self.label

    def save(self, *args, **kwargs) -> None:
        self.code = (self.code or '').strip().lower()
        super().save(*args, **kwargs)
        if self.is_default:
            SiteLocale.objects.filter(is_default=True).exclude(pk=self.pk).update(is_default=False)


class LocaleString(TimeStampedModel):
    """Per-field translations for CMS, catalog, and shared labels — edited in admin only."""

    object_type = models.CharField(max_length=64)
    object_id = models.CharField(max_length=255)
    field_name = models.CharField(max_length=64)
    locale = models.CharField(max_length=16)
    value = models.TextField()

    class Meta:
        db_table = 'cms_locale_strings'
        indexes = [models.Index(fields=['object_type', 'locale', 'field_name'], name='cms_locale_map_lookup')]
        ordering = ['object_type', 'object_id', 'field_name', 'locale']
        constraints = [
            models.UniqueConstraint(
                fields=['object_type', 'object_id', 'field_name', 'locale'],
                name='uniq_cms_locale_string',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.object_type}:{self.object_id}.{self.field_name}[{self.locale}]'


class BlogPost(TimeStampedModel):
    """Published blog article for the storefront /blog grid (paginated public API)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.SlugField(max_length=120, unique=True)
    title = models.CharField(max_length=255)
    excerpt = models.TextField(blank=True, default='')
    href = models.CharField(max_length=512, blank=True, default='')
    image_url = models.URLField(max_length=1024, blank=True, default='')
    category_slug = models.SlugField(max_length=64, blank=True, default='')
    category_label = models.CharField(max_length=128, blank=True, default='')
    topic_label = models.CharField(
        max_length=128,
        blank=True,
        default='',
        help_text='Optional overlay tag on the card image (e.g. Fan Experience & Culture).',
    )
    published_at = models.DateField(null=True, blank=True)
    is_featured = models.BooleanField(default=False)
    is_published = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    content_html = models.TextField(blank=True, default='')
    author_name = models.CharField(max_length=128, blank=True, default='')
    author_bio = models.TextField(blank=True, default='')
    seo_title = models.CharField(max_length=255, blank=True, default='')
    seo_description = models.CharField(max_length=320, blank=True, default='')

    class Meta:
        db_table = 'cms_blog_posts'
        ordering = ['-published_at', 'sort_order', 'id']
        indexes = [
            models.Index(fields=['is_published', '-published_at'], name='cms_blog_pub_date_idx'),
            models.Index(fields=['is_published', 'category_slug'], name='cms_blog_pub_cat_idx'),
        ]

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs) -> None:
        self.slug = slugify(self.slug) or self.slug
        if not self.href and self.slug:
            self.href = f'/blog/{self.slug}'
        super().save(*args, **kwargs)


class SiteConfiguration(TimeStampedModel):
    """Singleton site settings (API keys, future flags). One row with pk=1."""

    SINGLETON_PK = 1

    website_files = models.JSONField(default=dict, blank=True)
    analytics_settings = models.JSONField(default=dict, blank=True)

    api_key = models.CharField(max_length=128, blank=True, default='')
    api_key_prefix = models.CharField(
        max_length=16,
        blank=True,
        default='',
        help_text='First characters of the active key (legacy / logs).',
    )

    class Meta:
        db_table = 'cms_site_configuration'
        verbose_name = 'site configuration'
        verbose_name_plural = 'site configuration'

    def __str__(self) -> str:
        return 'Site configuration'

    def save(self, *args, **kwargs) -> None:
        self.pk = self.SINGLETON_PK
        super().save(*args, **kwargs)
        invalidate_api_key_cache()

    @classmethod
    def load(cls) -> SiteConfiguration:
        obj, _ = cls.objects.get_or_create(pk=cls.SINGLETON_PK)
        return obj

    @classmethod
    def masked_api_key_display(cls) -> str:
        config = cls.load()
        if not config.api_key:
            return 'Not configured'
        prefix = (config.api_key_prefix or config.api_key[:12]).strip()
        return f'{prefix}…'

    @classmethod
    def rotate_api_key(cls) -> str:
        """Generate a new random key, persist it in plain text, and return the full secret."""
        label = secrets.token_urlsafe(6)[:8]
        secret = secrets.token_urlsafe(32)
        full_key = f'tix_{label}_{secret}'
        config = cls.load()
        config.api_key = full_key
        config.api_key_prefix = full_key[:12]
        config.save(update_fields=['api_key', 'api_key_prefix', 'updated_at'])
        return full_key


class SEOChangeQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValueError('SEO history cannot be edited.')

    def delete(self):
        raise ValueError('SEO history cannot be deleted through the application.')

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValueError('SEO history cannot be edited.')


class SEOChange(models.Model):
    """Append-only journal of SEO editor saves; never contains commerce records."""
    objects = SEOChangeQuerySet.as_manager()

    page_id = models.PositiveBigIntegerField(db_index=True)
    actor_id = models.CharField(max_length=80)
    created_at = models.DateTimeField(auto_now_add=True)
    source = models.CharField(max_length=40, default='dashboard.seo')
    before_revision = models.CharField(max_length=64)
    after_revision = models.CharField(max_length=64)
    changes = models.JSONField(default=list)

    class Meta:
        db_table = 'cms_seo_changes'
        ordering = ['-created_at', '-pk']

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError('SEO history cannot be edited.')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError('SEO history cannot be deleted through the application.')


class EditorialRevision(TimeStampedModel):
    page = models.ForeignKey(SitePage, on_delete=models.PROTECT, related_name='editorial_revisions')
    locale = models.CharField(max_length=16, default='en')
    actor_id = models.CharField(max_length=80)
    base_revision = models.CharField(max_length=64)
    changes = models.JSONField(default=list)
    reason = models.CharField(max_length=500)
    status = models.CharField(max_length=24, default='draft', db_index=True)
    validation = models.JSONField(default=dict)
    scheduled_at = models.DateTimeField(null=True, blank=True, db_index=True)
    published_at = models.DateTimeField(null=True, blank=True)
    published_by = models.CharField(max_length=80, blank=True)
    verification = models.JSONField(default=dict)

    class Meta:
        db_table = 'cms_editorial_revisions'
        ordering = ['-created_at', '-pk']


class SEOIssue(TimeStampedModel):
    key = models.CharField(max_length=64, unique=True)
    page = models.ForeignKey(SitePage, null=True, on_delete=models.SET_NULL)
    kind = models.CharField(max_length=64)
    severity = models.CharField(max_length=16, default='warning')
    state = models.CharField(max_length=20, default='open', db_index=True)
    owner_id = models.CharField(max_length=80, blank=True)
    due_at = models.DateTimeField(null=True, blank=True)
    last_seen = models.DateTimeField()
    evidence = models.JSONField(default=dict)
    occurrences = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = 'cms_seo_issues'
        ordering = ['-last_seen']


class TranslationReview(TimeStampedModel):
    page = models.ForeignKey(SitePage, on_delete=models.PROTECT)
    locale = models.CharField(max_length=16, default='ar')
    tier = models.CharField(max_length=2, default='T1')
    actor_id = models.CharField(max_length=80)
    source_revision = models.CharField(max_length=64)
    source = models.JSONField(default=list)
    translated = models.JSONField(default=list)
    qa = models.JSONField(default=dict)
    status = models.CharField(max_length=24, default='queued', db_index=True)
    reviewer_id = models.CharField(max_length=80, blank=True)
    model = models.CharField(max_length=100, blank=True)
    prompt_version = models.CharField(max_length=64, default='arabic-v1')
    glossary_version = models.CharField(max_length=64, default='1')
    attempts = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = 'cms_translation_reviews'
        ordering = ['-created_at', '-pk']


class InventorySnapshot(models.Model):
    event_id = models.CharField(max_length=64)
    captured_at = models.DateTimeField()
    bucket = models.DateTimeField()
    available = models.BooleanField()
    currencies = models.JSONField(default=dict)
    listing_count = models.PositiveIntegerField(default=0)
    ticket_count = models.PositiveIntegerField(default=0)
    source = models.CharField(max_length=40, default='seatsbrokers')

    class Meta:
        db_table = 'cms_inventory_snapshots'
        constraints = [models.UniqueConstraint(fields=['event_id', 'bucket'], name='cms_inventory_event_bucket')]
        indexes = [models.Index(fields=['event_id', '-captured_at'], name='cms_inventory_event_time'),
                   models.Index(fields=['event_id', '-captured_at', '-id'], name='cms_inventory_latest')]


class SEORouteRule(TimeStampedModel):
    source_path = models.CharField(max_length=500, unique=True)
    destination_path = models.CharField(max_length=500, blank=True)
    status_code = models.PositiveSmallIntegerField(default=301)
    reason = models.CharField(max_length=500)
    actor_id = models.CharField(max_length=80)
    enabled = models.BooleanField(default=True)

    class Meta:
        db_table = 'cms_seo_route_rules'
        ordering = ['source_path']


class LiveContentModule(TimeStampedModel):
    KINDS = [(key, label) for key, label in (
        ('ticket_card', 'Live ticket card'), ('fixture_list', 'Upcoming fixtures'),
        ('category_prices', 'Category price table'), ('smart_sentence', 'Live price sentence'),
        ('key_facts', 'Event key facts'), ('data_faq', 'Live ticket FAQ'),
        ('season', 'Season block'), ('update_log', 'Editorial update'),
        ('time_to_event', 'Days to event'), ('related_events', 'Related events'))]
    page = models.ForeignKey(SitePage, on_delete=models.CASCADE, related_name='live_modules')
    kind = models.CharField(max_length=32, choices=KINDS)
    title = models.CharField(max_length=200, blank=True)
    title_ar = models.CharField(max_length=200, blank=True)
    body = models.TextField(blank=True)
    body_ar = models.TextField(blank=True)
    event_ids = models.JSONField(default=list, blank=True)
    entity_kind = models.CharField(max_length=20, blank=True)
    entity_id = models.CharField(max_length=64, blank=True)
    currency = models.CharField(max_length=3, default='GBP')
    season = models.CharField(max_length=80, blank=True)
    season_ar = models.CharField(max_length=80, blank=True)
    placement = models.CharField(max_length=20, default='footer', choices=[('top', 'Before page content'), ('footer', 'After page content')])
    mode = models.CharField(max_length=12, default='dynamic', choices=[('dynamic', 'Catalogue data'), ('manual', 'Saved text only')])
    is_visible = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=10)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.CharField(max_length=80, blank=True)

    class Meta:
        db_table = 'cms_live_modules'
        ordering = ['sort_order', 'pk']


class EventLifecycle(TimeStampedModel):
    # Keep the provider ID and all editorial state through catalog replacement.
    event = models.OneToOneField('api.Event', on_delete=models.DO_NOTHING, db_constraint=False, related_name='seo_lifecycle')
    status = models.CharField(max_length=20, default='scheduled', choices=[
        ('scheduled', 'Scheduled'), ('postponed', 'Postponed'), ('rescheduled', 'Rescheduled'),
        ('cancelled', 'Cancelled'), ('ended', 'Ended')])
    previous_start = models.DateTimeField(null=True, blank=True)
    start = models.DateTimeField(null=True, blank=True)
    end = models.DateTimeField(null=True, blank=True)
    reason = models.CharField(max_length=500)
    actor_id = models.CharField(max_length=80)

    notice = models.CharField(max_length=500, blank=True)
    notice_ar = models.CharField(max_length=500, blank=True)
    grace_minutes = models.PositiveSmallIntegerField(default=240)
    ending = models.CharField(max_length=16, default='pending', choices=[
        ('pending','Needs review'), ('archive','Keep useful history'),
        ('redirect','Equivalent page redirect'), ('not_found','Not found (404)'), ('gone','Gone (410)')])
    ending_reason = models.CharField(max_length=500, blank=True)
    ending_reviewed_by = models.CharField(max_length=80, blank=True)
    ending_reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'cms_event_lifecycle'


class PageLocaleRelease(TimeStampedModel):
    page = models.ForeignKey(SitePage, on_delete=models.CASCADE, related_name='locale_releases')
    locale = models.CharField(max_length=16, default='ar')
    payload = models.JSONField(default=dict)
    source_revision = models.CharField(max_length=64)
    reviewer_id = models.CharField(max_length=80)
    status = models.CharField(max_length=16, default='published')

    class Meta:
        db_table = 'cms_page_locale_releases'
        constraints = [models.UniqueConstraint(fields=['page','locale'], name='cms_page_locale_unique')]


class CMSWriteAudit(models.Model):
    objects = SEOChangeQuerySet.as_manager()
    object_type = models.CharField(max_length=100, db_index=True)
    object_id = models.CharField(max_length=80, db_index=True)
    actor_id = models.CharField(max_length=100)
    source = models.CharField(max_length=160)
    action = models.CharField(max_length=16)
    changes = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = 'cms_write_audit'
        ordering = ['-created_at','-pk']

    def save(self,*args,**kwargs):
        if not self._state.adding: raise ValueError('Write audit cannot be modified.')
        return super().save(*args,**kwargs)

    def delete(self,*args,**kwargs):
        raise ValueError('Write audit cannot be deleted through the application.')


class PublicationDeliveryCheck(TimeStampedModel):
    revision = models.OneToOneField(EditorialRevision, on_delete=models.CASCADE, related_name='delivery_check')
    expected_revision = models.CharField(max_length=64)
    state = models.CharField(max_length=24, default='pending', db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    due_at = models.DateTimeField(db_index=True)
    lease_until = models.DateTimeField(null=True, blank=True)
    auto_restore = models.BooleanField(default=True)
    result = models.JSONField(default=dict)

    class Meta:
        db_table = 'cms_publication_delivery_checks'
        ordering = ['-created_at']


class SearchConsoleSnapshot(TimeStampedModel):
    page = models.ForeignKey(SitePage, on_delete=models.CASCADE, related_name='search_console_snapshots')
    locale = models.CharField(max_length=8, default='en')
    url = models.URLField(max_length=2048)
    start_date = models.DateField(null=True)
    end_date = models.DateField(null=True)
    performance = models.JSONField(default=dict)
    inspection = models.JSONField(default=dict)
    performance_checked_at = models.DateTimeField(null=True)
    inspection_checked_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=250, blank=True)
    refresh_state = models.CharField(max_length=16, default='idle', db_index=True)
    requested_by = models.CharField(max_length=80, blank=True)

    class Meta:
        db_table = 'cms_search_console_snapshots'
        constraints = [models.UniqueConstraint(fields=['page','locale'],name='cms_gsc_page_locale')]


class EditorialContentState(models.Model):
    """Substantive edits are separate from save times and inventory refreshes."""
    object_type = models.CharField(max_length=80)
    object_id = models.CharField(max_length=80)
    modified_at = models.DateTimeField(null=True)
    discovery_modified_at = models.DateTimeField(null=True)
    class Meta:
        db_table = 'cms_editorial_content_state'
        constraints = [models.UniqueConstraint(fields=['object_type','object_id'],name='cms_content_state_unique')]


class EditorialLink(models.Model):
    source = models.ForeignKey(SitePage,on_delete=models.CASCADE,related_name='outgoing_editorial_links')
    target = models.ForeignKey(SitePage,on_delete=models.SET_NULL,null=True,related_name='incoming_editorial_links')
    href = models.CharField(max_length=2048)
    href_hash = models.CharField(max_length=64)
    state = models.CharField(max_length=24)
    checked_at = models.DateTimeField()
    class Meta:
        db_table='cms_editorial_links'
        constraints=[models.UniqueConstraint(fields=['source','href_hash'],name='cms_editorial_link_unique')]

class EditorialLinkScan(models.Model):
    page = models.OneToOneField(SitePage,on_delete=models.CASCADE,related_name='editorial_link_scan')
    checked_at = models.DateTimeField()
    class Meta:
        db_table='cms_editorial_link_scans'


class CompetitionEdition(TimeStampedModel):
    """Stable editions; a new season creates a new row, never rewrites history."""
    tournament_id = models.CharField(max_length=64, db_index=True)
    key = models.SlugField(max_length=80)
    name = models.CharField(max_length=160)
    name_ar = models.CharField(max_length=160)
    stage = models.CharField(max_length=120, blank=True)
    stage_ar = models.CharField(max_length=120, blank=True)
    starts_on = models.DateField()
    ends_on = models.DateField()
    status = models.CharField(max_length=16, default='draft', choices=[('draft','Draft'),('current','Current'),('archived','Archived')])
    actor_id = models.CharField(max_length=80)

    class Meta:
        db_table = 'cms_competition_editions'
        constraints = [models.UniqueConstraint(fields=['tournament_id','key'], name='cms_edition_competition_key')]
        ordering = ['-starts_on','-pk']


class EditionEvent(TimeStampedModel):
    # Catalogue IDs are legacy strings with differing DB collations. Validate at
    # the service boundary rather than adding a cross-charset foreign key.
    event_id = models.CharField(max_length=64, unique=True)
    edition = models.ForeignKey(CompetitionEdition, on_delete=models.PROTECT, related_name='event_memberships')

    class Meta:
        db_table = 'cms_edition_events'


class PageEdition(TimeStampedModel):
    page = models.OneToOneField(SitePage, on_delete=models.CASCADE, related_name='edition_binding')
    edition = models.ForeignKey(CompetitionEdition, on_delete=models.PROTECT, related_name='page_bindings')
    reviewed_by = models.CharField(max_length=80)
    reviewed_at = models.DateTimeField()

    class Meta:
        db_table = 'cms_page_editions'


class EditorialBulkJob(TimeStampedModel):
    """A frozen publication set, processed outside HTTP with per-page transactions."""
    actor_id = models.CharField(max_length=80)
    reason = models.CharField(max_length=500)
    state = models.CharField(max_length=24, default='queued', db_index=True)
    operation = models.CharField(max_length=16, default='publish')
    revision_ids = models.JSONField(default=list)
    completed_ids = models.JSONField(default=list)
    accept_warnings = models.BooleanField(default=False)
    error = models.CharField(max_length=500, blank=True)
    plan = models.JSONField(default=dict)
    request_key = models.CharField(max_length=64, null=True, blank=True, unique=True)

    @property
    def total(self):
        return len(self.plan.get('targets', [])) if self.operation == 'seo' else len(self.revision_ids)

    @property
    def progress_percent(self):
        return min(100, int(len(self.completed_ids) * 100 / self.total)) if self.total else 0

    class Meta:
        db_table = 'cms_editorial_bulk_jobs'
        ordering = ['-created_at', '-pk']


class CMSWorkerRun(models.Model):
    name = models.CharField(max_length=80, primary_key=True)
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    state = models.CharField(max_length=16, default='idle')
    cursor = models.CharField(max_length=100, blank=True)
    result = models.JSONField(default=dict)
    lease_token = models.CharField(max_length=32, blank=True)
    lease_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'cms_worker_runs'


class EditorialContributor(TimeStampedModel):
    name = models.CharField(max_length=160)
    bio_en = models.TextField(blank=True)
    bio_ar = models.TextField(blank=True)
    profile_url = models.URLField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'cms_editorial_contributors'
        ordering = ['name', 'pk']

    def __str__(self):
        return self.name


class TrustContentBlock(TimeStampedModel):
    key = models.SlugField(max_length=100, unique=True)
    kind = models.CharField(max_length=24, choices=[(key, key.title()) for key in
        ('guarantee', 'delivery', 'fees', 'legal', 'disclosure', 'policy', 'corrections')])
    draft_en = models.TextField(blank=True)
    draft_ar = models.TextField(blank=True)
    approved = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=0)
    approved_by = models.CharField(max_length=80, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'cms_trust_content_blocks'
        ordering = ['key']

    def __str__(self):
        return self.key


class TranslationGlossary(TimeStampedModel):
    locale = models.CharField(max_length=16, primary_key=True)
    terms = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=0)
    reviewer_id = models.CharField(max_length=80, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'cms_translation_glossaries'


class SEOEvidenceReport(TimeStampedModel):
    """Immutable external report snapshots, scoped to this storefront."""
    kind = models.CharField(max_length=24, db_index=True)
    source = models.CharField(max_length=200)
    start_date = models.DateField()
    end_date = models.DateField()
    rows = models.JSONField(default=list)
    actor_id = models.CharField(max_length=80)

    class Meta:
        ordering = ['-created_at', '-pk']
        db_table = 'cms_seo_evidence_reports'


class IndexNowSubmission(TimeStampedModel):
    urls = models.JSONField(default=list)
    actor_id = models.CharField(max_length=80)
    state = models.CharField(max_length=24, default='queued', db_index=True)
    result = models.CharField(max_length=250, blank=True)
    processed_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ['-created_at']
        db_table = 'cms_indexnow_submissions'


class EventDefaultImage(TimeStampedModel):
    """Fallback card photo for football or music events that have no image of their own."""

    key = models.CharField(max_length=32, unique=True)
    label = models.CharField(max_length=80, blank=True, default='')
    image_url = models.CharField(max_length=1024, blank=True, default='')

    class Meta:
        db_table = 'cms_event_default_images'
        ordering = ['key']

    def __str__(self):
        return self.label or self.key


class MetaImportBatch(TimeStampedModel):
    job_options = models.JSONField(default=dict)
    category = models.CharField(max_length=40)
    filename = models.CharField(max_length=255)
    actor_id = models.CharField(max_length=80)
    workbook = models.BinaryField()
    status = models.CharField(max_length=24, default='uploaded')
    error = models.TextField(blank=True)
    row_count = models.PositiveIntegerField(default=0)
    preview = models.JSONField(default=list)
    revision_ids = models.JSONField(default=list)

    class Meta:
        ordering = ['-created_at', '-pk']


class UrlRedirect(models.Model):
    """Storefront URL redirects managed in SEO > URL redirects (the legacy `url_redirects` table, kept as-is)."""
    id = models.AutoField(primary_key=True)
    source_url = models.TextField()
    target_url = models.TextField(blank=True)
    status_code = models.IntegerField(default=301)
    status = models.BooleanField(default=True)
    sitemap_status = models.BooleanField(default=True)
    add_by = models.IntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        db_table = 'url_redirects'
        ordering = ['-id']

    def __str__(self):
        return f'{self.source_url} -> {self.target_url}'
