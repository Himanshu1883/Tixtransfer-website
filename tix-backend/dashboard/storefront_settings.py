from urllib.parse import urlsplit
from django import forms
from django.contrib import messages
from django.db import transaction
from django.shortcuts import render, redirect
from dashboard.auth import admin_only_required
from dashboard.views import _base_context
from dashboard.cms.forms import _style
from dashboard.cms.image_upload import ImageUploadFormMixin
from storefront.site_content import DEFAULTS, site_content
from storefront.homepage import ensure_section
from storefront.jobs import defer_rebuilds


def safe_url(value):
    value = value.strip()
    parsed = urlsplit(value)
    if value and (any(ord(char) < 32 for char in value) or '\\' in value or not (
        (value.startswith('/') and not value.startswith('//')) or
        (parsed.scheme in ('https','http') and parsed.netloc and not parsed.username))):
        raise forms.ValidationError('Use a local path starting / or a complete https:// URL.')
    return value


class SiteSettingsForm(ImageUploadFormMixin, forms.Form):
    cms_image_upload_fields = ('logo','football_image','music_image','sport_image')

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for key,default in DEFAULTS.items():
            self.fields[key] = forms.CharField(label=key.replace('_',' ').capitalize(), max_length=1024 if key.endswith(('_url','_image')) or key == 'logo' else 500,
                required=key in ('brand_name','seo_title','seo_description'),
                widget=forms.Textarea(attrs={'rows':2}) if key in ('seo_description','tagline','hero_intro') else forms.TextInput())
        self._attach_image_upload_fields()
        _style(self)

    def clean(self):
        values=super().clean()
        for key in ('logo','football_image','music_image','sport_image','help_url','cta_url'):
            if key in values:
                try: values[key]=safe_url(values[key])
                except forms.ValidationError as exc: self.add_error(key,exc)
        for label,url in (('help_label','help_url'),('cta_label','cta_url')):
            if values.get(label) and not values.get(url): self.add_error(url,'Enter the destination for this link.')
        return values


@admin_only_required
def storefront_settings(request):
    current=site_content()
    form=SiteSettingsForm(request.POST or None,request.FILES or None,initial=current,upload_request=request)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic(),defer_rebuilds():
                page=ensure_section('hero').page
                page=type(page).objects.select_for_update().get(pk=page.pk)
                page.extra={**page.extra,'storefront':{key:form.cleaned_data[key] for key in DEFAULTS}}
                page.save(update_fields=['extra','updated_at'])
                from storefront.builders import build
                from django.core.serializers.json import DjangoJSONEncoder
                import json
                if len(json.dumps({'data':build('en/home')},cls=DjangoJSONEncoder,separators=(',',':')).encode()) > 50_000:
                    raise ValueError('The homepage exceeds its content limit. Shorten text or remove a few cards before saving.')
            messages.success(request,'Site settings saved. The background worker will publish the update shortly.')
            return redirect('dashboard:storefront-settings')
        except ValueError as exc:
            form.add_error(None,str(exc))
    groups=[('Brand & search appearance',('brand_name','logo','logo_upload','tagline','seo_title','seo_description')),
        ('Header actions',('help_label','help_url','cta_label','cta_url')),
        ('Homepage copy',('hero_kicker','hero_intro','search_placeholder','catalog_note')),
        ('Default card photography',('football_image','football_image_upload','music_image','music_image_upload','sport_image','sport_image_upload'))]
    return render(request,'dashboard/storefront_settings.html',_base_context(request,active='storefront-settings',form=form,
        field_groups=[{'title':title,'fields':[form[key] for key in keys]} for title,keys in groups]))
