from django.db.models import Q
from django import forms
from django.utils import formats, timezone
from django.utils.text import slugify

import uuid

from api.models import Category, City, Country, Event, Performer, Tournament, User, Venue
from dashboard.cms.image_upload import ImageUploadFormMixin


def _unique_catalog_slug(model, name: str, pk) -> str:
    base = slugify(name)[:110] or 'item'
    slug = base
    number = 2
    while model.objects.filter(slug=slug).exclude(pk=pk).exists():
        suffix = f'-{number}'
        slug = f'{base[: 120 - len(suffix)]}{suffix}'
        number += 1
    return slug


class LoginForm(forms.Form):
    email = forms.EmailField()
    password = forms.CharField(widget=forms.PasswordInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'input'
        self.fields['email'].label = 'Email Address'
        self.fields['email'].widget.attrs.update(autocomplete='email', placeholder='Enter your email')
        self.fields['password'].widget.attrs.update(autocomplete='current-password', placeholder='Enter your password')


class CategoryForm(ImageUploadFormMixin, forms.ModelForm):
    cms_image_upload_fields = ('bg_image',)

    class Meta:
        model = Category
        fields = ('name', 'parent', 'encrypted_id', 'external_id', 'source_numeric_id', 'bg_image')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['parent'].queryset = Category.objects.filter(parent__isnull=True)
        self.fields['parent'].required = False
        if 'bg_image' in self.fields:
            self.fields['bg_image'].label = 'Card background image'
            self.fields['bg_image'].help_text = (
                'Full-width card/hero background. Shown in CMS navigation, category cards, and catalog APIs.'
            )
            self.fields['bg_image'].required = False
        for field in self.fields.values():
            field.widget.attrs['class'] = 'input'


class TournamentForm(ImageUploadFormMixin, forms.ModelForm):
    accent_color_picker = forms.CharField(required=False, label='Choose accent color', widget=forms.TextInput(attrs={'type': 'color'}))

    cms_image_upload_fields = ('tournament_image', 'bg_image')

    class Meta:
        model = Tournament
        fields = (
            'tournament_name',
            'category',
            'tournament_image',
            'bg_image',
            'storefront_href',
            'accent_color',
            'total_match',
            'category_name',
            'parent_category_name',
            'checkout_attendees',
        )
        labels = {'checkout_attendees': 'Ask for attendee details at checkout'}
        help_texts = {'checkout_attendees': ''}
        widgets = {
            'tournament_image': forms.URLInput(attrs={'placeholder': 'https://…'}),
            'bg_image': forms.URLInput(attrs={'placeholder': 'https://…'}),
            # Drawn as a switch (tournament-catalog-editor.css .tc-toggle).
            'checkout_attendees': forms.CheckboxInput(attrs={'class': 'tc-switch', 'role': 'switch'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['accent_color'].required = False
        self.fields['accent_color_picker'].initial = self.instance.accent_color or '#08111f'
        self.fields['accent_color'].widget.attrs.update(placeholder='#37003C', pattern='#[0-9a-fA-F]{6}', maxlength=7, spellcheck='false')
        self.fields['category'].queryset = Category.objects.filter(parent__isnull=False)
        for name in self.cms_image_upload_fields:
            if name in self.fields:
                self.fields[name].help_text = (
                    'Paste a URL or use Upload below. Uploads are stored in S3 and saved as a media library record.'
                )
        if 'bg_image' in self.fields:
            self.fields['bg_image'].label = 'Card background image'
            self.fields['bg_image'].help_text = (
                'Wide background photo on competition/tournament cards. Logo stays in tournament image.'
            )
        if 'storefront_href' in self.fields:
            from cms.pages.entity_storefront_href import normalize_storefront_href

            self.fields['storefront_href'].label = 'Storefront URL path'
            self.fields['storefront_href'].help_text = (
                'Canonical link used on competition cards and navigation. The storefront adds /en; '
                'enter /premier-league-tickets here.'
            )
            self.fields['storefront_href'].widget.attrs.setdefault('placeholder', '/premier-league-tickets')
            self.initial['storefront_href'] = normalize_storefront_href(self.instance.storefront_href)
        for field in self.fields.values():
            if 'class' not in field.widget.attrs:
                field.widget.attrs['class'] = 'input'

    def clean_accent_color(self):
        return (self.cleaned_data['accent_color'] or self.instance.accent_color or '#172B4D').upper()

    def clean_storefront_href(self):
        from cms.pages.entity_storefront_href import normalize_storefront_href

        return normalize_storefront_href(self.cleaned_data.get('storefront_href', ''))


def _new_custom_event_id() -> str:
    return f'custom-{uuid.uuid4().hex[:12]}'


def apply_event_denormalized_fields(event: Event) -> None:
    """Copy FK labels onto event row for API/list display."""
    if event.tournament_id and event.tournament:
        event.tournament_name = event.tournament.tournament_name or event.tournament_name
        event.tournament_id_external = event.tournament.tournament_id
        if not event.parent_category_name:
            event.parent_category_name = event.tournament.parent_category_name or ''
        if not event.category_name:
            event.category_name = event.tournament.category_name or ''
    if event.category_id and event.category:
        event.category_name = event.category.name or event.category_name
        if event.category.parent_id and event.category.parent:
            event.parent_category_name = event.category.parent.name or event.parent_category_name
    if event.venue_id and event.venue:
        event.stadium_name = event.venue.name or event.stadium_name
        event.stadium_id = event.venue.venue_id
        event.city_name = event.venue.city_name or event.city_name
        event.country_name = event.venue.country_name or event.country_name

class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = (
            'event_id', 'external_numeric_id', 'is_olympic_session', 'session_label',
            'match_name',
            'match_date',
            'match_time',
            'event_type',
            'tournament',
            'venue',
            'category',
            'team_name_a',
            'team_name_b',
            'tournament_name',
            'stadium_name',
            'city_name',
            'country_name',
            'parent_category_name',
            'category_name',
            'price_start_from',
            'price_with_symbol',
            'currency',
        )
        widgets = {
            'match_date': forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['event_id'].required = False
        self.fields['event_id'].help_text = 'Leave blank to auto-generate a custom ID.'
        self.fields['tournament'].queryset = Tournament.objects.all().order_by('tournament_name')
        self.fields['tournament'].required = False
        self.fields['venue'].queryset = Venue.objects.all().order_by('name')
        self.fields['venue'].required = False
        self.fields['category'].queryset = Category.objects.all().order_by('name')
        self.fields['category'].required = False
        self.fields['match_name'].required = True
        for field in self.fields.values():
            if 'class' not in field.widget.attrs:
                field.widget.attrs['class'] = 'input'

    def clean_event_id(self):
        value = (self.cleaned_data.get('event_id') or '').strip()
        if not value:
            return ''
        if Event.objects.filter(event_id=value).exists() and (
            not self.instance.pk or self.instance.event_id != value
        ):
            raise forms.ValidationError('An event with this ID already exists.')
        return value

    def save(self, commit=True):
        event = super().save(commit=False)
        if not (event.event_id or '').strip():
            event.event_id = _new_custom_event_id()
        apply_event_denormalized_fields(event)
        if not self.instance.pk:
            event.catalog_locked = True
        if commit:
            event.save()
        return event


class NullBooleanRadio(forms.RadioSelect):
    """Yes / no / unset as three radio options ('true' / 'false' / 'unknown', as NullBooleanSelect)."""

    def format_value(self, value):
        return [{True: 'true', False: 'false', 'true': 'true', 'false': 'false',
                 'True': 'true', 'False': 'false'}.get(value, 'unknown')]


class EventCatalogEditForm(ImageUploadFormMixin, forms.ModelForm):
    """Catalog fields shown on cards/search/API — edits are protected from sync."""

    cms_image_upload_fields = ('team_image_a', 'team_image_b', 'stadium_image', 'bg_image')

    class Meta:
        model = Event
        fields = (
            'match_name',
            'match_date',
            'match_time',
            'event_date_formatted',
            'team_name_a',
            'team_name_b',
            'team_image_a',
            'team_image_b',
            'stadium_name',
            'stadium_image',
            'bg_image',
            'city_name',
            'country_name',
            'tournament_name',
            'parent_category_name',
            'category_name',
            'price_start_from',
            'price_with_symbol',
            'currency',
            'catalog_locked',
            'checkout_attendees',
        )
        widgets = {
            'match_date': forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
            'team_image_a': forms.URLInput(attrs={'placeholder': 'https://…'}),
            'team_image_b': forms.URLInput(attrs={'placeholder': 'https://…'}),
            'stadium_image': forms.URLInput(attrs={'placeholder': 'https://…'}),
            'bg_image': forms.URLInput(attrs={'placeholder': 'https://…'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'checkout_attendees' in self.fields:
            tournament = self.instance.tournament if self.instance.pk and self.instance.tournament_id else None
            inherited = 'on' if tournament and tournament.checkout_attendees else 'off'
            self.fields['checkout_attendees'] = forms.NullBooleanField(
                required=False,
                label='Attendee details at checkout',
                widget=NullBooleanRadio(choices=(
                    ('unknown', f'As the tournament ({inherited})'),
                    ('true', 'Always ask'),
                    ('false', 'Never ask'),
                )),
                help_text='When asked, buyers fill in the details SeatsBrokers lists (e.g. date of birth) before paying.',
            )
        for name in self.cms_image_upload_fields:
            if name in self.fields:
                self.fields[name].help_text = (
                    'Paste a URL or use Upload below. Uploads are stored in S3 and saved as a media library record.'
                )
        self.fields['event_date_formatted'].label = 'Date label (site display)'
        self.fields['event_date_formatted'].help_text = (
            'Shown on event cards and search. Leave blank when changing match date to auto-fill.'
        )
        if 'bg_image' in self.fields:
            self.fields['bg_image'].label = 'Card background image'
            self.fields['bg_image'].help_text = (
                'Background on event cards site-wide. Foreground image stays stadium/team image_url on CMS cards.'
            )
        self.fields['catalog_locked'].label = 'Lock from sync'
        self.fields['catalog_locked'].help_text = (
            'When enabled, SeatsBrokers sync will not overwrite this event. '
            'Turned on automatically when you save catalog changes.'
        )
        for field in self.fields.values():
            if 'class' not in field.widget.attrs:
                field.widget.attrs['class'] = 'input'

    def save(self, commit=True):
        event = super().save(commit=False)
        # Catalog fields the sync would overwrite (the attendee switch isn't synced: no lock needed).
        editable = [name for name in self.Meta.fields if name not in ('catalog_locked', 'checkout_attendees')]
        if any(name in self.changed_data for name in editable):
            event.catalog_locked = True
        for upload_key in (
            'team_image_a_upload',
            'team_image_b_upload',
            'stadium_image_upload',
            'bg_image_upload',
        ):
            if self.files.get(upload_key):
                event.catalog_locked = True
                break
        apply_event_denormalized_fields(event)
        if 'match_date' in self.changed_data and 'event_date_formatted' not in self.changed_data:
            if event.match_date:
                dt = event.match_date
                if timezone.is_aware(dt):
                    dt = timezone.localtime(dt)
                event.event_date_formatted = formats.date_format(dt, 'SHORT_DATETIME_FORMAT')
        if commit:
            event.save()
        return event


class _CatalogImageForm(ImageUploadFormMixin, forms.ModelForm):
    """URL field plus file upload. The file is stored in S3 and a media row is created."""

    cms_image_upload_fields = ('image',)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'input')
        if 'image' in self.fields:
            self.fields['image'].help_text = (
                'Paste a URL, or upload a file. Uploads are saved to S3 and a media record is created.'
            )
            self.fields['image'].required = False

    def save(self, commit=True):
        obj = super().save(commit=False)
        if self.files.get('image_upload') or 'image' in self.changed_data:
            obj.image_locked = True
        if commit:
            obj.save()
        return obj


class VenueForm(_CatalogImageForm):
    cms_image_upload_fields = ('image', 'bg_image')

    class Meta:
        model = Venue
        fields = ('name', 'image', 'bg_image', 'address', 'city_name', 'country_name', 'country_code', 'postal_code', 'timezone', 'latitude', 'longitude', 'capacity', 'image_locked')
        widgets = {'address': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Street, building, postcode…'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'bg_image' in self.fields:
            self.fields['bg_image'].label = 'Card background image'
            self.fields['bg_image'].help_text = (
                'Wide background on venue cards in CMS. Upload a file or paste a URL. '
                'The image field stays the venue photo/logo.'
            )
            self.fields['bg_image'].required = False
            self.fields['bg_image'].widget.attrs.setdefault('placeholder', 'https://…')
        self.fields['image_locked'].label = 'Lock image (ignore sync)'
        self.fields['image_locked'].help_text = (
            'When enabled, SeatsBrokers sync will not overwrite the image. Set automatically when you upload.'
        )


class CityForm(_CatalogImageForm):
    class Meta:
        model = City
        fields = ('name', 'slug', 'subtitle', 'body', 'image', 'is_published', 'sort_order', 'image_locked')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['slug'].required = False
        self.fields['image_locked'].label = 'Lock image'

    def save(self, commit=True):
        city = super().save(commit=False)
        if not (city.slug or '').strip():
            city.slug = _unique_catalog_slug(City, city.name, city.pk)
        if commit:
            city.save()
        return city


class CountryForm(_CatalogImageForm):
    class Meta:
        model = Country
        fields = ('name', 'slug', 'body', 'image', 'is_published', 'sort_order', 'image_locked')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['slug'].required = False
        self.fields['image_locked'].label = 'Lock image'

    def save(self, commit=True):
        country = super().save(commit=False)
        if not (country.slug or '').strip():
            country.slug = _unique_catalog_slug(Country, country.name, country.pk)
        if commit:
            country.save()
        return country


class PerformerForm(_CatalogImageForm):
    show_in_sitemap = forms.BooleanField(required=False, label='Show in sitemap',
        help_text='Publishes the linked performer page and enables search indexing and sitemap inclusion. Save to apply.')
    cms_image_upload_fields = ('image', 'bg_image')

    class Meta:
        model = Performer
        fields = ('name', 'image', 'bg_image', 'storefront_href', 'schema_type', 'categories', 'name_locked', 'image_locked')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from cms.models import SitePage
        from cms.seo import page_config
        self.sitemap_pages = list(SitePage.objects.filter(
            Q(extra__catalog_id=str(self.instance.pk)) | Q(extra__entity_id=str(self.instance.pk)),
            extra__entity_kind__in=['artist', 'team'])) if self.instance.pk else []
        self.fields['show_in_sitemap'].initial = any(page.is_published and page_config(page)['include_in_sitemap']
            and page_config(page)['index'] for page in self.sitemap_pages)
        if 'bg_image' in self.fields:
            self.fields['bg_image'].label = 'Card background image'
            self.fields['bg_image'].help_text = (
                'Wide background on team/club cards in CMS. Logo stays in the image field.'
            )
        if 'storefront_href' in self.fields:
            self.fields['storefront_href'].label = 'Storefront URL path'
            self.fields['storefront_href'].help_text = (
                'Canonical link for this team everywhere in CMS APIs, e.g. /arsenal'
            )
            self.fields['storefront_href'].widget.attrs.setdefault('placeholder', '/team-slug')
        self.fields['name_locked'].label = 'Lock name (ignore sync)'
        self.fields['image_locked'].label = 'Lock image (ignore sync)'
        self.fields['name_locked'].help_text = (
            'When enabled, SeatsBrokers sync will not overwrite the display name.'
        )
        self.fields['image_locked'].help_text = (
            'When enabled, SeatsBrokers sync will not overwrite the image URL.'
        )

    def save(self, commit=True):
        performer = super().save(commit=False)
        if 'name' in self.changed_data:
            performer.name_locked = True
        if commit:
            # A sitemap/category-only edit must not trigger catalogue metadata regeneration.
            if performer._state.adding or any(field not in ('show_in_sitemap', 'categories') for field in self.changed_data):
                performer.save()
            self._save_m2m()
            if 'show_in_sitemap' in self.changed_data:
                from cms.pages.factory import ensure_artist_entity_page, ensure_team_entity_page
                from cms.pages.catalogs.music import _performer_slug
                enabled = self.cleaned_data['show_in_sitemap']
                pages = self.sitemap_pages
                if enabled and not pages:
                    factory = ensure_team_entity_page if performer.schema_type == 'sports_team' else ensure_artist_entity_page
                    pages = [factory(performer.pk, performer.name, slug=_performer_slug(performer), image_url=performer.image or '')]
                for page in pages:
                    extra = dict(page.extra or {})
                    seo = dict(extra.get('seo') or {})
                    seo['include_in_sitemap'] = enabled
                    if enabled:
                        seo['index'] = True
                        page.is_published = True
                    extra['seo'] = seo
                    page.extra = extra
                    page.save(update_fields=['extra', 'is_published', 'updated_at'])
        return performer


class StorefrontUserForm(forms.ModelForm):
    """Frontend customers (signup / login API)."""

    password = forms.CharField(required=False, widget=forms.PasswordInput)

    class Meta:
        model = User
        fields = ('email', 'name', 'is_active', 'password')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['password'].required = False
        if self.instance.pk:
            self.fields['password'].initial = ''
        for field in self.fields.values():
            field.widget.attrs['class'] = 'input'

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.ROLE_USER
        raw = self.cleaned_data.get('password')
        if raw:
            user.set_password(raw)
        if commit:
            user.save()
        return user


class BackendUserForm(forms.ModelForm):
    """Dashboard staff with role-scoped access."""

    password = forms.CharField(required=False, widget=forms.PasswordInput)

    class Meta:
        model = User
        fields = ('email', 'name', 'role', 'is_active', 'password')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['role'].choices = [
            (User.ROLE_ADMIN, 'Admin'),
            (User.ROLE_MARKETING, 'Marketing'),
            (User.ROLE_SUPPORT, 'Customer Support'),
        ]
        self.fields['password'].required = not self.instance.pk
        if self.instance.pk:
            self.fields['password'].required = False
            self.fields['password'].initial = ''
        for field in self.fields.values():
            field.widget.attrs['class'] = 'input'

    def clean_role(self):
        role = self.cleaned_data.get('role')
        if role not in User.BACKEND_ROLES:
            raise forms.ValidationError('Choose Admin, Marketing or Customer Support.')
        return role

    def clean_password(self):
        raw = self.cleaned_data.get('password') or ''
        if not self.instance.pk and not raw.strip():
            raise forms.ValidationError('Password is required for new backend users.')
        return raw

    def save(self, commit=True):
        user = super().save(commit=False)
        raw = self.cleaned_data.get('password')
        if raw:
            user.set_password(raw)
        if commit:
            user.save()
        return user

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get('role')
        is_active = cleaned.get('is_active')
        editor = getattr(self, 'editor', None)
        instance = self.instance
        if editor and instance.pk and editor.pk == instance.pk:
            if role != User.ROLE_ADMIN:
                raise forms.ValidationError('You cannot change your own admin role.')
            if is_active is False:
                raise forms.ValidationError('You cannot deactivate your own account.')
        if instance.pk and role != User.ROLE_ADMIN and instance.role == User.ROLE_ADMIN:
            other_admins = User.objects.filter(role=User.ROLE_ADMIN, is_active=True).exclude(pk=instance.pk)
            if not other_admins.exists():
                raise forms.ValidationError('At least one active admin account is required.')
        return cleaned


# Backwards-compatible alias for imports
AdminUserForm = StorefrontUserForm
