from __future__ import annotations

import json

from django import forms
from urllib.parse import urlsplit

from cms.models import NavItem, NavMenu, PageSection, SectionItem, SiteLocale, SitePage
from cms.ordering import next_sort_order
from cms.slugs import unique_slug
from dashboard.cms.image_upload import ImageUploadFormMixin
from dashboard.cms.table_input import TableHTMLMixin
from dashboard.cms.preserve import (
    preserve_nav_item_extra,
    preserve_nav_menu_extra,
    preserve_section_extra,
    preserve_section_item_extra,
    preserve_site_page_extra,
)


def catalog_section_role_key(
    section_key: str,
    page: SitePage | None,
    section: PageSection | None = None,
) -> str:
    """Machine role for catalog-backed sections (team pages may use a custom API key)."""
    if page and page.page_type == SitePage.TYPE_ENTITY_DETAIL and section:
        extra = page.extra or {}
        if extra.get('entity_kind') == 'team':
            from cms.pages.catalogs.team_entity import team_section_template_key

            return team_section_template_key(section)
        if extra.get('entity_kind') == 'tournament':
            from cms.pages.catalogs.tournament_entity import tournament_section_template_key

            return tournament_section_template_key(section)
    return section_key


def section_is_hero_role(
    section_key: str,
    page: SitePage | None,
    section: PageSection | None = None,
) -> bool:
    return catalog_section_role_key(section_key, page, section) == 'hero'


def section_offers_catalog_list_controls(
    section_key: str,
    page: SitePage | None,
    section: PageSection | None = None,
) -> bool:
    from cms.pages.catalogs.category_hub import TOURNAMENTS_SECTION_KEY
    from cms.pages.catalogs.entity import ENTITY_DETAIL_CATALOG_SECTION_KEYS
    from cms.pages.catalogs.football import FOOTBALL_CATALOG_SECTION_KEYS
    from cms.pages.catalogs.homepage import CATALOG_ITEM_SECTION_KEYS
    from cms.pages.catalogs.sports import SPORTS_CATALOG_SECTION_KEYS
    from cms.pages.catalogs.music import MUSIC_CATALOG_SECTION_KEYS
    from cms.pages.catalogs.more_tickets import MORE_CATALOG_SECTION_KEYS
    from cms.pages.catalogs.team_entity import TEAM_ENTITY_SECTION_KEYS
    from cms.pages.catalogs.tournament_entity import TOURNAMENT_ENTITY_SECTION_KEYS

    if page and page.page_type == SitePage.TYPE_CATEGORY_HUB:
        nav_slug = (page.extra or {}).get('catalog_nav_slug') or page.slug
        if nav_slug == 'sports-tickets':
            return section_key in SPORTS_CATALOG_SECTION_KEYS
        if nav_slug == 'music-show-tickets':
            return section_key in MUSIC_CATALOG_SECTION_KEYS
        if nav_slug == 'more-tickets':
            return section_key in MORE_CATALOG_SECTION_KEYS
        return section_key in FOOTBALL_CATALOG_SECTION_KEYS or section_key == TOURNAMENTS_SECTION_KEY
    if page and page.page_type == SitePage.TYPE_DIRECTORY:
        return section_key in ('entity-grid', 'featured-fixtures', 'teams', 'stats', 'tournaments') or (
            section_key in FOOTBALL_CATALOG_SECTION_KEYS
        )
    if page and page.page_type == SitePage.TYPE_ENTITY_DETAIL:
        extra = page.extra or {}
        if extra.get('entity_kind') == 'team':
            return section_key in TEAM_ENTITY_SECTION_KEYS
        if extra.get('entity_kind') == 'tournament':
            return section_key in TOURNAMENT_ENTITY_SECTION_KEYS
        if extra.get('entity_kind') == 'event':
            from cms.pages.catalogs.event_fixture import EVENT_FIXTURE_SECTION_LIMITS

            return section_key in EVENT_FIXTURE_SECTION_LIMITS or section_key in ENTITY_DETAIL_CATALOG_SECTION_KEYS
        return section_key in ENTITY_DETAIL_CATALOG_SECTION_KEYS

    return section_key in CATALOG_ITEM_SECTION_KEYS


def page_uses_section_manager(page: SitePage | None) -> bool:
    if not page:
        return False
    return page.page_type in (
        SitePage.TYPE_HOMEPAGE,
        SitePage.TYPE_CATEGORY_HUB,
        SitePage.TYPE_DIRECTORY,
        SitePage.TYPE_ENTITY_DETAIL,
        SitePage.TYPE_REQUEST_TICKET,
    )


I18N_EXTRA_HELP = (
    'Optional JSON. Arabic (or other) copy lives under i18n, e.g. '
    '{"i18n": {"ar": {"label": "…", "utility_tagline": "…"}}}. '
    'No translations are hardcoded in Python — only what you store here is returned for ?lang=ar.'
)


def _style(form: forms.BaseForm) -> None:
    for name, field in form.fields.items():
        if isinstance(field.widget, forms.CheckboxInput):
            continue
        if isinstance(field.widget, forms.Textarea):
            field.widget.attrs['class'] = 'input'
            field.widget.attrs.setdefault('rows', 4)
        else:
            field.widget.attrs['class'] = 'input'


class JSONExtraMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        page = getattr(self, 'instance', None)
        self._original_cms_slug = page.slug if isinstance(page, SitePage) and page.pk else None
        if isinstance(page, PageSection) and page.key == 'hero':
            extra = page.extra or {}
            self.fields['hero_badges'] = forms.JSONField(required=False, label='Hero badges',
                initial=extra.get('trust_badges'), widget=forms.Textarea(attrs={'rows': 3}),
                help_text='Array of badge text. [] hides badges; blank uses the shared defaults.')
            self.fields['hero_cards'] = forms.JSONField(required=False, label='Hero info cards',
                initial=extra.get('info_cards'), widget=forms.Textarea(attrs={'rows': 5}),
                help_text='Array of {"source":"capacity","label":"Capacity"}. Sources: capacity, home_club, upcoming_events, next_event, venues, cities, tickets_from, season. Values always come from CMS venue facts or the catalogue; [] hides cards.')
        if isinstance(page, SitePage):
            design = (page.extra or {}).get('storefront_design', {})
            design = design if isinstance(design, dict) else {}
            for key, label in (
                ('hero_base', 'Hero background'), ('hero_accent', 'Hero accent'),
                ('hero_text', 'Hero text'), ('ink', 'Heading color'),
                ('body', 'Body text color'), ('green', 'Link and highlight color'),
                ('surface', 'Card background'), ('line', 'Border color'),
                ('request_button', 'Request ticket button color'),
                ('utility_background', 'Utility bar background'), ('utility_text', 'Utility bar text'),
                ('page_background', 'Page background'),
            ):
                self.fields['design_' + key] = forms.RegexField(
                    regex=r'^#[0-9a-fA-F]{6}$', required=False,
                    label=label, initial=design.get(key, ''),
                    widget=forms.TextInput(attrs={'placeholder': '#08111f'}),
                    help_text='Six-digit hex color. Leave blank to use the page theme.')
            for key, label, low, high in (('hero_heading_size', 'Hero heading size (px)', 24, 96),
                                           ('section_heading_size', 'Section heading size (px)', 20, 64),
                                           ('utility_font_size', 'Utility bar font size (px)', 10, 18)):
                self.fields['design_' + key] = forms.IntegerField(required=False, min_value=low, max_value=high,
                    label=label, initial=design.get(key))
            self.fields['design_editorial_images'] = forms.ChoiceField(required=False,
                label='Editorial photos', choices=[('', 'Reference layout (no decorative photos)'), ('show', 'Show CMS editorial photos')],
                initial=design.get('editorial_images', ''),
                help_text='Applies below fixtures. Club badges, seating maps and catalogue images remain visible.')
            self.fields['design_content_width'] = forms.IntegerField(required=False, min_value=960, max_value=1600,
                label='Content width (px)', initial=design.get('content_width'), help_text='Leave blank for the shared 1280px layout.')
            self.fields['design_section_gap'] = forms.IntegerField(required=False, min_value=24, max_value=120,
                label='Section spacing (px)', initial=design.get('section_gap'))
        if isinstance(page, SitePage) and (page.slug == 'music-show-tickets' or (page.extra or {}).get('entity_kind') == 'music_show_category'):
            self.fields['ui_labels'] = forms.JSONField(required=False, label='UI labels',
                widget=forms.Textarea(attrs={'rows': 14}), initial=(page.extra or {}).get('labels', {}),
                help_text='Editable search, filter, button and empty-state text. Keep the keys; edit the text values. A blank value hides that label.')

    def clean(self):
        cleaned = super().clean()
        if 'ui_labels' in self.fields and 'ui_labels' in self.data:
            labels = cleaned.get('ui_labels') or {}
            if not isinstance(labels, dict) or any(not isinstance(v, str) for v in labels.values()):
                self.add_error('ui_labels', 'Use a JSON object with text values.')
            else:
                cleaned['extra'] = {**(cleaned.get('extra') or {}), 'labels': labels}
        if isinstance(getattr(self, 'instance', None), PageSection) and self.instance.key == 'hero':
            extra = dict(cleaned.get('extra') or {})
            for field, key in (('hero_badges', 'trust_badges'), ('hero_cards', 'info_cards')):
                if field not in self.data or field not in cleaned:
                    continue
                value = cleaned[field]
                if value is None:
                    extra.pop(key, None)
                elif field == 'hero_badges' and isinstance(value, list) and all(isinstance(item, str) for item in value):
                    extra[key] = value
                elif field == 'hero_cards' and isinstance(value, list) and all(isinstance(item, dict) and item.get('source') in ('capacity', 'home_club', 'upcoming_events', 'next_event', 'venues', 'cities', 'tickets_from', 'season') and isinstance(item.get('label', ''), str) for item in value):
                    extra[key] = value
                else:
                    self.add_error(field, 'Use the documented JSON array format.')
            cleaned['extra'] = extra
        if isinstance(getattr(self, 'instance', None), SitePage):
            extra = dict(cleaned.get('extra') or {})
            design = dict(extra.get('storefront_design') or {})
            for name in self.fields:
                if name.startswith('design_') and name in self.data and name in cleaned:
                    key = name.removeprefix('design_')
                    value = cleaned[name]
                    if value in (None, ''):
                        design.pop(key, None)
                    else:
                        design[key] = value
            if design:
                extra['storefront_design'] = design
            else:
                extra.pop('storefront_design', None)
            cleaned['extra'] = extra
        old = getattr(self, '_original_cms_slug', None)
        new = cleaned.get('slug')
        if old and new and old != new and isinstance(self.instance, SitePage):
            self.instance._admin_old_slug = old
        return cleaned

    def clean_extra(self):
        value = self.cleaned_data.get('extra')
        if value in (None, ''):
            return {}
        if isinstance(value, dict):
            return value
        raise forms.ValidationError('Extra must be a JSON object.')


class SitePageForm(ImageUploadFormMixin, JSONExtraMixin, forms.ModelForm):
    cms_image_upload_fields = ('seo_image_url',)

    extra = forms.JSONField(required=False, widget=forms.Textarea, initial=dict)

    class Meta:
        model = SitePage
        fields = (
            'title',
            'slug',
            'is_published',
            'seo_title',
            'seo_description',
            'seo_image_url',
            'extra',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)
        self.fields['slug'].help_text = 'Used in the public API: /api/cms/pages/<slug>/'
        if self.instance.page_type == SitePage.TYPE_HOMEPAGE:
            self.fields['layout_order_mode'] = forms.ChoiceField(choices=[('reference', 'Reference layout'), ('cms', 'Custom section order')], initial=(self.instance.extra or {}).get('layout_order_mode', 'reference'), label='Section order')
        self.fields['extra'].help_text = I18N_EXTRA_HELP
        if self.instance and self.instance.page_type == SitePage.TYPE_TOPBAR:
            extra = dict(self.instance.extra or {}) if self.instance.pk else {}
            self.fields['logo_url'] = forms.URLField(
                required=False,
                max_length=1024,
                label='Logo URL (light)',
                help_text='Topbar logo for light backgrounds (page extra).',
            )
            self.fields['logo_dark_url'] = forms.URLField(
                required=False,
                max_length=1024,
                label='Logo URL (dark)',
                help_text='Topbar logo for dark backgrounds (page extra).',
            )
            self.fields['logo_url'].initial = extra.get('logo_url', '')
            self.fields['logo_dark_url'].initial = extra.get('logo_dark_url', '')
            self.cms_image_upload_fields = ('seo_image_url', 'logo_url', 'logo_dark_url')
            self._attach_image_upload_fields()

    def clean_slug(self):
        value = self.cleaned_data['slug']
        from cms.pages.performer_pages import is_music_page
        if self.instance.pk and is_music_page(self.instance):
            from cms.catalog.music_hrefs import performer_ticket_slug
            value = performer_ticket_slug(value)
        return unique_slug(SitePage.objects.all(), value, self.instance)

    def save(self, commit=True):
        page = super().save(commit=False)
        if 'layout_order_mode' in self.cleaned_data:
            page.extra = {**(page.extra or {}), 'layout_order_mode': self.cleaned_data['layout_order_mode']}
        if page.page_type == SitePage.TYPE_TOPBAR:
            extra = dict(page.extra or {})
            for key in ('logo_url', 'logo_dark_url'):
                if key not in self.cleaned_data:
                    continue
                value = (self.cleaned_data.get(key) or '').strip()
                if value:
                    extra[key] = value
                else:
                    extra.pop(key, None)
            page.extra = extra
        preserve_site_page_extra(page)
        if commit:
            page.save()
        return page


class CompanySitePageForm(SitePageForm):
    """Keep the fixed public URL and internal page metadata intact."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields.pop('slug', None)
        # Keep the model field available to Django's post-clean construction.
        # Disabled values come from the instance, never from posted JSON.
        self.fields['extra'].disabled = True
        self.fields['extra'].widget = forms.HiddenInput()
        self._attach_image_upload_fields()


class RequestTicketSitePageForm(ImageUploadFormMixin, JSONExtraMixin, forms.ModelForm):
    cms_image_upload_fields = ('seo_image_url',)
    """Page-level copy for /api/cms/request-ticket/ (trust line, submit API, support email)."""

    extra = forms.JSONField(required=False, widget=forms.Textarea, initial=dict)
    trust_badge = forms.CharField(
        required=False,
        max_length=512,
        widget=forms.Textarea(attrs={'rows': 2}),
        label='Trust badge',
    )
    help_email = forms.EmailField(required=False, label='Support email')
    submit_endpoint = forms.CharField(
        required=False,
        max_length=255,
        label='Submit API path',
        help_text='Storefront POST target, e.g. /api/request-ticket/',
    )

    class Meta:
        model = SitePage
        fields = (
            'title',
            'slug',
            'is_published',
            'seo_title',
            'seo_description',
            'seo_image_url',
            'extra',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)
        self.fields['slug'].help_text = 'Public API: /api/cms/request-ticket/ and /api/cms/pages/<slug>/'
        self.fields['extra'].help_text = I18N_EXTRA_HELP + ' Breadcrumbs JSON can live in extra if needed.'
        extra = dict(self.instance.extra or {}) if self.instance and self.instance.pk else {}
        self.fields['trust_badge'].initial = extra.get('trust_badge', '')
        self.fields['help_email'].initial = extra.get('help_email', '')
        self.fields['submit_endpoint'].initial = extra.get('submit_endpoint', '/api/request-ticket/')

    def save(self, commit=True):
        page = super().save(commit=False)
        extra = dict(page.extra or {})
        for field in ('trust_badge', 'help_email', 'submit_endpoint'):
            value = (self.cleaned_data.get(field) or '').strip()
            if value:
                extra[field] = value
            else:
                extra.pop(field, None)
        page.extra = extra
        preserve_site_page_extra(page)
        if commit:
            page.save()
        return page


class SiteLocaleForm(forms.ModelForm):
    class Meta:
        model = SiteLocale
        fields = ('code', 'label', 'direction', 'is_default', 'is_active', 'sort_order')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)
        self.fields['code'].help_text = 'Lowercase locale code (en, ar, …). Drives ?lang= and GET /api/cms/locales/.'


class FooterSitePageForm(ImageUploadFormMixin, JSONExtraMixin, forms.ModelForm):
    """Footer page `extra` fields exposed for the admin (matches /api/cms/footer/)."""

    cms_image_upload_fields = (
        'seo_image_url',
        'parallax_image_url',
        'payment_visa_url',
        'payment_mastercard_url',
        'payment_gpay_url',
    )

    extra = forms.JSONField(required=False, widget=forms.Textarea, initial=dict)
    parallax_image_url = forms.URLField(
        required=False,
        max_length=512,
        label='Parallax image URL',
        help_text='Large background image above the footer (page extra).',
    )
    copyright_name = forms.CharField(
        required=False,
        max_length=128,
        label='Copyright name',
        help_text='Shown after © in the bottom bar.',
    )
    locale_label = forms.CharField(required=False, max_length=64, label='Locale switch label')
    currency_label = forms.CharField(required=False, max_length=64, label='Currency label')
    offices_line = forms.CharField(
        required=False,
        max_length=512,
        widget=forms.Textarea(attrs={'rows': 2}),
        label='Offices line',
        help_text='Line under the link columns (page extra).',
    )
    payment_visa_url = forms.URLField(required=False, max_length=512, label='Visa logo URL')
    payment_mastercard_url = forms.URLField(required=False, max_length=512, label='Mastercard logo URL')
    payment_gpay_url = forms.URLField(required=False, max_length=512, label='Google Pay logo URL')

    class Meta:
        model = SitePage
        fields = (
            'title',
            'slug',
            'is_published',
            'seo_title',
            'seo_description',
            'seo_image_url',
            'extra',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)
        self.fields['slug'].help_text = 'Public API: /api/cms/footer/ and /api/cms/pages/<slug>/'
        self.fields['extra'].help_text = I18N_EXTRA_HELP + ' Payment icons and bottom bar copy are edited above.'

        extra = dict(self.instance.extra or {}) if self.instance and self.instance.pk else {}
        payments = extra.get('payment_assets') or {}
        self.fields['parallax_image_url'].initial = extra.get('parallax_image_url', '')
        self.fields['copyright_name'].initial = extra.get('copyright_name', '')
        self.fields['locale_label'].initial = extra.get('locale_label', '')
        self.fields['currency_label'].initial = extra.get('currency_label', '')
        self.fields['offices_line'].initial = extra.get('offices_line', '')
        self.fields['payment_visa_url'].initial = payments.get('visa', '')
        self.fields['payment_mastercard_url'].initial = payments.get('mastercard', '')
        self.fields['payment_gpay_url'].initial = payments.get('gpay', '')

    def clean_slug(self):
        value = self.cleaned_data['slug']
        from cms.pages.performer_pages import is_music_page
        if self.instance.pk and is_music_page(self.instance):
            from cms.catalog.music_hrefs import performer_ticket_slug
            value = performer_ticket_slug(value)
        return unique_slug(SitePage.objects.all(), value, self.instance)

    def clean(self):
        cleaned = super().clean()
        extra = dict(cleaned.get('extra') or {})
        for key, field in (
            ('parallax_image_url', 'parallax_image_url'),
            ('copyright_name', 'copyright_name'),
            ('locale_label', 'locale_label'),
            ('currency_label', 'currency_label'),
            ('offices_line', 'offices_line'),
        ):
            if field in cleaned:
                value = (cleaned.get(field) or '').strip()
                if value:
                    extra[key] = value
                else:
                    extra.pop(key, None)

        payment_assets: dict[str, str] = dict(extra.get('payment_assets') or {})
        for asset_key, field in (
            ('visa', 'payment_visa_url'),
            ('mastercard', 'payment_mastercard_url'),
            ('gpay', 'payment_gpay_url'),
        ):
            if field not in cleaned:
                continue
            value = (cleaned.get(field) or '').strip()
            if value:
                payment_assets[asset_key] = value
            else:
                payment_assets.pop(asset_key, None)
        if payment_assets:
            extra['payment_assets'] = payment_assets
        else:
            extra.pop('payment_assets', None)

        cleaned['extra'] = extra
        return cleaned

    def save(self, commit=True):
        page = super().save(commit=False)
        preserve_site_page_extra(page)
        if commit:
            page.save()
        return page


class CategoryHubSitePageForm(ImageUploadFormMixin, JSONExtraMixin, forms.ModelForm):
    """Category hub pages (e.g. /football-tickets/) — SEO + breadcrumb trail for API."""

    cms_image_upload_fields = ('seo_image_url',)

    extra = forms.JSONField(required=False, widget=forms.Textarea, initial=dict)
    breadcrumb_home_label = forms.CharField(required=False, max_length=128, label='Breadcrumb: Home label')
    breadcrumb_home_href = forms.CharField(required=False, max_length=512, label='Breadcrumb: Home link')
    breadcrumb_current_label = forms.CharField(
        required=False,
        max_length=128,
        label='Breadcrumb: Current page label',
    )

    class Meta:
        model = SitePage
        fields = (
            'title',
            'slug',
            'is_published',
            'seo_title',
            'seo_description',
            'seo_image_url',
            'extra',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)
        self.fields['slug'].help_text = 'Public URL path segment and API: /api/cms/pages/<slug>/'
        self.fields['seo_title'].help_text = 'Browser tab / SEO title for this landing page.'
        extra = dict(self.instance.extra or {}) if self.instance and self.instance.pk else {}
        crumbs = extra.get('breadcrumbs') if isinstance(extra.get('breadcrumbs'), list) else []
        home = crumbs[0] if len(crumbs) > 0 and isinstance(crumbs[0], dict) else {}
        current = crumbs[-1] if len(crumbs) > 1 and isinstance(crumbs[-1], dict) else {}
        self.fields['breadcrumb_home_label'].initial = home.get('label', 'Home')
        self.fields['breadcrumb_home_href'].initial = home.get('href', '/')
        self.fields['breadcrumb_current_label'].initial = current.get('label', self.instance.title if self.instance else '')

    def clean_slug(self):
        value = self.cleaned_data['slug']
        from cms.pages.performer_pages import is_music_page
        if self.instance.pk and is_music_page(self.instance):
            from cms.catalog.music_hrefs import performer_ticket_slug
            value = performer_ticket_slug(value)
        return unique_slug(SitePage.objects.all(), value, self.instance)

    def clean(self):
        cleaned = super().clean()
        extra = dict(cleaned.get('extra') or {})
        home_label = (cleaned.get('breadcrumb_home_label') or 'Home').strip()
        home_href = (cleaned.get('breadcrumb_home_href') or '/').strip()
        current_label = (cleaned.get('breadcrumb_current_label') or cleaned.get('title') or '').strip()
        slug = cleaned.get('slug') or (self.instance.slug if self.instance else '')
        current_href = f'/{slug}'.strip('/') if slug else '/'
        if current_href != '/':
            current_href = f'/{current_href}'
        extra['breadcrumbs'] = [
            {'label': home_label, 'href': home_href},
            {'label': current_label or 'Page', 'href': current_href},
        ]
        cleaned['extra'] = extra
        return cleaned

    def save(self, commit=True):
        page = super().save(commit=False)
        preserve_site_page_extra(page)
        if commit:
            page.save()
        return page


class EntityDetailSitePageForm(ImageUploadFormMixin, JSONExtraMixin, forms.ModelForm):
    """SEO and breadcrumbs for team / tournament entity CMS pages."""

    cms_image_upload_fields = ('seo_image_url',)

    extra = forms.JSONField(required=False, widget=forms.Textarea, initial=dict)
    storefront_href = forms.CharField(
        required=False,
        label='Storefront URL path',
        help_text='Canonical link used on competition cards and navigation. The storefront adds /en; enter /premier-league-tickets here.',
        widget=forms.TextInput(attrs={'placeholder': '/premier-league-tickets'}),
    )
    breadcrumbs_json = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'rows': 8}),
        label='Breadcrumb trail (JSON)',
        help_text=(
            'Array of {"label": "Football", "href": "/football-tickets"} objects. Event pages and music or sports '
            'competitions build their trail automatically and ignore this list. To change the trail of any event, '
            'tournament or team page, use Content & SEO > Breadcrumbs.'
        ),
    )

    class Meta:
        model = SitePage
        fields = (
            'title',
            'slug',
            'is_published',
            'seo_title',
            'seo_description',
            'seo_image_url',
            'extra',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)
        self.fields['slug'].help_text = 'Changing this slug updates the public CMS identifier and stored links.'
        from cms.pages.performer_pages import is_music_page
        if self.instance.pk and is_music_page(self.instance):
            self.fields['slug'].help_text += ' API: /api/cms/performers/<slug>/'
        self.fields['seo_title'].help_text = 'Browser tab title and SEO.'
        extra = dict(self.instance.extra or {}) if self.instance and self.instance.pk else {}
        href = (extra.get('storefront_href') or '').strip()
        entity_kind = str(extra.get('entity_kind') or '')
        catalog_id = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
        if not href and catalog_id:
            if entity_kind == 'tournament':
                from api.models import Tournament

                row = Tournament.objects.filter(tournament_id=catalog_id).only('storefront_href').first()
                if row and (row.storefront_href or '').strip():
                    href = row.storefront_href.strip()
            elif entity_kind == 'team':
                from api.models import Performer

                row = Performer.objects.filter(performer_id=catalog_id).only('storefront_href').first()
                if row and (row.storefront_href or '').strip():
                    href = row.storefront_href.strip()
        if href:
            from cms.pages.entity_storefront_href import normalize_storefront_href

            self.fields['storefront_href'].initial = normalize_storefront_href(href)
        crumbs = extra.get('breadcrumbs')
        if isinstance(crumbs, list) and crumbs:
            self.fields['breadcrumbs_json'].initial = json.dumps(crumbs, indent=2)
        else:
            self.fields['breadcrumbs_json'].initial = '[]'

    def clean_slug(self):
        value = self.cleaned_data['slug']
        from cms.pages.performer_pages import is_music_page
        if self.instance.pk and is_music_page(self.instance):
            from cms.catalog.music_hrefs import performer_ticket_slug
            value = performer_ticket_slug(value)
        return unique_slug(SitePage.objects.all(), value, self.instance)

    def clean_breadcrumbs_json(self):
        raw = (self.cleaned_data.get('breadcrumbs_json') or '').strip()
        if not raw:
            return []
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise forms.ValidationError(f'Invalid JSON: {exc}')
        if not isinstance(data, list):
            raise forms.ValidationError('Breadcrumbs must be a JSON array.')
        normalized = []
        for index, item in enumerate(data):
            if not isinstance(item, dict):
                raise forms.ValidationError(f'Item {index + 1} must be an object.')
            label = str(item.get('label') or '').strip()
            href = str(item.get('href') or '').strip()
            if not label:
                raise forms.ValidationError(f'Item {index + 1} needs a label.')
            normalized.append({'label': label, 'href': href or '/'})
        return normalized

    def clean(self):
        cleaned = super().clean()
        extra = dict(cleaned.get('extra') or {})
        crumbs = cleaned.get('breadcrumbs_json')
        original = (self.instance.extra or {}).get('breadcrumbs', [])
        extra_crumbs = extra.get('breadcrumbs', [])
        if extra_crumbs != original and crumbs == original:
            # Editing Extra alone must not be undone by the unchanged dedicated field.
            crumbs = extra_crumbs
        elif extra_crumbs != original and crumbs != original and extra_crumbs != crumbs:
            self.add_error('breadcrumbs_json', 'Breadcrumbs differ from Extra. Use the same trail in both fields.')
        if crumbs is not None:
            extra['breadcrumbs'] = crumbs
        href = (cleaned.get('storefront_href') or '').strip()
        if href:
            from cms.pages.entity_storefront_href import normalize_storefront_href

            href = normalize_storefront_href(href)
            extra['storefront_href'] = href
        else:
            extra.pop('storefront_href', None)
        cleaned['extra'] = extra
        return cleaned

    def save(self, commit=True):
        page = super().save(commit=False)
        preserve_site_page_extra(page)
        if commit:
            page.save()
            extra = page.extra or {}
            from cms.pages.entity_storefront_href import (
                clear_entity_page_href_index_cache,
                sync_storefront_href_to_catalog_row,
            )

            sync_storefront_href_to_catalog_row(
                entity_kind=str(extra.get('entity_kind') or ''),
                catalog_id=str(extra.get('catalog_id') or extra.get('entity_id') or ''),
                storefront_href=str(extra.get('storefront_href') or ''),
            )
            clear_entity_page_href_index_cache()
            from cms.public_cache import bump_public_cache

            bump_public_cache()
        return page


class NavMenuForm(JSONExtraMixin, forms.ModelForm):
    extra = forms.JSONField(required=False, widget=forms.Textarea, initial=dict)

    class Meta:
        model = NavMenu
        fields = ('label', 'key', 'slug', 'is_visible', 'sort_order', 'extra')

    def __init__(self, *args, page=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.page = page
        _style(self)

    def save(self, commit=True):
        menu = super().save(commit=False)
        if self.page:
            menu.page = self.page
        if not menu.sort_order:
            menu.sort_order = next_sort_order(NavMenu.objects.filter(page=menu.page))
        menu.slug = unique_slug(NavMenu.objects.filter(page=menu.page), menu.slug or menu.key, menu)
        menu.key = unique_slug(NavMenu.objects.filter(page=menu.page), menu.key, menu, field='key')
        preserve_nav_menu_extra(menu)
        if commit:
            menu.save()
        return menu


MUSIC_CATEGORY_CHILD_ROLE_CHOICES = (
    ('category_overview', 'Subcategory overview row'),
    ('music_performer', 'Performer / artist row'),
)

MUSIC_PERFORMER_CHILD_ROLE_CHOICES = (
    ('music_event', 'Event link (manual label & URL)'),
)

NAV_MEGA_CHOICES = (
    ('', 'CMS sub-links only (manual children)'),
    ('tournament_cascade', 'Catalog: tournaments → teams → events'),
    ('music_category_cascade', 'Catalog: categories → performers → events'),
    ('performer_cascade', 'Catalog: performers → events (flat)'),
    ('category_list', 'Catalog: category links'),
    ('column_mega', 'CMS columns: manual link groups (More Tickets)'),
)


class NavItemForm(ImageUploadFormMixin, JSONExtraMixin, forms.ModelForm):
    cms_image_upload_fields = ('image_url',)
    extra = forms.JSONField(required=False, widget=forms.Textarea, initial=dict)
    mega = forms.ChoiceField(choices=NAV_MEGA_CHOICES, required=False, label='Mega menu mode')
    catalog_parent_category = forms.CharField(
        required=False,
        max_length=128,
        help_text='Filter catalog events, e.g. Football, Music, Sports.',
    )
    catalog_exclude_parent = forms.CharField(
        required=False,
        max_length=128,
        help_text='Exclude category/parent name from catalog filter (optional).',
    )
    href_prefix = forms.CharField(
        required=False,
        max_length=255,
        help_text='Base path for generated catalog links, e.g. /football-tickets',
    )
    merge_catalog_performers = forms.BooleanField(
        required=False,
        label='Merge synced performers into music mega',
        help_text=(
            'When on, artists with upcoming events are added under each music category '
            '(up to 12), except performers already pinned in CMS. Turn off for CMS-only lists.'
        ),
    )
    catalog_category = forms.CharField(
        required=False,
        max_length=128,
        label='Catalog category filter',
        help_text='For music sub-categories: matches event category/subcategory, e.g. Concert.',
    )
    music_nav_role = forms.ChoiceField(
        choices=MUSIC_CATEGORY_CHILD_ROLE_CHOICES,
        required=False,
        label='Row type',
    )
    catalog_performer_id = forms.CharField(
        required=False,
        max_length=64,
        label='Catalog performer ID',
        help_text='Optional. When set, event column is filled from synced catalog for this artist.',
    )
    catalog_event_id = forms.CharField(
        required=False,
        max_length=64,
        label='Catalog event ID',
        help_text='Optional reference when this row mirrors a synced event.',
    )

    class Meta:
        model = NavItem
        fields = (
            'parent',
            'label',
            'slug',
            'href',
            'description',
            'icon',
            'badge',
            'image_url',
            'open_in_new_tab',
            'is_visible',
            'sort_order',
            'extra',
        )

    def __init__(self, *args, menu=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.menu = menu
        # ModelForm runs NavItem.clean() before save(), so validation needs the menu now.
        if menu is not None:
            self.instance.menu = menu
        _style(self)
        parents = NavItem.objects.filter(menu=menu).order_by('sort_order', 'id')
        if self.instance.pk:
            parents = parents.exclude(pk=self.instance.pk)
        self.fields['parent'].queryset = parents
        self.fields['parent'].required = False
        self.fields['href'].help_text = 'Frontend path or URL, e.g. /football-tickets'
        self.fields['extra'].help_text = I18N_EXTRA_HELP
        extra = dict(self.instance.extra or {}) if self.instance and self.instance.pk else {}
        parent_id = self.instance.parent_id if self.instance and self.instance.pk else self.initial.get('parent')
        is_primary_root = menu and menu.key == 'primary' and not parent_id
        parent = NavItem.objects.filter(pk=parent_id, menu=menu).first() if parent_id and menu else None
        parent_is_music_mega = False
        parent_is_music_category = False
        parent_is_music_performer = False
        if parent:
            from cms.catalog.navigation import effective_nav_extra

            parent_is_music_mega = effective_nav_extra(parent).get('mega') in (
                'music_category_cascade',
                'performer_cascade',
            )
            parent_is_music_category = (parent.extra or {}).get('nav_role') == 'music_category'
            parent_is_music_performer = (parent.extra or {}).get('nav_role') in (
                'music_performer',
                'category_overview',
            )
        if is_primary_root:
            self.fields['mega'].initial = extra.get('mega', '')
            self.fields['catalog_parent_category'].initial = extra.get('catalog_parent_category', '')
            self.fields['merge_catalog_performers'].initial = bool(
                extra.get('merge_catalog_performers', True)
            )
            self.fields['catalog_exclude_parent'].initial = extra.get('catalog_exclude_parent', '')
            self.fields['href_prefix'].initial = extra.get('href_prefix', '')
            del self.fields['catalog_category']
            self._drop_music_child_fields()
            slug = self.instance.slug if self.instance and self.instance.pk else ''
            self._attach_mega_column_label_fields(extra, slug=slug)
            mega_mode = (extra.get('mega') or '').strip()
            if mega_mode != 'music_category_cascade':
                self.fields.pop('merge_catalog_performers', None)
        elif parent_is_music_category:
            self._drop_mega_fields()
            self.fields['music_nav_role'].initial = extra.get('nav_role', 'music_performer')
            self.fields['catalog_performer_id'].initial = extra.get('catalog_performer_id', '')
            del self.fields['catalog_category']
            del self.fields['catalog_event_id']
        elif parent_is_music_performer:
            self._drop_mega_fields()
            self.fields['music_nav_role'].choices = MUSIC_PERFORMER_CHILD_ROLE_CHOICES
            self.fields['music_nav_role'].initial = extra.get('nav_role', 'music_event')
            self.fields['catalog_event_id'].initial = extra.get('catalog_event_id', '')
            del self.fields['catalog_category']
            del self.fields['catalog_performer_id']
        elif parent_is_music_mega:
            self._drop_mega_fields()
            self.fields['catalog_category'].initial = extra.get('catalog_category', '')
            self._drop_music_child_fields(keep_category=True)
        else:
            self._drop_mega_fields()
            self._drop_music_child_fields(keep_category=True)

    def _attach_mega_column_label_fields(self, extra: dict, *, slug: str) -> None:
        from cms.catalog.navigation import PRIMARY_NAV_MEGA_DEFAULTS, resolved_mega_column_labels

        mega = (extra.get('mega') or '').strip()
        slug_defaults = PRIMARY_NAV_MEGA_DEFAULTS.get(slug or '', {})
        columns = list(extra.get('mega_columns') or slug_defaults.get('mega_columns') or [])
        if not mega or mega in ('column_mega', 'category_list') or not columns:
            self._mega_column_keys = []
            return
        labels = resolved_mega_column_labels({**extra, 'mega': mega, 'mega_columns': columns})
        self._mega_column_keys = columns
        title_hints = {
            'tournaments': 'Column 1 title (tournaments)',
            'teams': 'Column 2 title (teams)',
            'events': 'Column 3 title (events)',
            'categories': 'Column 1 title (categories)',
            'performers': 'Column 2 title (performers)',
        }
        for key in columns:
            field_name = f'mega_label__{key}'
            self.fields[field_name] = forms.CharField(
                required=False,
                max_length=80,
                label=title_hints.get(key, f'Column title · {key}'),
                help_text='Mega menu heading shown above this column in the topbar.',
            )
            self.fields[field_name].initial = labels.get(key, '')

    def _drop_mega_fields(self) -> None:
        for name in list(self.fields):
            if name.startswith('mega_label__'):
                self.fields.pop(name, None)
        for name in (
            'mega',
            'catalog_parent_category',
            'catalog_exclude_parent',
            'href_prefix',
            'merge_catalog_performers',
        ):
            self.fields.pop(name, None)
        self._mega_column_keys = []

    def _drop_music_child_fields(self, *, keep_category: bool = False) -> None:
        for name in ('music_nav_role', 'catalog_performer_id', 'catalog_event_id'):
            self.fields.pop(name, None)
        if not keep_category:
            self.fields.pop('catalog_category', None)

    def clean(self):
        cleaned = super().clean()
        extra = dict(cleaned.get('extra') or {})
        if 'mega' in self.fields:
            mega = cleaned.get('mega') or ''
            if mega:
                extra['mega'] = mega
            else:
                extra.pop('mega', None)
            for field in ('catalog_parent_category', 'catalog_exclude_parent', 'href_prefix'):
                if field in cleaned:
                    value = (cleaned.get(field) or '').strip()
                    if value:
                        extra[field] = value
                    else:
                        extra.pop(field, None)
            if 'merge_catalog_performers' in self.fields:
                if cleaned.get('merge_catalog_performers'):
                    extra['merge_catalog_performers'] = True
                else:
                    extra['merge_catalog_performers'] = False
        column_keys = getattr(self, '_mega_column_keys', None) or []
        if column_keys:
            stored_labels = dict(extra.get('mega_column_labels') or {})
            for key in column_keys:
                field_name = f'mega_label__{key}'
                if field_name not in self.fields:
                    continue
                value = (cleaned.get(field_name) or '').strip()
                if value:
                    stored_labels[key] = value
                else:
                    stored_labels.pop(key, None)
            if stored_labels:
                extra['mega_column_labels'] = stored_labels
            else:
                extra.pop('mega_column_labels', None)
        if 'catalog_category' in self.fields:
            value = (cleaned.get('catalog_category') or '').strip()
            if value:
                extra['catalog_category'] = value
                extra['nav_role'] = 'music_category'
            else:
                extra.pop('catalog_category', None)
        if 'music_nav_role' in self.fields:
            role = (cleaned.get('music_nav_role') or '').strip()
            if role:
                extra['nav_role'] = role
            else:
                extra.pop('nav_role', None)
        if 'catalog_performer_id' in self.fields:
            value = (cleaned.get('catalog_performer_id') or '').strip()
            if value:
                extra['catalog_performer_id'] = value
            else:
                extra.pop('catalog_performer_id', None)
        if 'catalog_event_id' in self.fields:
            value = (cleaned.get('catalog_event_id') or '').strip()
            if value:
                extra['catalog_event_id'] = value
            else:
                extra.pop('catalog_event_id', None)
        cleaned['extra'] = extra
        return cleaned

    def save(self, commit=True):
        item = super().save(commit=False)
        if self.menu:
            item.menu = self.menu
        if not item.sort_order:
            item.sort_order = next_sort_order(item.siblings())
        item.slug = unique_slug(
            NavItem.objects.filter(menu=item.menu),
            item.slug or item.label,
            item,
        )
        preserve_nav_item_extra(item)
        if commit:
            item.save()
        return item


class TopbarUtilityForm(forms.Form):
    trustpilot_header = forms.ChoiceField(required=False, label='Header Trustpilot widget', choices=[('header_1', 'Option 1 — Pop-Up'), ('header_2', 'Option 2 — Micro Combo'), ('header_3', 'Option 3 — Review Collector')])
    trustpilot_widgets = forms.JSONField(required=False, label='Trustpilot widgets', widget=forms.Textarea(attrs={'rows': 12}), help_text='Official Trustpilot widget attributes. Choose header_1, header_2 or header_3 in the header setting; enabled controls all placements.')

    utility_tagline = forms.CharField(
        required=False, max_length=500, label='Utility bar message',
        widget=forms.Textarea(attrs={'rows': 2}),
        help_text='The sentence in the centre of the utility bar. Leave blank to hide it.',
    )

    def __init__(self, *args, page, **kwargs):
        self.page = page
        extra = page.extra or {}
        kwargs.setdefault('initial', {'utility_tagline': extra.get('utility_tagline', extra.get('tagline', '')), 'trustpilot_widgets': extra.get('trustpilot_widgets', {}), 'trustpilot_header': (extra.get('trustpilot_widgets') or {}).get('header', 'header_1')})
        super().__init__(*args, **kwargs)
        _style(self)

    def clean_trustpilot_widgets(self):
        value = self.cleaned_data.get('trustpilot_widgets') or {}
        if not isinstance(value, dict):
            raise forms.ValidationError('Use a JSON object.')
        if value and (value.get('header') not in ('header_1', 'header_2', 'header_3') or not isinstance(value.get('widgets'), dict)):
            raise forms.ValidationError('Choose a valid header option and provide the widget configurations.')
        return value

    def save(self):
        # Re-read to avoid overwriting unrelated settings saved in another editor.
        page = SitePage.objects.get(pk=self.page.pk)
        page.extra = dict(page.extra or {})
        page.extra['utility_tagline'] = self.cleaned_data['utility_tagline']
        # Keep the legacy storefront key compatible, including explicitly blank copy.
        page.extra['tagline'] = self.cleaned_data['utility_tagline']
        if 'trustpilot_widgets' in self.data:
            page.extra['trustpilot_widgets'] = self.cleaned_data.get('trustpilot_widgets') or {}
        if self.cleaned_data.get('trustpilot_header') and isinstance(page.extra.get('trustpilot_widgets'), dict):
            page.extra['trustpilot_widgets']['header'] = self.cleaned_data['trustpilot_header']
        preserve_site_page_extra(page)
        page.save()
        return page


class UtilityNavItemForm(NavItemForm):
    utility_kind = forms.ChoiceField(label='Item type', choices=(
        ('link', 'Link'), ('rating', 'Reviews and rating'),
        ('locale', 'Language dropdown'), ('currency', 'Currency dropdown'),
        ('language_option', 'Language option'), ('currency_option', 'Currency option'),
    ))
    utility_rating = forms.DecimalField(required=False, min_value=0, max_value=5,
        decimal_places=2, max_digits=3, label='Rating out of 5')
    utility_count = forms.IntegerField(required=False, min_value=0, label='Number of reviews')
    utility_code = forms.RegexField(r'^[A-Za-z]{2,3}$', required=False,
        label='Language or currency code', help_text='For options only: EN, AR, GBP, EUR or USD, for example.')
    utility_symbol = forms.CharField(required=False, max_length=8, label='Currency symbol',
        help_text='For currency options only, for example £, € or $.')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields.pop('catalog_category', None)
        extra = self.instance.extra or {}
        role = extra.get('role')
        kind = role if role in ('language_option', 'currency_option') else (
            'rating' if extra.get('rating') is not None else
            self.instance.slug if self.instance.slug in ('locale', 'currency') else 'link')
        if not self.instance.pk and self.initial.get('parent'):
            parent = self.fields['parent'].queryset.filter(pk=self.initial['parent']).first()
            if parent and parent.slug in ('locale', 'currency'):
                kind = 'language_option' if parent.slug == 'locale' else 'currency_option'
        self.initial.update(utility_kind=kind, utility_rating=extra.get('rating'),
            utility_count=extra.get('count'), utility_code=extra.get('code', ''),
            utility_symbol=extra.get('symbol', ''))
        self.fields['slug'].required = False
        self.fields['slug'].help_text = 'Generated from the display text for new items. Existing identifiers should normally stay unchanged.'
        self.fields['label'].label = 'Display text'
        self.fields['href'].label = 'Link destination'
        self.fields['parent'].label = 'Inside dropdown'
        self.fields['parent'].help_text = 'Leave blank for a standalone item. Select a dropdown for an option.'
        self.fields['is_visible'].label = 'Show this item'
        _style(self)
        self.content_fields = [self[name] for name in (
            'utility_kind', 'label', 'href', 'parent', 'utility_rating', 'utility_count',
            'utility_code', 'utility_symbol', 'is_visible', 'open_in_new_tab')]
        self.detail_fields = [self[name] for name in ('description', 'icon', 'badge', 'image_url')]
        self.detail_fields += [self[name] for name in self.fields if name.startswith('image_') and name != 'image_url']
        used = {field.name for field in self.content_fields + self.detail_fields}
        self.advanced_fields = [self[name] for name in self.fields if name not in used]

    def clean(self):
        cleaned = super().clean()
        kind = cleaned.get('utility_kind')
        extra = dict(cleaned.get('extra') or {})
        # Require an explicit type before changing utility metadata.
        if 'utility_kind' not in self.data:
            self.add_error('utility_kind', 'Choose the type of utility item.')
            return cleaned
        for key in ('rating', 'count', 'code', 'symbol'):
            extra.pop(key, None)
        if extra.get('role') in ('language_option', 'currency_option'):
            extra.pop('role', None)
        if kind == 'rating':
            if cleaned.get('utility_rating') is None:
                self.add_error('utility_rating', 'Enter a rating between 0 and 5.')
            else:
                extra['rating'] = str(cleaned['utility_rating'])
            extra['count'] = cleaned.get('utility_count') or 0
        if kind in ('language_option', 'currency_option'):
            if not cleaned.get('utility_code'):
                self.add_error('utility_code', 'Enter the code for this option.')
            extra.update(role=kind, code=(cleaned.get('utility_code') or '').upper())
            if kind == 'currency_option':
                extra['symbol'] = cleaned.get('utility_symbol') or ''
        if kind in ('locale', 'currency'):
            if cleaned.get('parent'):
                self.add_error('parent', 'Dropdowns must be standalone utility items.')
            if NavItem.objects.filter(menu=self.menu, slug=kind).exclude(pk=self.instance.pk).exists():
                self.add_error('utility_kind', 'This dropdown already exists. Edit it or add an option inside it.')
            cleaned['slug'] = kind
            cleaned['href'] = cleaned.get('href') or '#'
        elif self.instance.slug in ('locale', 'currency'):
            self.add_error('utility_kind', 'Keep this dropdown type; edit its text and options, or hide it instead.')
        parent = cleaned.get('parent')
        if parent:
            expected_slug = {'language_option': 'locale', 'currency_option': 'currency'}.get(kind)
            if not expected_slug or parent.parent_id or parent.slug != expected_slug:
                self.add_error('parent', 'Choose the matching language or currency dropdown. Links and ratings must be standalone.')
        href = cleaned.get('href') or ''
        if href and not (href.startswith(('/', '#')) and not href.startswith('//')):
            try:
                safe_scheme = urlsplit(href).scheme.lower() in ('https', 'http', 'mailto', 'tel')
            except ValueError:
                safe_scheme = False
            if not safe_scheme:
                self.add_error('href', 'Use a site path starting with / or an https:// URL.')
        cleaned['extra'] = extra
        return cleaned


HEADING_TAG_CHOICES = (
    ('h1', 'H1 — main page title'),
    ('h2', 'H2 — section title'),
    ('h3', 'H3 — subsection'),
    ('h4', 'H4 — small heading'),
    ('h5', 'H5 — nested heading'),
    ('h6', 'H6 — nested heading'),
    ('p', 'Paragraph'),
    ('div', 'Plain container'),
)

AUTH_MODAL_COPY_FIELDS: dict[str, list[tuple[str, str]]] = {
    'login': [
        ('tab_login', 'Login tab label'),
        ('tab_signup', 'Sign up tab label'),
        ('email_label', 'Email field label'),
        ('email_placeholder', 'Email placeholder'),
        ('password_label', 'Password field label'),
        ('password_placeholder', 'Password placeholder'),
        ('remember_me_label', 'Remember me label'),
        ('forgot_password_label', 'Forgot password link'),
        ('submit_label', 'Sign in button'),
        ('footer_prompt', 'Footer prompt'),
        ('footer_link_label', 'Footer link (sign up)'),
        ('trust_badge', 'Trust badge'),
    ],
    'signup': [
        ('tab_login', 'Login tab label'),
        ('tab_signup', 'Sign up tab label'),
        ('full_name_label', 'Full name label'),
        ('full_name_placeholder', 'Full name placeholder'),
        ('email_label', 'Email field label'),
        ('email_placeholder', 'Email placeholder'),
        ('password_label', 'Password field label'),
        ('password_placeholder', 'Password placeholder'),
        ('confirm_password_label', 'Confirm password label'),
        ('confirm_password_placeholder', 'Confirm password placeholder'),
        ('terms_prefix', 'Terms checkbox prefix'),
        ('terms_label', 'Terms link label'),
        ('terms_href', 'Terms URL'),
        ('privacy_label', 'Privacy link label'),
        ('privacy_href', 'Privacy URL'),
        ('submit_label', 'Create account button'),
        ('footer_prompt', 'Footer prompt'),
        ('footer_link_label', 'Footer link (sign in)'),
        ('trust_badge', 'Trust badge'),
    ],
    'forgot-password': [
        ('email_label', 'Email field label'),
        ('email_placeholder', 'Email placeholder'),
        ('submit_label', 'Submit button'),
        ('back_to_login_label', 'Back to sign in link'),
        ('trust_badge', 'Trust badge'),
    ],
}


SECTION_FORMAT_CHOICES = (
    ('text', 'Text content'), ('cards', 'Card list'), ('list', 'Bullet list'),
    ('image', 'Image only'), ('table', 'Table'), ('faq', 'Questions & answers'),
)


def apply_section_format(extra, content_format, body, image_url=''):
    """Store structured data from the same friendly controls in both editors."""
    extra = dict(extra)
    extra.update(editor_section_type=content_format, layout=content_format, source='cms')
    if content_format == 'list':
        extra['blocks'] = [{'type': 'list', 'ordered': False, 'items': body.splitlines()}]
    elif content_format == 'table':
        extra['blocks'] = [{'type': 'table', 'rows': [row.split('\t') for row in body.splitlines()]}]
    elif content_format == 'image':
        extra['blocks'] = [{'type': 'image', 'url': image_url, 'alt': body}]
    return extra


# Side cards on a "confidence_with_sidecards" section (the sports hub and sports category pages'
# "Buy … tickets with confidence" block): card key → (label, fields). Each field is
# (form suffix, label, kind); the kinds map onto the card's keys in section.extra['sidecards'].
SIDECARD_ICONS = ('shield', 'ticket', 'check')
SIDECARD_FORM_CARDS: tuple[tuple[str, str, tuple[tuple[str, str, str], ...]], ...] = (
    ('promo', 'Promo card', (
        ('eyebrow', 'Eyebrow', 'subheading'),
        ('title', 'Title', 'heading'),
        ('image', 'Photo', 'image_url'),
        ('image_alt', 'Photo alt text', 'image_alt'),
        ('text', 'Text', 'paragraphs'),
        ('cta_label', 'Button label', 'cta_label'),
        ('cta_href', 'Button link', 'cta_href'),
    )),
    ('quick_facts', 'Quick facts card', (
        ('eyebrow', 'Eyebrow', 'subheading'),
        ('title', 'Title', 'heading'),
        ('image', 'Photo', 'image_url'),
        ('image_alt', 'Photo alt text', 'image_alt'),
        ('facts', 'Facts', 'facts'),
        ('badges', 'Badges', 'badges'),
        ('cta_label', 'Button label', 'cta_label'),
        ('cta_href', 'Button link', 'cta_href'),
    )),
)


# "Side photo" (Display tab): a photo with a small tag label shown beside a sports category page
# section's text, on the left or right. Stored in section.extra['side_photo']. Not offered on
# full-width blocks or on sections that already have a photo of their own.
SIDE_PHOTO_FIELD_NAMES = (
    'side_photo_image', 'side_photo_tag', 'side_photo_alt', 'side_photo_position', 'side_photo_align', 'side_photo_beside',
)
SIDE_PHOTO_ALIGN_CHOICES = (
    ('top', 'Top: level with the heading'),
    ('center', 'Middle: centred against the text'),
    ('bottom', 'Bottom: level with the end of the section'),
    ('stretch', 'Full height: stretches to the height of the section'),
)
# Sections that show a table: their side photo can sit next to the table alone.
TABLE_SECTION_KEYS = frozenset({'ticket-prices', 'ticket-types', 'delivery-entry'})
NO_SIDE_PHOTO_SECTION_KEYS = frozenset({
    'hero', 'upcoming-fixtures', 'popular-competitions', 'stats', 'major-tournaments', 'reviews', 'why-us',
    'no-membership', 'trust-banner',
})
# Sections whose photo predates the side photo: where the old photo, tag and alt text live, and
# its old fixed position. The side-photo fields start from these and replace them on save.
LEGACY_SIDE_PHOTO_SECTIONS: dict[str, dict[str, str]] = {
    'ticket-types': {'tag_key': 'kicker', 'prefer': 'background', 'position': 'left'},
    'international-fans': {'tag_key': 'plan_label', 'prefer': 'extra', 'position': 'right'},
    # The photo under the FAQ heading (no tag before); "position" = which side that column is on.
    'faqs': {'tag_key': '', 'prefer': 'background', 'position': 'left'},
}
SIDE_PHOTO_BESIDE_CHOICES = (
    ('intro', 'The heading and intro text: the table uses the full width below'),
    ('table', 'The table only: the heading and intro text use the full width above it'),
    ('section', 'The whole section, table included'),
)


def section_offers_side_photo(section_key: str, page) -> bool:
    return bool(
        page is not None
        and (page.extra or {}).get('entity_kind') == 'sports_category'
        and section_key
        and section_key not in NO_SIDE_PHOTO_SECTION_KEYS
    )


def sidecard_form_field_names() -> list[str]:
    return [f'sidecard_{card}_{suffix}' for card, _label, fields in SIDECARD_FORM_CARDS for suffix, _l, _k in fields]


from dashboard.cms.fixture_pricing import FixturePricingFormMixin
from dashboard.cms.tournament_banner_fields import TournamentBannerFieldsMixin


class PageSectionForm(TournamentBannerFieldsMixin, FixturePricingFormMixin, TableHTMLMixin, ImageUploadFormMixin, JSONExtraMixin, forms.ModelForm):
    background_image_url = forms.CharField(required=False, max_length=1024)

    def clean_background_image_url(self):
        value = self.cleaned_data['background_image_url']
        if value.startswith('/') and not value.startswith('//') and not any(c in value for c in ('\\', '\n', '\r')):
            return value
        if value:
            from django.core.validators import URLValidator
            URLValidator(schemes=['http', 'https'])(value)
        return value

    def _get_validation_exclusions(self):
        exclusions = super()._get_validation_exclusions()
        # The form validates both HTTP URLs and storefront-relative image paths.
        exclusions.add('background_image_url')
        return exclusions

    cms_image_upload_fields = ('background_image_url',)
    content_blocks = forms.JSONField(required=False, widget=forms.HiddenInput)
    extra = forms.JSONField(required=False, widget=forms.Textarea, initial=dict)
    heading_tag = forms.ChoiceField(
        choices=HEADING_TAG_CHOICES,
        required=False,
        help_text='HTML tag used for the main heading on the site and in preview.',
    )
    subheading_tag = forms.ChoiceField(
        choices=HEADING_TAG_CHOICES,
        required=False,
        help_text='HTML tag for the kicker / subheading line above or below the title.',
    )
    search_placeholder = forms.CharField(
        required=False,
        max_length=255,
        label='Search placeholder',
        help_text='Hero search bar placeholder (hero section only).',
    )
    search_endpoint = forms.CharField(
        required=False,
        max_length=255,
        label='Search API path',
        help_text='Backend search URL for the storefront, e.g. /api/search/',
    )
    trust_line = forms.CharField(
        required=False,
        widget=forms.Textarea,
        label='Trust line',
        help_text='Optional line under the hero (stored in section extra).',
    )
    trustpilot_rating = forms.CharField(
        required=False,
        max_length=16,
        label='Trustpilot rating',
        help_text='Footer brand strip rating (e.g. 4.0).',
    )
    whatsapp_label = forms.CharField(required=False, max_length=128, label='WhatsApp button label')
    whatsapp_href = forms.CharField(required=False, max_length=512, label='WhatsApp link')
    column_heading_tag = forms.ChoiceField(
        choices=HEADING_TAG_CHOICES,
        required=False,
        label='Column title tag',
        help_text='HTML tag for footer link column headings.',
    )

    class Meta:
        model = PageSection
        fields = (
            'key',
            'heading',
            'subheading',
            'body',
            'cta_label',
            'cta_href',
            'background_image_url',
            'is_visible',
            'sort_order',
            'extra',
        )

    def __init__(self, *args, page=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.page = page
        if page and page.slug == 'contact-us' and self.instance.key == 'contact-form':
            self.fields['submission_enabled'] = forms.BooleanField(
                required=False, label='Enable submissions',
                initial=(self.instance.extra or {}).get('submission_enabled', False),
                help_text='Allow visitors to send Contact Us enquiries. Uncheck to stop new submissions.')
        _style(self)
        self.fields['key'].help_text = 'Stable machine key, e.g. hero, reviews, teams'
        self.fields['heading'].help_text = 'Main title (hero headline or section title).'
        self.fields['subheading'].help_text = 'Kicker or subtitle shown near the heading.'

        extra = dict(self.instance.extra or {}) if self.instance and self.instance.pk else {}
        blocks = list(extra.get('blocks') or [])
        blocks = [block for block in blocks if block.get('source') != 'admin_table_html']
        if extra.get('body_html'):
            blocks.insert(0, {'type': 'paragraph', 'text': self.instance.body, 'html': extra['body_html']})
        elif not blocks and self.instance.body:
            blocks = [{'type': 'paragraph', 'text': self.instance.body}]
        if not blocks and page and (page.extra or {}).get('entity_kind') == 'team':
            blocks = [{'type': 'paragraph', 'text': ''}]
        from cms.rich_text import sanitize_rich_text
        blocks = [{**block, 'html': sanitize_rich_text(block['html'])} if block.get('type') in ('paragraph', 'text') and block.get('html') else block for block in blocks]
        self.fields['content_blocks'].initial = blocks
        self._original_content_blocks = blocks
        section_key = self.instance.key if self.instance and self.instance.pk else ''
        self._storefront_text_fields = {}
        if page and page.page_type == SitePage.TYPE_HOMEPAGE:
            fields_by_section = {
                'hero': {'highlight_text': 'Highlighted heading text', 'guarantee_label': 'Guarantee label'},
                'brand-story': {'highlight_text': 'Highlighted heading text'},
                'newsletter': {'placeholder': 'Email input placeholder'},
                'categories': {'artists_label': 'Artists and acts heading'},
            }
            self._storefront_text_fields = fields_by_section.get(section_key, {})
            for key, label in self._storefront_text_fields.items():
                self.fields['storefront_' + key] = forms.CharField(required=False, label=label,
                    initial=extra.get(key, 'Popular artists and acts:' if key == 'artists_label' else ''),
                    help_text='Shown on the storefront. Clear this field to remove the text.')
            if section_key == 'marketplace':
                self.fields['storefront_points'] = forms.CharField(required=False, label='Marketplace benefits',
                    initial='\n'.join(extra.get('points') or []), widget=forms.Textarea(attrs={'rows': 5}),
                    help_text='One benefit per line. Remove a line to remove that benefit.')
            if section_key == 'hero':
                self.fields['storefront_trustpilot'] = forms.BooleanField(required=False, label='Show Trustpilot strip below hero', initial=extra.get('show_trustpilot', True))
        if section_key == 'featured-events' and page and page.page_type == SitePage.TYPE_HOMEPAGE:
            from api.models import Tournament
            from cms.homepage_tournament_filters import tournament_tabs
            self.fields['tournament_filter_ids'] = forms.ModelMultipleChoiceField(
                queryset=Tournament.objects.order_by('tournament_name'), required=False,
                label='Tournament filters', widget=forms.SelectMultiple(attrs={'size': 8}),
                initial=[row['id'] for row in tournament_tabs(extra)],
                help_text='Select tournaments to show as event filters. Clear all to remove tournament filters. Changes also control pagination and ticket availability filtering.',
            )
        if page and (page.extra or {}).get('entity_kind') == 'tournament' and section_key == 'hero':
            self.fields['fixture_sidebar'] = forms.JSONField(
                required=False, label='Fixture sidebar copy', initial=extra.get('fixture_sidebar', {}),
                widget=forms.Textarea(attrs={'rows': 8}),
                help_text='Edit trust_heading, trust_messages, explore_label and explore_href. Teams always come from this tournament catalogue.')
        if page and page.page_type == SitePage.TYPE_HOMEPAGE and section_key == 'hero':
            from api.models import Category
            self.fields['reference_category_ids'] = forms.ModelMultipleChoiceField(queryset=Category.objects.order_by('name'), required=False, label='Homepage categories', initial=extra.get('category_ids', []), help_text='Choose the categories shown in this section. Counts come from upcoming catalogue events.')
        if page and page.page_type == SitePage.TYPE_HOMEPAGE and section_key == 'hero':
            from api.models import Tournament
            self.fields['hero_tournament_ids'] = forms.ModelMultipleChoiceField(
                queryset=Tournament.objects.order_by('tournament_name'), required=False,
                label='Hero tournament catalogue', initial=extra.get('hero_tournament_ids', []),
                help_text='Select tournaments to add their badges immediately. Untick to remove them. Counts update from upcoming catalogue events.')
            self.fields['hero_badge_order'] = forms.CharField(required=False,
                label='Hero chip order', widget=forms.Textarea(attrs={'rows': 7}),
                initial='\n'.join(extra.get('hero_badge_order', ['Premier League', 'Champions League', 'La Liga', 'Football Summer Games 2028', 'Basketball Summer Games 2028', 'Serie A'])),
                help_text='Enter chip names in display order, one per line. Other selected chips follow. Chips with zero upcoming events are hidden automatically.')
            from cms.pages.catalogs.homepage import build_hero_chip_items, select_hero_badges
            from cms.catalog.curation import merge_catalog_with_cms_items
            candidates = merge_catalog_with_cms_items(build_hero_chip_items(extra), self.instance, include_hidden=True)
            self.fields['hero_badge_ids'] = forms.MultipleChoiceField(
                choices=[(str(row['id']), row['title']) for row in candidates], required=False,
                initial=[str(row['id']) for row in select_hero_badges(candidates, extra)],
                widget=forms.CheckboxSelectMultiple, label='Hero badges',
                help_text='Choose the badges displayed below search. Eight badges fill two desktop rows. Add catalogue categories above or custom badges using section items; clear all to hide badges.')
        if page and page.page_type == SitePage.TYPE_HOMEPAGE and section_key == 'stats':
            self.fields['show_ticket_total'] = forms.BooleanField(required=False, initial=extra.get('show_ticket_total', True), label='Show verified ticket quantity', help_text='Uses available inventory, excluding sold and held local tickets. + indicates a verified subtotal, not complete supplier coverage.')
        if page and page.page_type == SitePage.TYPE_HOMEPAGE and section_key == 'categories':
            self.fields['reference_category_cards'] = forms.JSONField(required=False, initial=extra.get('category_cards', []), widget=forms.Textarea(attrs={'rows': 12}), label='Category cards in display order', help_text='Each card has title, description, category_id and query. Use a catalogue category ID, or a category query when no record exists. Event counts are calculated automatically.')
            from cms.pages.catalogs.home_reference import badge_performers, performer_badges
            self.fields['performer_badge_ids'] = forms.ModelMultipleChoiceField(queryset=badge_performers(), required=False, initial=[row['id'] for row in performer_badges(extra)], label='Popular artists and acts — catalogue performers')
        if page and page.page_type == SitePage.TYPE_HOMEPAGE and section_key in ('popular-competitions', 'trending-teams'):
            from api.models import Tournament
            from cms.pages.catalogs.home_reference import tournament_badges
            self.fields['tournament_badge_ids'] = forms.ModelMultipleChoiceField(queryset=Tournament.objects.order_by('tournament_name'), required=False, initial=[row['id'] for row in tournament_badges(extra, popular=section_key == 'popular-competitions')], label='Tournament badges', help_text='Catalogue tournaments displayed as links below the cards or above the league panels.')
        if page and page.page_type == SitePage.TYPE_HOMEPAGE and section_key == 'trending-teams':
            from api.models import Tournament
            self.fields['reference_tournament_ids'] = forms.ModelMultipleChoiceField(queryset=Tournament.objects.order_by('tournament_name'), required=False, label='Team leagues', initial=extra.get('tournament_ids', []))
            self.fields['reference_tournament_ids'].help_text = 'Select up to four league cards. Save your selection to edit their contents below.'
            self._league_panel_fields = []
            for tournament in Tournament.objects.filter(pk__in=extra.get('tournament_ids', [])):
                identity = str(tournament.pk)
                panel = (extra.get('league_panels') or {}).get(identity, {})
                prefix = f'league_panel_{identity}_'
                self._league_panel_fields.append((identity, prefix))
                for key, label in [('heading', 'Heading'), ('cta_label', 'Button text')]:
                    self.fields[prefix + key] = forms.CharField(required=False, label=f'{tournament.tournament_name}: {label}', initial=panel.get(key, ''))
                self.fields[prefix + 'background'] = forms.RegexField(regex=r'^#[0-9a-fA-F]{6}$', required=False, label=f'{tournament.tournament_name}: Card colour', initial=panel.get('background', ''), help_text='Hex colour, for example #58488a.')
                self.fields[prefix + 'teams'] = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 6}), label=f'{tournament.tournament_name}: Card links', initial='\n'.join(f"{row['name']} | {row['href']}" for row in panel.get('teams', [])), help_text='One Name | /page-path per line. Blank uses current catalogue teams.')

        if page and page.page_type == SitePage.TYPE_HOMEPAGE and section_key == 'teams':
            self.fields['preferred_teams'] = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 4}), label='Featured clubs in order', initial='\n'.join(extra.get('preferred_teams', [])), help_text='One catalogue club name per line. Only real clubs with upcoming events are shown.')
        if section_key == 'big-events':
            self.fields['highlight_cta'] = forms.CharField(required=False, label='Card button — English', initial=extra.get('card_cta_label', 'View tickets'))
            self.fields['highlight_cta_ar'] = forms.CharField(required=False, label='Card button — Arabic', initial=(extra.get('i18n', {}).get('ar', {}).get('card_cta_label', 'عرض التذاكر')))
            self.fields['highlight_event_ids'] = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 4}), label='Catalogue event IDs', help_text='One event ID per line, in display order. Leave empty to show the next upcoming events. Past and cancelled events are excluded.', initial='\n'.join(str(value) for value in extra.get('event_ids', [])))
            self.fields['highlight_limit'] = forms.IntegerField(min_value=1, max_value=12, initial=extra.get('limit', 5), label='Maximum cards')
            self.fields['highlight_layout'] = forms.ChoiceField(choices=[('spotlight', 'Large feature with four compact cards'), ('grid', 'Equal cards')], initial=extra.get('card_layout', 'spotlight'), label='Card layout')
            self.fields['highlight_theme'] = forms.ChoiceField(choices=[('brand', 'Brand gradients'), ('light', 'White cards')], initial=extra.get('card_theme', 'brand'), label='Card theme')

        self.fields['extra'].disabled = True
        self.fields['extra'].widget = forms.HiddenInput()
        is_team_page = bool(self.page and (self.page.extra or {}).get('entity_kind') == 'team')
        if is_team_page:
            self.fields['inline_images'] = forms.CharField(
                required=False,
                widget=forms.Textarea(attrs={'rows': 4}),
                label='Inline images',
                help_text='One image per line: text-block-position | image URL | alt text. Position 0 inserts before the first text block. Remove a line to delete that image.',
            )
            blocks = extra.get('blocks') if isinstance(extra.get('blocks'), list) else []
            image_lines = []
            text_position = 0
            for block in blocks:
                if not isinstance(block, dict):
                    continue
                if block.get('type') == 'image':
                    image_lines.append(f"{text_position} | {block.get('url', '')} | {block.get('alt', '')}")
                else:
                    text_position += 1
            self.fields['inline_images'].initial = '\n'.join(image_lines)
        content_format = extra.get('editor_section_type', '')
        self.fields['content_format'] = forms.ChoiceField(
            label='Section type', choices=SECTION_FORMAT_CHOICES if not self.instance.pk else [('', 'Existing section layout'), *SECTION_FORMAT_CHOICES],
            required=False, initial=content_format or ('text' if not self.instance.pk else ''),
            disabled=bool(self.instance.pk),
            help_text='Cards: save, then add items below. Lists: one item per line in Content. Images: set the image URL or upload in Display. Tables: use tabs between columns in Content.',
        )
        self.fields['content_format'].widget.attrs['class'] = 'input'
        self._faq_categories = bool(self.page and self.page.slug == 'faqs' and section_key == 'faqs')
        if self._faq_categories:
            self.fields['faq_categories'] = forms.JSONField(
                label='FAQ categories', required=True, widget=forms.Textarea,
                initial=extra.get('categories', []),
                help_text='Ordered category objects: key, label, icon, sort_order, optional is_visible. Icons: ticket, wallet, seating, info, headphones.',
            )
        catalog_role_key = catalog_section_role_key(
            section_key,
            self.page,
            self.instance if self.instance and self.instance.pk else None,
        )
        is_auth_page = bool(self.page and self.page.page_type == SitePage.TYPE_AUTH)
        is_hero = section_is_hero_role(
            section_key,
            self.page,
            self.instance if self.instance and self.instance.pk else None,
        )
        is_brand_strip = section_key == 'brand-strip'
        is_homepage = bool(self.page and self.page.page_type == SitePage.TYPE_HOMEPAGE)
        is_managed_section_page = page_uses_section_manager(self.page)
        tab_labels = extra.get('tabs') if isinstance(extra.get('tabs'), list) else []
        self._section_tab_labels: list[str] = [str(t).strip() for t in tab_labels if str(t).strip()]
        self._auth_copy_keys: list[str] = []
        default_heading_tag = extra.get('heading_tag') or ('h1' if is_hero else 'h2')
        default_subheading_tag = extra.get('subheading_tag') or ('h2' if is_hero else 'h3')
        self.fields['heading_tag'].initial = default_heading_tag
        self.fields['subheading_tag'].initial = default_subheading_tag

        is_blog_page = bool(self.page and self.page.slug == 'blog')
        self._blog_hero = is_blog_page and section_key == 'hero'
        self._blog_articles = is_blog_page and section_key == 'articles'
        self._blog_newsletter = is_blog_page and section_key == 'newsletter'

        if is_hero:
            self.fields['background_image_url'].label = 'Hero background image'
            self.fields['background_image_url'].help_text = (
                'Full-width hero photo (API: bg_image and background_image_url). '
                'Falls back to the tournament catalog card image when empty.'
            )
            hero_bg = (self.instance.background_image_url or '').strip() if self.instance else ''
            if not hero_bg:
                hero_bg = str(extra.get('bg_image') or extra.get('background_image') or '').strip()
            if hero_bg and not self.fields['background_image_url'].initial:
                self.fields['background_image_url'].initial = hero_bg

        if is_hero and not self._blog_hero:
            self.fields['search_placeholder'].initial = extra.get('search_placeholder', '')
            self.fields['search_endpoint'].initial = extra.get('search_endpoint', '/api/search/')
            self.fields['trust_line'].initial = extra.get('trust_line', '')
        elif self._blog_articles:
            del self.fields['search_endpoint']
            del self.fields['trust_line']
            self.fields['search_placeholder'].label = 'Article search placeholder'
            self.fields['search_placeholder'].help_text = (
                'Search box on /blog. Hidden when Show article search is off on the hero section.'
            )
            self.fields['search_placeholder'].initial = extra.get('search_placeholder', '')
        else:
            del self.fields['search_placeholder']
            del self.fields['search_endpoint']
            del self.fields['trust_line']
        self._add_tournament_banner_fields()
        if getattr(self, 'tournament_banner_enabled', False):
            self.fields.pop('hero_badges', None)
            self.fields.pop('hero_cards', None)

        if self._blog_hero:
            self.fields['blog_show_search'] = forms.BooleanField(
                required=False,
                initial=extra.get('show_search', True) is not False,
                label='Show article search',
                help_text='When on, /blog shows the search box under the intro (hero extra.show_search).',
            )
        if self._blog_articles:
            self.fields['blog_categories'] = forms.JSONField(
                label='Blog topics',
                required=False,
                widget=forms.Textarea,
                initial=extra.get('categories', []),
                help_text='Topic chips: objects with label, optional slug, optional href. Empty slug is All articles.',
            )
            self.fields['blog_per_page'] = forms.IntegerField(
                required=False,
                min_value=1,
                max_value=50,
                initial=extra.get('per_page') or 9,
                label='Posts per page',
                help_text='Grid size for GET /api/cms/blog/posts/ and the /blog listing (default 9).',
            )
        if self._blog_newsletter:
            self.fields['newsletter_placeholder'] = forms.CharField(
                required=False,
                max_length=255,
                initial=extra.get('placeholder', ''),
                label='Email placeholder',
                help_text='Placeholder in the /blog newsletter field.',
            )

        if is_brand_strip:
            self.fields['heading'].help_text = 'Bold line next to the logo in the footer strip.'
            self.fields['subheading'].help_text = 'Muted line under the bold title.'
            self.fields['trustpilot_rating'].initial = extra.get('trustpilot_rating', '')
            self.fields['whatsapp_label'].initial = extra.get('whatsapp_label', '')
            self.fields['whatsapp_href'].initial = extra.get('whatsapp_href', '')
            self.fields['column_heading_tag'].initial = extra.get('column_heading_tag') or 'h4'
        else:
            del self.fields['trustpilot_rating']
            del self.fields['whatsapp_label']
            del self.fields['whatsapp_href']
            del self.fields['column_heading_tag']

        if is_auth_page and section_key in AUTH_MODAL_COPY_FIELDS:
            self.fields['key'].disabled = True
            self.fields['heading'].help_text = 'Modal title shown in admin (tabs use labels below).'
            self.fields['subheading'].help_text = 'Subtitle under the logo in the modal.'
            self.fields['cta_label'].help_text = 'Primary button (forgot-password modal).'
            for field_key, label in AUTH_MODAL_COPY_FIELDS[section_key]:
                self.fields[field_key] = forms.CharField(required=False, max_length=255, label=label)
                self.fields[field_key].initial = extra.get(field_key, '')
                self._auth_copy_keys.append(field_key)
            for name in ('heading_tag', 'subheading_tag', 'background_image_url', 'body'):
                self.fields.pop(name, None)

        if is_managed_section_page and not is_auth_page:
            self.fields['section_tabs'] = forms.CharField(
                required=False,
                label='Tab labels',
                help_text='Optional comma-separated tab labels. When set, each item picks a tab; API exposes extra.items_by_tab.',
            )
            if self._section_tab_labels:
                self.fields['section_tabs'].initial = ', '.join(self._section_tab_labels)
            if section_key != 'big-events' and section_offers_catalog_list_controls(
                catalog_role_key,
                self.page,
                self.instance if self.instance and self.instance.pk else None,
            ):
                self.fields['items_data_source'] = forms.ChoiceField(
                    choices=(
                        ('catalog', 'Live catalog (default)'),
                        ('cms', 'Manual CMS items only'),
                    ),
                    required=False,
                    label='List data source',
                    help_text='Catalog sections build items from synced events/tournaments; CMS uses only section items below.',
                )
                source = (extra.get('source') or 'catalog').strip()
                self.fields['items_data_source'].initial = 'cms' if source == 'cms' else 'catalog'
                self.fields['catalog_limit'] = forms.IntegerField(
                    required=False,
                    min_value=1,
                    max_value=24,
                    label='Max catalog items',
                    help_text='For hero chips, teams, fixtures, leagues, etc. (stored in extra.limit).',
                )
                if extra.get('limit'):
                    self.fields['catalog_limit'].initial = extra.get('limit')
                self.fields['catalog_limit_per_tab'] = forms.IntegerField(
                    required=False,
                    min_value=1,
                    max_value=24,
                    label='Max items per tab',
                    help_text='For tabbed sections (extra.limit_per_tab).',
                )
                if extra.get('limit_per_tab'):
                    self.fields['catalog_limit_per_tab'].initial = extra.get('limit_per_tab')
                if self.event_display_enabled:
                    self.fields.pop('catalog_limit', None)
                    self.fields.pop('catalog_limit_per_tab', None)
            if section_key == 'tournaments':
                self.fields['accordion_label'] = forms.CharField(
                    required=False,
                    max_length=128,
                    label='Accordion title',
                    help_text='Sidebar accordion label (e.g. Tournaments).',
                )
                self.fields['accordion_label'].initial = extra.get('accordion_label', 'Tournaments')
        if section_key == 'reviews' and is_managed_section_page and not is_auth_page:
            self.fields['reviews_rating'] = forms.CharField(required=False, max_length=16, label='Rating line')
            self.fields['reviews_count'] = forms.CharField(required=False, max_length=32, label='Review count')
            self.fields['reviews_source'] = forms.CharField(required=False, max_length=64, label='Reviews source label')
            self.fields['reviews_rating'].initial = extra.get('rating', '')
            self.fields['reviews_count'].initial = extra.get('review_count', '')
            self.fields['reviews_source'].initial = extra.get('source', 'Trustpilot')
        if section_key == 'stats' and is_homepage:
            self.fields['stats_trust_kicker'] = forms.CharField(
                required=False,
                max_length=128,
                label='Trust badge',
                help_text='Green pill beside the stats heading on the live homepage (extra.kicker).',
                initial=extra.get('kicker', ''),
            )
        self._has_sidecards = extra.get('layout') == 'confidence_with_sidecards' or isinstance(extra.get('sidecards'), list)
        if self._has_sidecards:
            self._add_sidecard_fields(extra)
        self._offers_side_photo = section_offers_side_photo(section_key, self.page)
        if self._offers_side_photo:
            self._add_side_photo_fields(extra)
        is_sports_category_page = bool(self.page and (self.page.extra or {}).get('entity_kind') == 'sports_category')
        if is_sports_category_page and section_key == 'why-us' and 'background_image_url' in self.fields:
            self.fields['background_image_url'].label = 'Parallax background image'
            self.fields['background_image_url'].help_text = (
                'Full-width photo behind the benefit cards. It stays fixed while the page scrolls (parallax), '
                'under a dark overlay so the white text stays readable. Leave empty to use the default photo. '
                'On phones the photo scrolls normally.'
            )
        is_venue_page = bool(self.page and (self.page.extra or {}).get('entity_kind') == 'venue')
        if is_homepage and section_key == 'brand-story':
            self._add_brand_story_fields(extra)
        if is_homepage and section_key == 'marketplace':
            self._add_marketplace_image_fields(extra)

        if is_venue_page and section_key == 'seating-map' and 'background_image_url' in self.fields:
            # This "background" is the venue's seating map (see cms/venue_seat_map.py).
            self.fields['background_image_url'].label = 'Seating map URL'
            self.fields['background_image_url'].help_text = (
                "Your own seating map for this venue; it replaces the SeatsBrokers map on the seating plan "
                "page. Leave empty to use the SeatsBrokers map. A file other venues also use is ignored."
            )
            if 'background_image_url_upload' in self.fields:
                self.fields['background_image_url_upload'].label = 'Upload seating map'
                self.fields['background_image_url_upload'].help_text = (
                    'SVG preferred (PNG or JPG also work). Replaces the URL above when you save. Blocks are '
                    'coloured by seat category when the SVG uses the SeatsBrokers data-section names.'
                )

    def _add_marketplace_image_fields(self, extra: dict) -> None:
        from dashboard.templatetags.cms_preview import MARKETPLACE_IMAGE_SLOTS

        images = extra.get('images') if isinstance(extra.get('images'), dict) else {}
        upload_fields = list(self.cms_image_upload_fields)
        for key, label in MARKETPLACE_IMAGE_SLOTS:
            field_name = f'marketplace_image_{key}'
            self.fields[field_name] = forms.CharField(
                required=False,
                max_length=1024,
                label=f'{label} image',
                help_text='Optional promo tile (stored in extra.images). Shown in the section preview below the CTA card.',
                initial=(images.get(key) or '').strip(),
            )
            upload_fields.append(field_name)
        self.cms_image_upload_fields = tuple(upload_fields)

    def _add_brand_story_fields(self, extra: dict) -> None:
        from dashboard.templatetags.cms_preview import BRAND_STORY_MOSAIC_SLOTS

        mosaic = extra.get('mosaic') if isinstance(extra.get('mosaic'), dict) else {}
        badges = extra.get('badges') if isinstance(extra.get('badges'), list) else []
        self.fields['brand_badges'] = forms.CharField(
            required=False,
            widget=forms.Textarea(attrs={'rows': 2}),
            label='Trust badges',
            help_text='Comma-separated labels under the story (same as the live homepage).',
            initial=', '.join(str(label).strip() for label in badges if str(label).strip()),
        )
        upload_fields = list(self.cms_image_upload_fields)
        for key, label, _css in BRAND_STORY_MOSAIC_SLOTS:
            field_name = f'mosaic_image_{key}'
            self.fields[field_name] = forms.CharField(
                required=False,
                max_length=1024,
                label=label,
                help_text='Image URL or upload below. Keys match extra.mosaic on the storefront API.',
                initial=(mosaic.get(key) or '').strip(),
            )
            upload_fields.append(field_name)
        self.cms_image_upload_fields = tuple(upload_fields)

    def _add_side_photo_fields(self, extra: dict) -> None:
        photo = extra.get('side_photo') if isinstance(extra.get('side_photo'), dict) else None
        legacy = LEGACY_SIDE_PHOTO_SECTIONS.get(self.instance.key if self.instance and self.instance.pk else '')
        if photo is None and legacy:
            # Show the photo the section displays today, so editors can see and change it.
            background = (self.instance.background_image_url or '').strip()
            own = str(extra.get('image_url') or '').strip()
            photo = {
                'image_url': (background or own) if legacy['prefer'] == 'background' else (own or background),
                'tag': extra.get(legacy['tag_key'], '') if legacy['tag_key'] else '',
                'image_alt': extra.get('image_alt', ''),
                'position': legacy['position'],
            }
        photo = photo or {}
        if legacy:
            # One photo control per section: the side photo replaces the plain background image here.
            self.fields.pop('background_image_url', None)
            self.fields.pop('background_image_url_upload', None)
        self.fields['side_photo_image'] = forms.CharField(
            required=False,
            max_length=1024,
            label='Side photo',
            initial=photo.get('image_url', ''),
            help_text=(
                'Shows a photo next to this section\'s text, like on the F1 page. Paste an image URL or '
                'upload one below. Leave empty for no side photo. When set, it is shown instead of the '
                'Background image above.'
            ),
        )
        self.fields['side_photo_tag'] = forms.CharField(
            required=False,
            max_length=64,
            label='Side photo tag',
            initial=photo.get('tag', ''),
            help_text='Short label in a white pill on the photo, e.g. "Live atmosphere" or "Race weekend". Optional.',
        )
        self.fields['side_photo_alt'] = forms.CharField(
            required=False,
            max_length=255,
            label='Side photo description (alt text)',
            initial=photo.get('image_alt', ''),
            help_text='What the photo shows, for screen readers and search engines.',
        )
        section_key = self.instance.key if self.instance and self.instance.pk else ''
        if section_key == 'faqs':
            # The FAQ photo sits under the heading, in a column that stays in view while the
            # questions scroll: the position picks that column's side; alignment doesn't apply.
            self.fields['side_photo_image'].help_text = (
                'The photo under the FAQ heading. Paste an image URL or upload one below. Leave empty for no photo.'
            )
            self.fields['side_photo_position'] = forms.ChoiceField(
                required=False,
                label='Heading and photo column',
                choices=(('left', 'Left of the questions'), ('right', 'Right of the questions')),
                initial=photo.get('position') or 'left',
                widget=forms.RadioSelect,
                help_text='The photo is hidden on phones; the heading shows above the questions.',
            )
            for name in ('side_photo_image', 'side_photo_tag', 'side_photo_alt'):
                self.fields[name].widget.attrs.setdefault('class', 'input')
            self.cms_image_upload_fields = (*self.cms_image_upload_fields, 'side_photo_image')
            self._attach_image_upload_fields()
            return
        self.fields['side_photo_position'] = forms.ChoiceField(
            required=False,
            label='Side photo position',
            choices=(('right', 'Right of the text'), ('left', 'Left of the text')),
            initial=photo.get('position') or 'right',
            widget=forms.RadioSelect,
            help_text='On phones the photo always shows below the text.',
        )
        self.fields['side_photo_align'] = forms.ChoiceField(
            required=False,
            label='Side photo alignment',
            choices=SIDE_PHOTO_ALIGN_CHOICES,
            initial=photo.get('align') or 'top',
            widget=forms.RadioSelect,
            help_text='Where the photo sits next to a long section. Top suits most sections.',
        )
        if section_key in TABLE_SECTION_KEYS:
            self.fields['side_photo_beside'] = forms.ChoiceField(
                required=False,
                label='Side photo sits next to',
                choices=SIDE_PHOTO_BESIDE_CHOICES,
                initial=photo.get('beside') or 'intro',
                widget=forms.RadioSelect,
                help_text='Which part of the section the photo is placed beside. The table keeps the full width unless it is next to the photo.',
            )
        for name in ('side_photo_image', 'side_photo_tag', 'side_photo_alt'):
            self.fields[name].widget.attrs.setdefault('class', 'input')
        self.cms_image_upload_fields = (*self.cms_image_upload_fields, 'side_photo_image')
        self._attach_image_upload_fields()

    def _clean_side_photo(self, cleaned: dict, extra: dict) -> None:
        image = (cleaned.get('side_photo_image') or '').strip()
        position = cleaned.get('side_photo_position') or 'right'
        legacy = LEGACY_SIDE_PHOTO_SECTIONS.get(self.instance.key if self.instance and self.instance.pk else '')
        if legacy:
            # The side photo is now this section's only photo: drop the old fields, and keep an
            # empty side photo (= no photo) rather than falling back to them.
            for key in ('image_url', 'image_alt', legacy['tag_key']):
                if key:
                    extra.pop(key, None)
        elif not image:
            extra.pop('side_photo', None)
            return
        extra['side_photo'] = {
            'image_url': image,
            'tag': (cleaned.get('side_photo_tag') or '').strip(),
            'image_alt': (cleaned.get('side_photo_alt') or '').strip(),
            'position': position if position in ('left', 'right') else 'right',
            'align': cleaned.get('side_photo_align') if cleaned.get('side_photo_align') in dict(SIDE_PHOTO_ALIGN_CHOICES) else 'top',
        }
        if 'side_photo_align' not in self.fields:
            extra['side_photo'].pop('align')
        if 'side_photo_beside' in self.fields:
            beside = cleaned.get('side_photo_beside')
            extra['side_photo']['beside'] = beside if beside in dict(SIDE_PHOTO_BESIDE_CHOICES) else 'intro'

    def _add_sidecard_fields(self, extra: dict) -> None:
        """Editable fields for the promo and quick-facts side cards (Data tab)."""
        cards = {
            str(card.get('key')): card
            for card in (extra.get('sidecards') or [])
            if isinstance(card, dict) and card.get('key')
        }
        for card_key, card_label, fields in SIDECARD_FORM_CARDS:
            card = cards.get(card_key, {})
            for suffix, label, kind in fields:
                name = f'sidecard_{card_key}_{suffix}'
                if kind == 'paragraphs':
                    field = forms.CharField(
                        widget=forms.Textarea(attrs={'rows': 4}),
                        help_text='Separate paragraphs with a blank line.',
                    )
                    initial = '\n\n'.join(part for part in (card.get('body'), card.get('body_secondary')) if part)
                elif kind == 'facts':
                    field = forms.CharField(
                        widget=forms.Textarea(attrs={'rows': 5}),
                        help_text='One fact per line.',
                    )
                    initial = '\n'.join(str(fact) for fact in card.get('facts') or [])
                elif kind == 'badges':
                    field = forms.CharField(
                        widget=forms.Textarea(attrs={'rows': 3}),
                        help_text='One per line: icon | text, e.g. "shield | 150% ticket guarantee". Icons: shield, ticket, check.',
                    )
                    initial = '\n'.join(
                        f"{badge.get('icon', '')} | {badge.get('label', '')}"
                        for badge in card.get('badges') or []
                        if isinstance(badge, dict)
                    )
                elif kind == 'image_url':
                    field = forms.CharField(max_length=1024, help_text='Paste an image URL or use Upload below.')
                    initial = card.get('image_url') or card.get('background_image_url') or ''
                else:
                    field = forms.CharField(max_length=512)
                    initial = card.get(kind, '')
                field.required = False
                field.label = f'{card_label}: {label}'
                field.initial = initial
                field.widget.attrs.setdefault('class', 'input')
                self.fields[name] = field
        # Upload buttons for the two card photos (handled by ImageUploadFormMixin.clean).
        self.cms_image_upload_fields = (*self.cms_image_upload_fields, 'sidecard_promo_image', 'sidecard_quick_facts_image')
        self._attach_image_upload_fields()

    def _clean_sidecards(self, cleaned: dict, extra: dict) -> None:
        """Write the side-card fields back into extra['sidecards'], keeping any other card keys."""
        existing = [card for card in (extra.get('sidecards') or []) if isinstance(card, dict)]
        by_key = {str(card.get('key')): dict(card) for card in existing if card.get('key')}
        order = [str(card.get('key')) for card in existing if card.get('key')]
        for card_key, _card_label, fields in SIDECARD_FORM_CARDS:
            card = by_key.get(card_key, {'key': card_key})
            for suffix, _label, kind in fields:
                name = f'sidecard_{card_key}_{suffix}'
                if name not in cleaned:
                    continue
                value = (cleaned.get(name) or '').strip()
                if kind == 'paragraphs':
                    paragraphs = [part.strip() for part in value.replace('\r\n', '\n').split('\n\n') if part.strip()]
                    card['body'] = paragraphs[0] if paragraphs else ''
                    card['body_secondary'] = '\n\n'.join(paragraphs[1:])
                elif kind == 'facts':
                    card['facts'] = [line.strip() for line in value.splitlines() if line.strip()]
                elif kind == 'badges':
                    badges = []
                    for line_number, line in enumerate(value.splitlines(), start=1):
                        if not line.strip():
                            continue
                        icon, _sep, label = (part.strip() for part in line.partition('|'))
                        if icon not in SIDECARD_ICONS or not label:
                            self.add_error(name, f'Line {line_number}: use "icon | text" with icon shield, ticket or check.')
                            continue
                        badges.append({'icon': icon, 'label': label})
                    card['badges'] = badges
                elif kind == 'image_url':
                    card['image_url'] = value
                    card.pop('background_image_url', None)
                else:
                    card[kind] = value
            by_key[card_key] = card
            if card_key not in order:
                order.append(card_key)
        extra['sidecards'] = [by_key[key] for key in order]
        extra['layout'] = 'confidence_with_sidecards'

    def clean(self):
        cleaned = super().clean()
        self._clean_tournament_banner(cleaned)
        extra = dict(cleaned.get('extra') or {})
        if self._faq_categories and 'faq_categories' in cleaned:
            categories = cleaned['faq_categories']
            valid = isinstance(categories, list) and bool(categories)
            seen = set()
            if valid:
                for category in categories:
                    if not isinstance(category, dict) or not isinstance(category.get('key'), str) or not category['key'].strip() or not isinstance(category.get('label'), str) or not category['label'].strip() or category['key'] in seen:
                        valid = False
                        break
                    if not isinstance(category.get('sort_order', 0), int) or category.get('icon', 'ticket') not in ('ticket', 'wallet', 'seating', 'info', 'headphones'):
                        valid = False
                        break
                    seen.add(category['key'])
            if valid:
                extra['categories'] = categories
            else:
                self.add_error('faq_categories', 'Provide categories with unique non-empty keys, labels, supported icons and integer sort_order values.')
        heading_tag = cleaned.get('heading_tag') or 'h2'
        subheading_tag = cleaned.get('subheading_tag') or 'h3'
        if heading_tag not in dict(HEADING_TAG_CHOICES):
            heading_tag = 'h2'
        if subheading_tag not in dict(HEADING_TAG_CHOICES):
            subheading_tag = 'h3'
        extra['heading_tag'] = heading_tag
        extra['subheading_tag'] = subheading_tag
        key = cleaned.get('key') or (self.instance.key if self.instance else '')
        hero_role = section_is_hero_role(
            key,
            self.page,
            self.instance if self.instance and self.instance.pk else None,
        )
        if getattr(self, '_blog_hero', False) and 'blog_show_search' in cleaned:
            extra['show_search'] = bool(cleaned.get('blog_show_search'))
        if getattr(self, '_blog_articles', False):
            if 'search_placeholder' in cleaned:
                extra['search_placeholder'] = cleaned.get('search_placeholder') or ''
            if 'blog_per_page' in cleaned:
                extra['per_page'] = int(cleaned.get('blog_per_page') or 9)
            if 'blog_categories' in cleaned:
                categories = cleaned.get('blog_categories') or []
                if not isinstance(categories, list):
                    self.add_error('blog_categories', 'Provide a JSON list of topics.')
                else:
                    cleaned_cats: list[dict] | None = []
                    for category in categories:
                        if not isinstance(category, dict) or not str(category.get('label') or '').strip():
                            self.add_error('blog_categories', 'Each topic needs a label.')
                            cleaned_cats = None
                            break
                        slug = str(category.get('slug') or '').strip()
                        href = str(category.get('href') or '').strip()
                        cleaned_cats.append(
                            {
                                'label': str(category['label']).strip(),
                                'slug': slug,
                                'href': href or (f'/blog/topic/{slug}' if slug else '/blog'),
                            }
                        )
                    if cleaned_cats is not None:
                        extra['categories'] = cleaned_cats
        if getattr(self, '_blog_newsletter', False) and 'newsletter_placeholder' in cleaned:
            extra['placeholder'] = cleaned.get('newsletter_placeholder') or ''
        if hero_role:
            if 'search_placeholder' in cleaned:
                extra['search_placeholder'] = cleaned.get('search_placeholder') or ''
            if 'search_endpoint' in cleaned:
                value = (cleaned.get('search_endpoint') or '').strip()
                if value:
                    extra['search_endpoint'] = value
                else:
                    extra.pop('search_endpoint', None)
            if 'trust_line' in cleaned:
                extra['trust_line'] = cleaned.get('trust_line') or ''
        if key == 'brand-strip':
            for field in ('trustpilot_rating', 'whatsapp_label', 'whatsapp_href', 'column_heading_tag'):
                if field in cleaned:
                    extra[field] = cleaned.get(field) or ''
        for field_key in getattr(self, '_auth_copy_keys', []):
            if field_key in cleaned:
                extra[field_key] = cleaned.get(field_key) or ''
        if key in AUTH_MODAL_COPY_FIELDS:
            extra['modal'] = 'forgot_password' if key == 'forgot-password' else key
        if 'fixture_sidebar' in cleaned:
            sidebar = cleaned['fixture_sidebar'] or {}
            if not isinstance(sidebar, dict):
                self.add_error('fixture_sidebar', 'Enter a JSON object for the sidebar copy.')
            else:
                extra['fixture_sidebar'] = sidebar
        if 'reference_category_cards' in cleaned:
            cards = cleaned['reference_category_cards'] or []
            if not isinstance(cards, list) or any(not isinstance(card, dict) or not card.get('title') for card in cards):
                self.add_error('reference_category_cards', 'Enter a list of cards, each with a title.')
            else:
                extra['category_cards'] = cards
        for badge_field in ('performer_badge_ids', 'tournament_badge_ids', 'hero_tournament_ids'):
            if badge_field in cleaned:
                extra[badge_field] = [str(row.pk) for row in cleaned[badge_field]]
        for field in ('hero_badge_ids', 'show_ticket_total'):
            if field in cleaned:
                extra[field] = cleaned[field]
        if 'hero_badge_order' in cleaned:
            extra['hero_badge_order'] = [name.strip() for name in cleaned['hero_badge_order'].splitlines() if name.strip()]
        if 'hero_tournament_ids' in cleaned:
            previous = set(str(pk) for pk in (self.instance.extra or {}).get('hero_tournament_ids', []))
            selected = extra.get('hero_tournament_ids', [])
            badges = list(extra.get('hero_badge_ids') or [])
            badges = [badge for badge in badges if not badge.startswith('hero-tournament-') or badge.removeprefix('hero-tournament-') in selected]
            badges.extend('hero-tournament-' + pk for pk in selected if pk not in previous)
            extra['hero_badge_ids'] = list(dict.fromkeys(badges))
        if 'reference_category_ids' in cleaned:
            extra['category_ids'] = [str(row.pk) for row in cleaned['reference_category_ids']]
        if 'reference_tournament_ids' in cleaned:
            extra['tournament_ids'] = [str(row.pk) for row in cleaned['reference_tournament_ids']]
            if len(extra['tournament_ids']) > 4:
                self.add_error('reference_tournament_ids', 'Choose a maximum of four league cards.')
            panels = dict(extra.get('league_panels') or {})
            for identity, prefix in getattr(self, '_league_panel_fields', []):
                panel = dict(panels.get(identity) or {})
                for key in ('heading', 'cta_label', 'background'):
                    panel[key] = cleaned.get(prefix + key, '')
                links = []
                for line in cleaned.get(prefix + 'teams', '').splitlines():
                    if not line.strip():
                        continue
                    name, separator, href = line.partition('|')
                    href = href.strip()
                    if not separator or not name.strip() or not href.startswith('/') or href.startswith('//'):
                        self.add_error(prefix + 'teams', 'Use Name | /page-path for each link.')
                        break
                    links.append({'name': name.strip(), 'href': href, 'image': ''})
                if links:
                    panel['teams'] = links
                else:
                    panel.pop('teams', None)
                panels[identity] = panel
            extra['league_panels'] = panels

        if 'preferred_teams' in cleaned:
            extra['preferred_teams'] = [name.strip() for name in cleaned['preferred_teams'].splitlines() if name.strip()]
        if 'tournament_filter_ids' in cleaned:
            extra['tournament_filter_ids'] = [str(row.pk) for row in cleaned['tournament_filter_ids']]
        if 'section_tabs' in cleaned:
            raw = (cleaned.get('section_tabs') or '').strip()
            tabs = [part.strip() for part in raw.split(',') if part.strip()]
            if tabs:
                extra['tabs'] = tabs
            else:
                extra.pop('tabs', None)
                extra.pop('items_by_tab', None)
        role_key = catalog_section_role_key(
            key,
            self.page,
            self.instance if self.instance and self.instance.pk else None,
        )
        pending_extra = cleaned.get('extra') or {}
        if pending_extra.get('template_key'):
            role_key = str(pending_extra['template_key'])
        elif (
            self.page
            and (self.page.extra or {}).get('entity_kind') in ('team', 'tournament')
            and self.instance
            and self.instance.pk
            and key != (self.instance.key or '')
        ):
            from cms.pages.catalogs.team_entity import TEAM_ENTITY_SECTION_KEYS
            from cms.pages.catalogs.tournament_entity import TOURNAMENT_ENTITY_SECTION_KEYS

            old_key = self.instance.key or ''
            entity_kind = (self.page.extra or {}).get('entity_kind')
            template_keys = (
                TEAM_ENTITY_SECTION_KEYS
                if entity_kind == 'team'
                else TOURNAMENT_ENTITY_SECTION_KEYS
            )
            if old_key in template_keys:
                role_key = old_key
        if 'items_data_source' in cleaned and section_offers_catalog_list_controls(
            role_key,
            self.page,
            self.instance if self.instance and self.instance.pk else None,
        ):
            mode = cleaned.get('items_data_source') or 'catalog'
            if mode == 'cms':
                extra['source'] = 'cms'
            else:
                extra['source'] = 'catalog'
        if 'highlight_event_ids' in cleaned:
            extra['event_ids'] = list(dict.fromkeys(line.strip() for line in cleaned['highlight_event_ids'].splitlines() if line.strip()))
            for field, target in (('highlight_limit', 'limit'), ('highlight_layout', 'card_layout'), ('highlight_theme', 'card_theme'), ('highlight_cta', 'card_cta_label')):
                if field in cleaned:
                    extra[target] = cleaned[field]
            if 'highlight_cta_ar' in cleaned:
                translations = dict(extra.get('i18n') or {})
                translations['ar'] = {**(translations.get('ar') or {}), 'card_cta_label': cleaned['highlight_cta_ar']}
                extra['i18n'] = translations
        if 'catalog_limit' in cleaned and cleaned.get('catalog_limit'):
            extra['limit'] = int(cleaned['catalog_limit'])
        if 'catalog_limit_per_tab' in cleaned and cleaned.get('catalog_limit_per_tab'):
            extra['limit_per_tab'] = int(cleaned['catalog_limit_per_tab'])
        if 'accordion_label' in cleaned:
            value = (cleaned.get('accordion_label') or '').strip()
            if value:
                extra['accordion_label'] = value
        if key == 'marketplace':
            from dashboard.templatetags.cms_preview import MARKETPLACE_IMAGE_SLOTS

            images = dict(extra.get('images') or {})
            for image_key, _label in MARKETPLACE_IMAGE_SLOTS:
                field_name = f'marketplace_image_{image_key}'
                if field_name in cleaned:
                    value = (cleaned.get(field_name) or '').strip()
                    if value:
                        images[image_key] = value
            extra['images'] = images
        if key == 'brand-story':
            from dashboard.templatetags.cms_preview import BRAND_STORY_MOSAIC_SLOTS

            mosaic = dict(extra.get('mosaic') or {})
            for mosaic_key, _label, _css in BRAND_STORY_MOSAIC_SLOTS:
                field_name = f'mosaic_image_{mosaic_key}'
                if field_name in cleaned:
                    value = (cleaned.get(field_name) or '').strip()
                    mosaic[mosaic_key] = value
            extra['mosaic'] = mosaic
            if 'brand_badges' in cleaned:
                raw = cleaned.get('brand_badges') or ''
                extra['badges'] = [
                    part.strip() for part in raw.replace('\n', ',').split(',') if part.strip()
                ]
        if key == 'reviews':
            if 'reviews_rating' in cleaned:
                extra['rating'] = cleaned.get('reviews_rating') or ''
            if 'reviews_count' in cleaned:
                extra['review_count'] = cleaned.get('reviews_count') or ''
            if 'reviews_source' in cleaned:
                value = (cleaned.get('reviews_source') or '').strip()
                if value:
                    extra['source'] = value
                extra['content_source'] = 'cms'
        if key == 'stats' and 'stats_trust_kicker' in cleaned:
            value = (cleaned.get('stats_trust_kicker') or '').strip()
            if value:
                extra['kicker'] = value
            else:
                extra.pop('kicker', None)
        if getattr(self, '_has_sidecards', False):
            self._clean_sidecards(cleaned, extra)
        if getattr(self, '_offers_side_photo', False):
            self._clean_side_photo(cleaned, extra)
        if 'inline_images' in cleaned:
            parsed: dict[int, list[dict[str, str]]] = {}
            for line_number, line in enumerate((cleaned.get('inline_images') or '').splitlines(), start=1):
                if not line.strip():
                    continue
                parts = [part.strip() for part in line.split('|', 2)]
                if len(parts) < 2:
                    raise forms.ValidationError({'inline_images': f'Line {line_number} must use: position | image URL | alt text.'})
                try:
                    position = int(parts[0])
                except ValueError as exc:
                    raise forms.ValidationError({'inline_images': f'Line {line_number} needs a whole-number text-block position.'}) from exc
                image_url = parts[1]
                parsed_url = urlsplit(image_url)
                if position < 0 or not image_url or (parsed_url.scheme and parsed_url.scheme not in ('http', 'https')):
                    raise forms.ValidationError({'inline_images': f'Line {line_number} needs a valid HTTP(S) or site-relative image URL and a non-negative position.'})
                parsed.setdefault(position, []).append({'type': 'image', 'url': image_url, 'alt': parts[2] if len(parts) > 2 else ''})
            current = extra.get('blocks') if isinstance(extra.get('blocks'), list) else []
            text_blocks = [block for block in current if isinstance(block, dict) and block.get('type') != 'image']
            rebuilt = []
            for position in range(len(text_blocks) + 1):
                rebuilt.extend(parsed.get(position, []))
                if position < len(text_blocks):
                    rebuilt.append(text_blocks[position])
            extra['blocks'] = rebuilt
        content_format = cleaned.get('content_format') or ('text' if not self.instance.pk else '')
        if content_format:
            extra = apply_section_format(extra, content_format, cleaned.get('body', ''), cleaned.get('background_image_url', ''))
        if self.add_prefix('content_blocks') in self.data and 'content_blocks' in cleaned:
            from cms.rich_text import sanitize_rich_text, rich_text_to_plain_text
            blocks = cleaned.get('content_blocks') or []
            if not isinstance(blocks, list) or any(not isinstance(block, dict) for block in blocks):
                raise forms.ValidationError({'content_blocks': 'Content must be a list of blocks.'})
            validated = []
            for block in blocks:
                block = dict(block)
                kind = block.get('type')
                if kind in ('paragraph', 'text'):
                    block['html'] = sanitize_rich_text(block.get('html', block.get('text', '')))
                    block['text'] = rich_text_to_plain_text(block['html'])
                elif kind in ('image', 'button'):
                    field = 'url' if kind == 'image' else 'href'
                    value = str(block.get(field) or '').strip()
                    try:
                        parts = urlsplit(value)
                        valid = (value.startswith('/') and not value.startswith('//')) or (parts.scheme in ('http', 'https') and bool(parts.netloc))
                    except ValueError:
                        valid = False
                    if not valid or '\\' in value or any(ord(c) < 32 for c in value):
                        raise forms.ValidationError({'content_blocks': 'Image and button links must be HTTP(S) URLs or site paths.'})
                    block = {'type': kind, field: value, 'alt' if kind == 'image' else 'label': str(block.get('alt' if kind == 'image' else 'label') or '')}
                elif kind == 'table':
                    head = block.get('head') or []
                    rows = block.get('rows') or []
                    if not isinstance(head, list) or not isinstance(rows, list):
                        raise forms.ValidationError({'content_blocks': 'Table blocks need head and rows lists.'})
                    head = [rich_text_to_plain_text(str(cell or '')) for cell in head]
                    rows = [[rich_text_to_plain_text(str(cell or '')) for cell in row] for row in rows if isinstance(row, list)]
                    if any(head) and (not rows or rows[0] != head):
                        rows.insert(0, head)
                    block = {'type': 'table', 'head': [], 'rows': rows}
                elif block not in self._original_content_blocks:
                    raise forms.ValidationError({'content_blocks': 'Unsupported content block. Reload the editor and try again.'})
                validated.append(block)
            extra['blocks'] = validated
            extra.pop('body_html', None)
            cleaned['body'] = '\n\n'.join(str(block.get('text') or '') for block in validated if block.get('text'))
            extra['content_source'] = 'cms'
        for key in self._storefront_text_fields:
            field = 'storefront_' + key
            if field in self.data:
                extra[key] = cleaned.get(field, '')
        if 'storefront_points' in self.fields and 'storefront_points' in self.data:
            extra['points'] = [line.strip() for line in cleaned.get('storefront_points', '').splitlines() if line.strip()]
        if 'storefront_trustpilot' in self.fields and any(str(key).startswith('storefront_') for key in self.data):
            extra['show_trustpilot'] = bool(cleaned.get('storefront_trustpilot'))
        cleaned['extra'] = extra
        return cleaned

    def save(self, commit=True):
        section = super().save(commit=False)
        if self.page:
            section.page = self.page
        entity_kind = (self.page.extra or {}).get('entity_kind') if self.page else None
        if self.page and entity_kind in ('team', 'tournament'):
            from cms.pages.catalogs.team_entity import TEAM_ENTITY_SECTION_KEYS
            from cms.pages.catalogs.tournament_entity import TOURNAMENT_ENTITY_SECTION_KEYS

            template_keys = (
                TEAM_ENTITY_SECTION_KEYS
                if entity_kind == 'team'
                else TOURNAMENT_ENTITY_SECTION_KEYS
            )
            extra = dict(section.extra or {})
            if section.pk:
                prior = PageSection.objects.filter(pk=section.pk).values('key', 'extra').first()
                if prior:
                    old_key = prior['key']
                    old_extra = prior.get('extra') or {}
                    if not extra.get('template_key'):
                        if old_extra.get('template_key'):
                            extra['template_key'] = old_extra['template_key']
                        elif old_key in template_keys and section.key != old_key:
                            extra['template_key'] = old_key
            if not extra.get('template_key') and (section.key or '') in template_keys:
                extra['template_key'] = section.key
            section.extra = extra
        if not section.sort_order:
            section.sort_order = next_sort_order(PageSection.objects.filter(page=section.page))
        raw_key = (section.key or '').strip()
        if raw_key:
            section.key = unique_slug(
                PageSection.objects.filter(page=section.page),
                raw_key,
                section,
                field='key',
            )
        elif section.heading:
            section.key = unique_slug(
                PageSection.objects.filter(page=section.page),
                section.heading,
                section,
                field='key',
            )
        bg = (self.cleaned_data.get('background_image_url') or '').strip()
        if 'background_image_url' in self.cleaned_data:
            extra = dict(section.extra or {})
            if bg != str(self.initial.get('background_image_url') or '').strip():
                extra.pop('image_credit', None)
                extra.pop('image_import', None)
            if bg:
                extra['background_image'] = bg
                extra['bg_image'] = bg
            else:
                extra.pop('background_image', None)
                extra.pop('bg_image', None)
            section.extra = extra
        self.apply_table_html(section)
        preserve_section_extra(section)
        section.extra = self._apply_tournament_banner(dict(section.extra or {}))
        self.apply_fixture_pricing_mode(section)
        if 'submission_enabled' in self.fields:
            section.extra = {**(section.extra or {}),
                'submission_enabled': self.cleaned_data['submission_enabled'],
                'submit_endpoint': '/api/contact-us/', 'submit_method': 'POST'}
        if commit:
            section.save()
            section.page.save(update_fields=['updated_at'])
        return section


class SectionItemForm(TableHTMLMixin, ImageUploadFormMixin, JSONExtraMixin, forms.ModelForm):
    cms_image_upload_fields = ('image_url', 'bg_image')

    extra = forms.JSONField(required=False, widget=forms.Textarea, initial=dict)

    class Meta:
        model = SectionItem
        fields = (
            'title',
            'subtitle',
            'body',
            'slug',
            'href',
            'image_url',
            'bg_image',
            'badge',
            'is_visible',
            'sort_order',
            'extra',
        )

    def __init__(self, *args, section=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.section = section
        _style(self)
        self.fields['extra'].help_text = 'JSON for price, date, venue, author, event_count, etc.'
        self.fields['href'].label = 'Storefront URL path'
        self.fields['href'].help_text = 'Use a path such as /premier-league-tickets. The storefront adds /en.'
        if self.instance and self.instance.href:
            from cms.pages.entity_storefront_href import normalize_storefront_href

            self.initial['href'] = normalize_storefront_href(self.instance.href)
        self._tabbed_section = False
        self._featured_event_fields = False
        self._review_item_fields = False
        self._stat_item_fields = False
        extra = dict(self.instance.extra or {}) if self.instance else {}
        self.fields['featured'] = forms.BooleanField(
            required=False, initial=bool(extra.get('featured')), label='Featured card',
            help_text='Show the featured badge on this card. Visibility and tab are managed separately.',
        )
        field_order = list(self.fields)
        field_order.remove('featured')
        field_order.insert(field_order.index('is_visible'), 'featured')
        self.order_fields(field_order)
        self._faq_item = bool(section and section.page.slug == 'faqs' and section.key == 'faqs')
        self._blog_update_item = bool(section and section.page.slug == 'blog' and section.key == 'updates')
        if self._blog_update_item:
            self.fields['update_variant'] = forms.ChoiceField(
                label='Button style',
                choices=(('whatsapp', 'WhatsApp'), ('google', 'Google'), ('default', 'Default')),
                required=False,
                initial=extra.get('variant') or 'default',
                help_text='Colour of this update strip button on /blog.',
            )
            self.fields['title'].label = 'Button label'
            self.fields['href'].label = 'Button link'
        if self._faq_item:
            categories = (section.extra or {}).get('categories', [])
            choices = [(c['key'], c['label']) for c in categories if isinstance(c, dict) and c.get('key') and c.get('label')]
            self.fields['faq_category'] = forms.ChoiceField(
                label='FAQ category', choices=choices, required=True,
                initial=extra.get('category', ''), help_text='Sidebar category where this question appears.',
            )
            self.fields['title'].label = 'Question'
            self.fields['body'].label = 'Answer'
        if section and section.key == 'teams':
            self.fields['extra_logo_url'] = forms.URLField(
                required=False,
                max_length=1024,
                label='Team logo URL (extra)',
                help_text='Optional logo in item extra (homepage teams grid).',
            )
            self.fields['extra_logo_url'].initial = extra.get('logo_url', '')
            self.cms_image_upload_fields = ('image_url', 'extra_logo_url', 'bg_image')
            self._attach_image_upload_fields()
            if 'bg_image' in self.fields:
                self.fields['bg_image'].label = 'Card background image'
                self.fields['bg_image'].help_text = (
                    'Optional override for this card. Team-wide backgrounds are set under Performers (catalog).'
                )
        if section and section.key == 'popular-competitions':
            if 'bg_image' in self.fields:
                self.fields['bg_image'].label = 'Card background image'
                self.fields['bg_image'].help_text = (
                    'Background photo for this competition card (synced to homepage and all hub APIs).'
                )
            if 'image_url' in self.fields:
                self.fields['image_url'].label = 'Logo URL (optional)'
        if section and section.key == 'teams':
            if 'bg_image' in self.fields:
                self.fields['bg_image'].label = 'Card background image'
                self.fields['bg_image'].help_text = (
                    'Background for this club card (synced to homepage, hubs, and /api/cms/popular-teams/).'
                )
            if 'image_url' in self.fields:
                self.fields['image_url'].label = 'Club logo URL (optional)'

        if section:
            from cms.section_tabs import section_destination_tabs

            tabs = section_destination_tabs(section)
            if tabs:
                self._tabbed_section = True
                self._section_tabs = tabs
                choices = [(tab, tab) for tab in tabs]
                if len(tabs) > 1:
                    choices.insert(0, ('__all__', 'All tabs (' + ', '.join(tabs) + ')'))
                self.fields['content_tab'] = forms.ChoiceField(
                    choices=choices,
                    label='Show in',
                    help_text='Choose one tab, or all tabs so this card appears in each.',
                )
                saved_tabs = [str(label).strip() for label in (extra.get('tabs') or []) if str(label).strip()]
                if saved_tabs and set(tabs).issubset(set(saved_tabs)):
                    self.fields['content_tab'].initial = '__all__'
                else:
                    self.fields['content_tab'].initial = extra.get('tab') or tabs[0]
            if section.key == 'reviews':
                self._review_item_fields = True
                self.fields['review_author'] = forms.CharField(required=False, max_length=128, label='Author')
                self.fields['review_country'] = forms.CharField(required=False, max_length=8, label='Country code')
                self.fields['review_date'] = forms.CharField(required=False, max_length=64, label='Review date')
                self.fields['review_stars'] = forms.ChoiceField(
                    required=False,
                    choices=[('', '—')] + [(str(n), f'{n} stars') for n in range(5, 0, -1)],
                    label='Star rating',
                    help_text='Per-review score (1–5), exposed in API as extra.review_stars.',
                )
                self.fields['review_author'].initial = extra.get('author', '')
                self.fields['review_country'].initial = extra.get('country', '')
                self.fields['review_date'].initial = extra.get('date', '')
                self.fields['review_stars'].initial = extra.get('review_stars', '')
            if section.key == 'stats':
                self._stat_item_fields = True
                self.fields['title'].label = 'Stat label'
                self.fields['body'].label = 'Detail line'
                self.fields['stat_value'] = forms.CharField(
                    required=False,
                    max_length=32,
                    label='Stat number',
                    help_text='Large number on the card (stored as extra.value, e.g. 2196+).',
                )
                self.fields['stat_value'].initial = extra.get('value', '')
            if section.key == 'featured-events':
                self._featured_event_fields = True
                self.fields['event_date'] = forms.CharField(
                    required=False,
                    max_length=128,
                    label='Date / time line',
                )
                self.fields['event_venue'] = forms.CharField(
                    required=False,
                    max_length=255,
                    label='Venue line',
                )
                self.fields['event_price'] = forms.CharField(
                    required=False,
                    max_length=64,
                    label='Price line',
                )
                self.fields['event_date'].initial = extra.get('date', '')
                self.fields['event_venue'].initial = extra.get('venue', '')
                self.fields['event_price'].initial = extra.get('price', '')

    def clean_href(self):
        from cms.pages.entity_storefront_href import normalize_storefront_href

        return normalize_storefront_href(self.cleaned_data.get('href', ''))

    def clean(self):
        cleaned = super().clean()
        extra = dict(cleaned.get('extra') or {})
        extra['featured'] = bool(cleaned.get('featured'))
        if getattr(self, '_blog_update_item', False) and 'update_variant' in cleaned:
            extra['variant'] = cleaned.get('update_variant') or 'default'
        if self._faq_item and cleaned.get('faq_category'):
            extra['category'] = cleaned['faq_category']
        if self._tabbed_section and 'content_tab' in cleaned:
            tab = cleaned.get('content_tab') or ''
            section_tabs = list(getattr(self, '_section_tabs', []) or [])
            if tab == '__all__' and section_tabs:
                extra['tab'] = section_tabs[0]
                extra['tabs'] = section_tabs
                cleaned['badge'] = 'All'
            elif tab:
                extra['tab'] = tab
                extra.pop('tabs', None)
                cleaned['badge'] = tab
        if getattr(self, '_stat_item_fields', False) and 'stat_value' in cleaned:
            extra['value'] = (cleaned.get('stat_value') or '').strip()
        if self._featured_event_fields:
            for field, key in (
                ('event_date', 'date'),
                ('event_venue', 'venue'),
                ('event_price', 'price'),
            ):
                if field in cleaned:
                    extra[key] = cleaned.get(field) or ''
        if self._review_item_fields:
            for field, key in (
                ('review_author', 'author'),
                ('review_country', 'country'),
                ('review_date', 'date'),
                ('review_stars', 'review_stars'),
            ):
                if field in cleaned:
                    value = cleaned.get(field)
                    if value is not None:
                        extra[key] = str(value).strip()
        if 'extra_logo_url' in cleaned:
            value = (cleaned.get('extra_logo_url') or '').strip()
            if value:
                extra['logo_url'] = value
            else:
                extra.pop('logo_url', None)
        bg = (cleaned.get('bg_image') or '').strip()
        if bg:
            extra['bg_image'] = bg
            extra['background_image'] = bg
            extra['bg_image_source'] = 'cms'
        elif 'bg_image' in self.data:
            extra.pop('bg_image', None)
            extra.pop('background_image', None)
            extra.pop('bg_image_source', None)
        cleaned['extra'] = extra
        return cleaned

    def save(self, commit=True):
        item = super().save(commit=False)
        if self.section:
            item.section = self.section
        if not item.sort_order:
            item.sort_order = next_sort_order(item.siblings())
        if item.slug:
            item.slug = unique_slug(SectionItem.objects.filter(section=item.section), item.slug, item)
        self.apply_table_html(item)
        preserve_section_item_extra(item)
        if commit:
            item.save()
            if 'href' in self.changed_data:
                extra = item.extra or {}
                entity_type = str(extra.get('entity_type') or '').strip()
                entity_id = str(extra.get('catalog_entity_id') or extra.get('entity_id') or '').strip()
                catalog_id = entity_id if entity_type == 'tournament' else ''
                if entity_type == 'competition':
                    from api.models import Tournament

                    catalog_id = str(Tournament.objects.filter(tournament_name__iexact=item.title).values_list('pk', flat=True).first() or '')
                if catalog_id:
                    from cms.pages.entity_storefront_href import sync_storefront_href_to_catalog_row

                    sync_storefront_href_to_catalog_row(
                        entity_kind='tournament', catalog_id=catalog_id, storefront_href=item.href,
                    )
        return item


class SportsNavigationForm(forms.Form):
    action = forms.ChoiceField(choices=[(v, v) for v in ('add', 'edit', 'remove', 'restore', 'reorder', 'reset_order', 'bulk_remove', 'bulk_add')])
    key = forms.CharField(required=False, max_length=512)
    parent = forms.CharField(required=False, max_length=512)
    label = forms.CharField(required=False, max_length=255)
    href = forms.CharField(required=False, max_length=1024)
    entity_type = forms.ChoiceField(required=False, choices=[(v, v) for v in ('category', 'tournament', 'event', 'team', 'performer', 'link')])
    order = forms.JSONField(required=False)

    def clean(self):
        from django.core.validators import URLValidator
        cleaned = super().clean()
        if cleaned.get('action') in ('add', 'edit'):
            if not cleaned.get('label'):
                self.add_error('label', 'Enter a display name.')
            href = cleaned.get('href', '')
            if not href or '\\' in href or any(ord(c) < 32 for c in href):
                self.add_error('href', 'Enter a valid destination.')
            elif not (href.startswith('/') and not href.startswith('//')):
                try:
                    URLValidator(schemes=['http', 'https'])(href)
                except forms.ValidationError:
                    self.add_error('href', 'Use a site path or an http/https URL.')
        return cleaned


class TournamentContentForm(TournamentBannerFieldsMixin, FixturePricingFormMixin, TableHTMLMixin, ImageUploadFormMixin, forms.ModelForm):
    """Small authoring form: retain structured source copy without exposing JSON."""
    cms_image_upload_fields = ('background_image_url',)
    revision = forms.CharField(required=False, widget=forms.HiddenInput)
    additional_text_blocks = forms.CharField(required=False, max_length=300000, widget=forms.HiddenInput)

    class Meta:
        model = PageSection
        fields = ('heading', 'subheading', 'body', 'cta_label', 'cta_href', 'background_image_url', 'is_visible')
        widgets = {'body': forms.Textarea(attrs={'rows': 12})}
        labels = {'heading': 'Section title', 'body': 'Content', 'cta_label': 'Button text',
                  'cta_href': 'Button link', 'background_image_url': 'Background image URL',
                  'is_visible': 'Show this section on the website'}

    def __init__(self, *args, page, **kwargs):
        from copy import deepcopy
        super().__init__(*args, **kwargs)
        self.page = page
        if page.slug == 'contact-us' and self.instance.key == 'contact-form':
            self.fields['submission_enabled'] = forms.BooleanField(
                required=False, label='Enable submissions',
                initial=(self.instance.extra or {}).get('submission_enabled', False),
                help_text='Allow visitors to send Contact Us enquiries. Uncheck to stop new submissions.')
        self.instance.page = page
        self.rich_text_enabled = (
            page.page_type == SitePage.TYPE_ENTITY_DETAIL
            and (page.extra or {}).get('entity_kind') in ('tournament', 'team')
        )
        self.blocks = deepcopy((self.instance.extra or {}).get('blocks') or [])
        from cms.rich_text import sanitize_rich_text

        if self.rich_text_enabled:
            for block in self.blocks:
                if block.get('type') != 'table' and block.get('html'):
                    block['html'] = sanitize_rich_text(block['html'])
        if not self.is_bound or self.add_prefix('table_html') in self.data:
            self.blocks = [block for block in self.blocks if block.get('source') != 'admin_table_html']
        self.fields['revision'].initial = self.instance.updated_at.isoformat() if self.instance.pk else ''
        self.fields['additional_text_blocks'].initial = '[]'
        self.fields['heading'].required = not bool(self.instance.pk)
        if self.rich_text_enabled:
            self.fields['body'].widget.attrs.update({'data-rich-text': '', 'rows': 5})
            if (self.instance.extra or {}).get('body_html'):
                self.initial['body'] = sanitize_rich_text((self.instance.extra or {}).get('body_html'))
        if not self.instance.pk:
            self.fields['content_format'] = forms.ChoiceField(label='Section type', choices=SECTION_FORMAT_CHOICES)
            self.fields['body'].help_text = 'Lists: one item per line. Tables: tabs between columns. Images: use this field for alternative text and set the image below. Cards: save, then add cards.'
        if self.instance.key == 'faqs' or (self.instance.extra or {}).get('layout') == 'faq':
            self.blocks = []
            del self.fields['body']
        elif self.blocks and not (self.rich_text_enabled and (self.instance.extra or {}).get('body_html')):
            del self.fields['body']
        for index, block in enumerate(self.blocks):
            kind = block.get('type')
            if kind == 'table':
                value = '\n'.join('\t'.join(str(cell) for cell in row) for row in block.get('rows', []))
                hint = 'Edit the cells below. Without JavaScript: one row per line, tabs between cells.'
            elif kind == 'list':
                value = '\n'.join(block.get('items', [])); hint = 'One item per line.'
            elif kind == 'image':
                value = block.get('url', ''); hint = 'Image URL.'
            else:
                value = block.get('html') or block.get('text', ''); hint = ''
            attrs = {'rows': 4, 'data-block-kind': kind or 'text'}
            if self.rich_text_enabled and kind in (None, 'paragraph', 'text'):
                attrs['data-rich-text'] = ''
            self.fields[f'block_{index}'] = forms.CharField(
                required=False, initial=value, label=f'{index + 1}. {(kind or "text").title()}',
                help_text=hint, widget=forms.Textarea(attrs=attrs))
        if self.blocks or self.rich_text_enabled:
            attrs = {'rows': 3}
            if self.rich_text_enabled:
                attrs['data-rich-text'] = ''
                attrs['data-append-rich-text'] = ''
            self.fields['append_text'] = forms.CharField(required=False, label='Add more text', widget=forms.Textarea(attrs=attrs))
        if 'content_format' in self.fields:
            self.order_fields(['content_format', *[name for name in self.fields if name != 'content_format']])
        _style(self)
        self._add_tournament_banner_fields()
        if getattr(self, 'tournament_banner_enabled', False):
            self.fields.pop('hero_badges', None)
            self.fields.pop('hero_cards', None)
        self._attach_image_upload_fields()

    def clean(self):
        cleaned = super().clean()
        self._clean_tournament_banner(cleaned)
        if self.instance.pk and cleaned.get('revision') != self.instance.updated_at.isoformat():
            raise forms.ValidationError('This section changed since you opened it. Copy your edits, reload, and try again.')
        for index, block in enumerate(self.blocks):
            if block.get('type') == 'image':
                value = cleaned.get(f'block_{index}', '')
                if value:
                    try:
                        forms.URLField().clean(value)
                    except forms.ValidationError:
                        self.add_error(f'block_{index}', 'Enter a valid image URL.')
        if self.rich_text_enabled:
            from cms.rich_text import rich_text_to_plain_text, sanitize_rich_text

            for name in ('body', 'append_text', *[f'block_{i}' for i, block in enumerate(self.blocks) if block.get('type') in (None, 'paragraph', 'text')]):
                if name in cleaned:
                    safe_html = sanitize_rich_text(cleaned.get(name, ''))
                    plain_text = rich_text_to_plain_text(safe_html)
                    cleaned[name + '_html'] = safe_html if plain_text else ''
                    cleaned[name + '_plain'] = plain_text
            try:
                extra_blocks = json.loads(cleaned.get('additional_text_blocks') or '[]')
                if not isinstance(extra_blocks, list) or len(extra_blocks) > 50 or any(not isinstance(value, str) for value in extra_blocks):
                    raise ValueError
            except (TypeError, ValueError, json.JSONDecodeError):
                self.add_error('additional_text_blocks', 'Reload the page and try adding your text blocks again.')
                extra_blocks = []
            cleaned['additional_text_blocks_clean'] = []
            for value in extra_blocks:
                safe_html = sanitize_rich_text(value)
                text = rich_text_to_plain_text(safe_html)
                if text:
                    cleaned['additional_text_blocks_clean'].append({'type': 'paragraph', 'html': safe_html, 'text': text})
        return cleaned

    def save(self, commit=True):
        section = super().save(commit=False)
        extra = dict(section.extra or {})
        if 'submission_enabled' in self.fields:
            extra.update(submission_enabled=self.cleaned_data['submission_enabled'],
                         submit_endpoint='/api/contact-us/', submit_method='POST')
        parts = []
        for index, block in enumerate(self.blocks):
            value = self.cleaned_data.get(f'block_{index}', '')
            kind = block.get('type')
            if kind == 'table':
                block['rows'] = [row.split('\t') for row in value.splitlines()]
                parts.append('\n'.join(' | '.join(row) for row in block['rows']))
            elif kind == 'list':
                block['items'] = value.splitlines(); parts.append(value)
            elif kind == 'image':
                block['url'] = value
            else:
                if self.rich_text_enabled:
                    block['text'] = self.cleaned_data.get(f'block_{index}_plain', '')
                    block['html'] = self.cleaned_data.get(f'block_{index}_html', '')
                    parts.append(block['text'])
                else:
                    block['text'] = value; parts.append(value)
        appended = self.cleaned_data.get('append_text_plain', self.cleaned_data.get('append_text', '')).strip()
        if appended:
            new_block = {'type': 'paragraph', 'text': appended}
            if self.rich_text_enabled:
                new_block['html'] = self.cleaned_data.get('append_text_html', '')
            self.blocks.append(new_block)
            parts.append(appended)
        if self.rich_text_enabled:
            self.blocks.extend(self.cleaned_data.get('additional_text_blocks_clean', []))
            parts.extend(block['text'] for block in self.cleaned_data.get('additional_text_blocks_clean', []))
            if 'body' in self.cleaned_data:
                section.body = self.cleaned_data.get('body_plain', '')
                body_html = self.cleaned_data.get('body_html', '')
                if body_html:
                    extra['body_html'] = body_html
                else:
                    extra.pop('body_html', None)
        if self.blocks:
            extra['blocks'] = self.blocks
            if 'body' not in self.cleaned_data:
                section.body = '\n\n'.join(parts)
        else:
            extra.pop('blocks', None)
        if not section.pk:
            content_format = self.cleaned_data.get('content_format')
            extra = apply_section_format(extra, content_format or 'text', section.body, self.cleaned_data.get('background_image_url', ''))
            section.key = unique_slug(PageSection.objects.filter(page=self.page), section.heading[:48], field='key')
            section.sort_order = next_sort_order(PageSection.objects.filter(page=self.page))
        from cms.pages.catalogs.tournament_entity import TOURNAMENT_CATALOG_SECTION_KEYS
        if (self.page.extra or {}).get('entity_kind') == 'tournament' and not extra.get('editor_section_type'):
            extra['source'] = 'catalog' if extra.get('template_key', section.key) in TOURNAMENT_CATALOG_SECTION_KEYS else 'cms'
        else:
            extra.setdefault('source', 'cms')
        extra['content_source'] = 'cms'
        if 'background_image_url' in self.cleaned_data:
            bg = (self.cleaned_data.get('background_image_url') or '').strip()
            if bg != str(self.initial.get('background_image_url') or '').strip():
                extra.pop('image_credit', None)
                extra.pop('image_import', None)
            extra.pop('background_image', None)
            extra.pop('bg_image', None)
            if bg:
                extra.update(background_image=bg, bg_image=bg)
        section.extra = extra
        self.apply_table_html(section)
        preserve_section_extra(section)
        section.extra = self._apply_tournament_banner(dict(section.extra or {}))
        self.apply_fixture_pricing_mode(section)
        if commit:
            section.save()
        return section
