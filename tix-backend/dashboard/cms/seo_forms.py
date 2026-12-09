"""Typed editors over the existing, seed-preserved CMS extra JSON."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from django import forms
from django.core.validators import URLValidator
from django.forms import BaseModelFormSet, modelformset_factory

from cms.models import PageSection, SectionItem, SitePage
from cms.seo import PAGE_DEFAULTS, SECTION_DEFAULTS, seo_settings, GLOBAL_FIELDS, page_config
from dashboard.cms.forms import HEADING_TAG_CHOICES, _style
from dashboard.cms.preserve import preserve_site_page_extra, preserve_section_extra, preserve_section_item_extra


class WebURLField(forms.URLField):
    default_validators = [URLValidator(schemes=['http', 'https'])]

    def __init__(self, **kwargs):
        super().__init__(required=False, max_length=1024, **kwargs)


class URLListField(forms.CharField):
    def __init__(self, **kwargs):
        super().__init__(required=False, max_length=12000, widget=forms.Textarea(attrs={'rows': 3}), **kwargs)

    def prepare_value(self, value):
        return '\n'.join(value) if isinstance(value, list) else value

    def clean(self, value):
        rows = [line.strip() for line in super().clean(value).splitlines() if line.strip()]
        validator = URLValidator(schemes=['http', 'https'])
        for row in rows:
            validator(row)
        return list(dict.fromkeys(rows))


class AlternateURLsField(URLListField):
    def prepare_value(self, value):
        return '\n'.join(f'{row["language"]} | {row["url"]}' for row in value) if isinstance(value, list) else value

    def clean(self, value):
        text = forms.CharField.clean(self, value)
        rows, languages = [], set()
        for line in text.splitlines():
            if not line.strip():
                continue
            parts = [part.strip() for part in line.split('|')]
            if len(parts) != 2 or not re.fullmatch(r'(?:[a-zA-Z]{2,3}(?:-[a-zA-Z]{2}|-\d{3})?|x-default)', parts[0]):
                raise forms.ValidationError('Use one language | https://example.com/ URL per line, e.g. en | https://example.com/.')
            language, url = parts
            if language.lower() in languages:
                raise forms.ValidationError('Each language may appear only once.')
            URLValidator(schemes=['http', 'https'])(url)
            if urlsplit(url).fragment:
                raise forms.ValidationError('Alternate URLs cannot contain a #fragment.')
            language = language.lower() if '-' not in language or language == 'x-default' else language.split('-')[0].lower() + '-' + language.split('-')[1].upper()
            languages.add(language.lower())
            rows.append({'language': language, 'url': url})
        return rows


POLICIES = [('inherit', 'Keep existing robots.txt policy'), ('allow', 'Allow'), ('block', 'Block')]
HEADINGS = HEADING_TAG_CHOICES


class HomepageSEOForm(forms.ModelForm):
    base_revision = forms.CharField(widget=forms.HiddenInput, required=True)
    public_path = forms.RegexField(r'^/(?:[A-Za-z0-9_~%./-]*)$', required=False, max_length=500,
        label='Storefront path override', help_text='Optional existing public route, e.g. /teams/aston-villa. Does not move or redirect the page. Leave empty to use its catalog route.')
    seo_image_url = WebURLField(label='Default SEO image URL')
    canonical_url = WebURLField(label='Canonical homepage URL', help_text='Preferred public URL. Leave empty to use the configured storefront URL.')
    language = forms.RegexField(r'^[a-zA-Z]{2,3}(?:-[a-zA-Z]{2}|-\d{3})?$', max_length=10, label='Default content language', help_text='For example en, en-GB or ar. Translations stay in the existing CMS language tools.')
    index = forms.BooleanField(required=False, label='Allow search engines to index this page')
    follow = forms.BooleanField(required=False, label='Allow search engines to follow links')
    noimageindex = forms.BooleanField(required=False, label='Exclude page images from indexing')
    nosnippet = forms.BooleanField(required=False, label='Disable all text and video search previews')
    max_snippet = forms.IntegerField(min_value=-1, label='Maximum text snippet length', help_text='Characters. −1 = unrestricted, 0 = no text snippet.')
    max_image_preview = forms.ChoiceField(choices=[('large', 'Large'), ('standard', 'Standard'), ('none', 'None')], label='Maximum image preview')
    max_video_preview = forms.IntegerField(min_value=-1, label='Maximum video preview length', help_text='Seconds. −1 = unrestricted, 0 = static image only.')
    og_title = forms.CharField(required=False, max_length=255, label='Social title', help_text='Defaults to the SEO title.')
    og_description = forms.CharField(required=False, max_length=1000, widget=forms.Textarea(attrs={'rows': 3}), label='Social description', help_text='Defaults to the SEO description.')
    og_image_url = WebURLField(label='Social image URL', help_text='Defaults to the SEO image. A 1200 × 630 image works well for a wide share card.')
    og_image_alt = forms.CharField(required=False, max_length=512, label='Social image description (alt text)')
    og_locale = forms.RegexField(r'^[a-z]{2}_[A-Z]{2}$', required=False, label='Social locale', help_text='Optional language and region, for example en_GB or ar_AE.')
    site_name = forms.CharField(required=False, max_length=255, label='Website / brand name')
    twitter_card = forms.ChoiceField(choices=[('summary_large_image', 'Large image'), ('summary', 'Summary')], label='X / Twitter card layout')
    twitter_site = forms.RegexField(r'^@[A-Za-z0-9_]{1,15}$', required=False, label='X / Twitter account', help_text='For example @1boxoffice.')
    twitter_title = forms.CharField(required=False, max_length=255, label='X / Twitter title', help_text='Optional override of the social title.')
    twitter_description = forms.CharField(required=False, max_length=1000, widget=forms.Textarea(attrs={'rows': 2}), label='X / Twitter description')
    twitter_image_url = WebURLField(label='X / Twitter image URL')
    schema_enabled = forms.BooleanField(required=False, label='Generate structured data from visible homepage content')
    legal_name = forms.CharField(required=False, max_length=255)
    company_number = forms.CharField(required=False, max_length=100)
    company_address = forms.CharField(required=False, widget=forms.Textarea)
    company_phone = forms.CharField(required=False, max_length=80)
    company_email = forms.EmailField(required=False)
    company_hours = forms.CharField(required=False, max_length=255)
    organization_name = forms.CharField(required=False, max_length=255, label='Organization name')
    organization_url = WebURLField(label='Organization website')
    organization_logo = WebURLField(label='Organization logo URL')
    same_as = URLListField(label='Official profiles (sameAs)', help_text='One official social or organization profile URL per line.')
    alternate_urls = AlternateURLsField(label='Language versions (hreflang)', help_text='One per line: en | https://example.com/ or ar | https://example.com/ar/. Include the current page and optionally x-default.')
    include_in_sitemap = forms.BooleanField(required=False, label='Include this homepage in the storefront sitemap', help_text='Draft and noindex pages are automatically excluded from the sitemap payload.')
    sitemap_url = WebURLField(label='Public sitemap URL', help_text='An existing storefront sitemap URL to include in the robots.txt fragment.')
    google_verification = forms.RegexField(r'^[A-Za-z0-9_\-=]+$', required=False, max_length=255, label='Google Search Console verification token', help_text='Paste only the content value, without HTML.')
    bing_verification = forms.RegexField(r'^[A-Za-z0-9_\-=]+$', required=False, max_length=255, label='Bing Webmaster Tools verification token')
    oai_search_bot = forms.ChoiceField(choices=POLICIES, label='OpenAI search — OAI-SearchBot', help_text='Controls automated crawling for ChatGPT search.')
    gpt_bot = forms.ChoiceField(choices=POLICIES, label='OpenAI model training — GPTBot', help_text='Independent of ChatGPT search access.')
    google_extended = forms.ChoiceField(choices=POLICIES, label='Google AI use — Google-Extended', help_text='Controls certain Gemini uses. Google Search AI features use Googlebot and the search preview controls.')

    class Meta:
        model = SitePage
        fields = ['title', 'slug', 'is_published', 'seo_title', 'seo_description', 'seo_image_url']
        labels = {'title': 'Internal page name', 'slug': 'CMS API slug', 'is_published': 'Publish homepage',
                  'seo_title': 'SEO title', 'seo_description': 'SEO description', 'seo_image_url': 'Default SEO image URL'}
        widgets = {'seo_description': forms.Textarea(attrs={'rows': 3})}
        help_texts = {'seo_title': 'Aim for a clear, specific title. Preview length is a guide, not a search engine limit.',
                      'seo_description': 'Summarize what visitors will find. Search engines may choose a different snippet.',
                      'slug': 'Used by /api/cms/pages/<slug>/. The /api/cms/homepage/ endpoint stays the same.'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.update(page_config(self.instance))
        self._original_slug = self.instance.slug
        self.fields['slug'].help_text = 'Edit the CMS API slug. Saving updates stored links and creates a 301 redirect from the old public URL in English and Arabic. Music performers keep the -tickets suffix.'
        self.fields['canonical_url'].label = 'Canonical page URL'
        self.fields['schema_enabled'].label = 'Generate structured data from visible content'
        self.fields['include_in_sitemap'].label = 'Include this page in the storefront sitemap'
        self.fields['is_published'].label = 'Publish page'
        self.fields['index'].label = 'Approve this page for search indexing'
        self.fields['index'].help_text = 'New pages remain noindex until approved here. This controls search eligibility, not publication or a guarantee of Google indexing.'
        if self.instance.page_type != 'homepage':
            for name in GLOBAL_FIELDS:
                self.fields[name].disabled = True
                self.fields[name].help_text = 'Shared website setting. Manage it in Homepage SEO settings.'
        _style(self)

    def clean_slug(self):
        value = self.cleaned_data['slug']
        from cms.pages.performer_pages import is_music_page
        if self.instance.pk and is_music_page(self.instance):
            from cms.catalog.music_hrefs import performer_ticket_slug
            value = performer_ticket_slug(value)
        if SitePage.objects.filter(slug=value).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('This CMS API slug is already used by another page.')
        return value

    def clean_public_path(self):
        from cms.seo_routes import is_private_path, normalize_path, route_registry
        value = self.cleaned_data['public_path']
        if not value:
            return ''
        if value.startswith('//') or '..' in value.split('/') or is_private_path(value):
            raise forms.ValidationError('Use a public page path. Account, checkout and API routes cannot be indexed.')
        value = normalize_path(value)
        owner = route_registry()['by_path'].get(value)
        if owner and owner != self.instance.pk:
            raise forms.ValidationError('Another CMS page already manages this storefront path.')
        return value

    def clean_canonical_url(self):
        value = self.cleaned_data['canonical_url']
        if value and (urlsplit(value).fragment or urlsplit(value).query):
            raise forms.ValidationError('Use a canonical URL without a query string or #fragment.')
        return value

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('same_as') or cleaned.get('organization_logo') or cleaned.get('organization_url'):
            if not cleaned.get('organization_name'):
                self.add_error('organization_name', 'Enter the organization name to publish its identity details.')
        return cleaned

    def apply_to(self, page, *, save=True):
        if not self.has_changed():
            return
        # Merge into a freshly locked row so unrelated JSON from other editors survives.
        for name in self.Meta.fields:
            setattr(page, name, self.cleaned_data[name])
        page.extra = {**(page.extra or {}), 'seo': {**seo_settings(page.extra, {}), **{key: self.cleaned_data[key] for key in PAGE_DEFAULTS if self.instance.page_type == 'homepage' or key not in GLOBAL_FIELDS}}}
        page.search_index_approved = bool(self.cleaned_data['index'])
        preserve_site_page_extra(page)
        if save:
            if self._original_slug != page.slug:
                page._admin_old_slug = self._original_slug
            page.save(update_fields=[*self.Meta.fields, 'search_index_approved', 'extra', 'updated_at'])


class SectionSEOForm(forms.ModelForm):
    anchor = forms.RegexField(r'^[A-Za-z][A-Za-z0-9_-]*$', required=False, max_length=80, label='Section anchor', help_text='Unique section link, for example #popular-competitions. Leave empty to use the section key.')
    heading_tag = forms.ChoiceField(choices=HEADINGS, label='Heading level')
    subheading_tag = forms.ChoiceField(choices=HEADINGS, label='Subheading level')
    image_alt = forms.CharField(required=False, max_length=512, label='Section image description', help_text='Describe a meaningful image. For decorative backgrounds, select decorative instead.')
    image_decorative = forms.BooleanField(required=False, label='Section image is decorative (empty alt text)')
    exclude_from_snippets = forms.BooleanField(required=False, label='Exclude this section from search snippets', help_text='Supplies data-nosnippet for the section and omits it from generated structured data. Indexing is controlled at page level.')
    schema_type = forms.ChoiceField(choices=[('WebPageElement', 'Content section'), ('ItemList', 'List of linked items'), ('none', 'Exclude from structured data')], label='Structured data', help_text='Uses the visible heading, copy and linked cards. Content is edited in the section editor.')

    class Meta:
        model = PageSection
        fields = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        extra = self.instance.extra or {}
        self.initial.update(seo_settings(extra, SECTION_DEFAULTS))
        self.initial['heading_tag'] = extra.get('heading_tag') or ('h1' if self.instance.key == 'hero' else 'h2')
        self.initial['subheading_tag'] = extra.get('subheading_tag') or ('h2' if self.instance.key == 'hero' else 'h3')
        _style(self)

    def clean_anchor(self):
        anchor = self.cleaned_data['anchor'] or self.instance.key
        if anchor in ('website', 'webpage', 'organization'):
            raise forms.ValidationError('This anchor is reserved for page structured data. Choose another name.')
        return anchor

    def apply_to(self, section, *, save=True):
        if not self.has_changed():
            return
        section.extra = {**(section.extra or {}),
                         'heading_tag': self.cleaned_data['heading_tag'], 'subheading_tag': self.cleaned_data['subheading_tag'],
                         'seo': {**seo_settings(section.extra, {}), **{key: self.cleaned_data[key] for key in SECTION_DEFAULTS}}}
        preserve_section_extra(section)
        if save:
            section.save(update_fields=['extra', 'updated_at'])


class ItemSEOForm(forms.ModelForm):
    image_alt = forms.CharField(required=False, max_length=512, label='Card image description (alt text)')
    image_decorative = forms.BooleanField(required=False, label='Decorative image')

    class Meta:
        model = SectionItem
        fields = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.update(seo_settings(self.instance.extra, {'image_alt': '', 'image_decorative': False}))
        _style(self)

    def apply_to(self, item, *, save=True):
        if not self.has_changed():
            return
        item.extra = {**(item.extra or {}), 'seo': {**seo_settings(item.extra, {}),
                     'image_alt': self.cleaned_data['image_alt'], 'image_decorative': self.cleaned_data['image_decorative']}}
        preserve_section_item_extra(item)
        if save:
            item.save(update_fields=['extra', 'updated_at'])


class ScopedObjectField(forms.ModelChoiceField):
    def __init__(self, *args, objects, **kwargs):
        self.objects = objects
        super().__init__(*args, **kwargs)

    def to_python(self, value):
        if value in self.empty_values:
            return None
        try:
            pk = self.queryset.model._meta.pk.to_python(value)
            return self.objects[pk]
        except (KeyError, ValueError, TypeError, forms.ValidationError):
            raise forms.ValidationError(self.error_messages['invalid_choice'], code='invalid_choice', params={'value': value})


class CompleteSEOFormSet(BaseModelFormSet):
    def add_fields(self, form, index):
        super().add_fields(form, index)
        name = self.model._meta.pk.name
        original = form.fields.get(name)
        if isinstance(original, forms.ModelChoiceField):
            if not hasattr(self, '_scoped_objects'):
                self._scoped_objects = {row.pk: row for row in self.get_queryset()}
            form.fields[name] = ScopedObjectField(queryset=original.queryset, objects=self._scoped_objects,
                required=original.required, initial=original.initial, widget=original.widget,
                label=original.label, error_messages=original.error_messages)

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        submitted = [form.cleaned_data.get('id').pk for form in self.forms if form.cleaned_data.get('id')]
        expected = {row.pk for row in self.get_queryset()}
        if len(submitted) != len(expected) or set(submitted) != expected:
            raise forms.ValidationError('Page content changed or the form is incomplete. Reload this page before saving.')
        anchors = [form.cleaned_data['anchor'] for form in self.forms if 'anchor' in form.cleaned_data]
        if len(set(anchors)) != len(anchors):
            raise forms.ValidationError('Each section must have a different anchor, including hidden sections.')


SectionSEOFormSet = modelformset_factory(PageSection, form=SectionSEOForm, formset=CompleteSEOFormSet, extra=0, edit_only=True)
ItemSEOFormSet = modelformset_factory(SectionItem, form=ItemSEOForm, formset=CompleteSEOFormSet, extra=0, edit_only=True)
