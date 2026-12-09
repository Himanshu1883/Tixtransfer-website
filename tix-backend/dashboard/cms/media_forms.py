from django import forms
from django.db import transaction
from django.utils.text import slugify

from cms.media_assets import asset_public_url, rekey_media_file
from cms.models import CmsMediaAsset
from cms.image_validation import ACCEPT_ATTR, convert_to_webp, validate_image


class CmsMediaAssetForm(forms.ModelForm):
    replace_file = forms.FileField(
        required=False,
        label='Replace image file',
        help_text='JPG, PNG, GIF or WebP; stored as WebP automatically. Hero: 2400 × 900 px; cards: 1200 × 800 px; logos: 512 × 512 px.',
        validators=[validate_image],
        widget=forms.ClearableFileInput(attrs={'accept': ACCEPT_ATTR}),
    )

    class Meta:
        model = CmsMediaAsset
        fields = ('title', 'title_ar', 'seo_filename', 'alt_text', 'alt_text_ar', 'caption', 'caption_ar', 'decorative', 'rights_owner', 'rights')

    def __init__(self, *args, upload_request=None, **kwargs):
        self.upload_request = upload_request
        super().__init__(*args, **kwargs)
        self.old_url = asset_public_url(self.instance, upload_request) if self.instance.file else ''
        self.old_seo_filename = self.instance.seo_filename
        self.fields['title'].label = 'Image title · English'
        self.fields['title_ar'].label = 'Image title · Arabic'
        self.fields['title'].help_text = 'Display title and image metadata. Separate from the file name and accessibility description.'
        self.fields['title_ar'].help_text = 'Optional. Uses the English title when empty.'
        self.fields['seo_filename'].label = 'Image name (SEO)'
        self.fields['alt_text'].label = 'Alt text · English'
        self.fields['alt_text_ar'].label = 'Alt text · Arabic'
        self.fields['caption'].label = 'Caption · English'
        self.fields['caption_ar'].label = 'Caption · Arabic'
        for name in ('caption', 'caption_ar', 'rights'):
            self.fields[name].widget.attrs['rows'] = 3
        self.fields['decorative'].help_text = 'Publishes empty alt text. Saved descriptions remain available if you turn this off.'
        self.fields['rights_owner'].help_text = 'Public photo credit / copyright holder, shown in storefront image credits and metadata.'
        self.fields['rights'].help_text = 'Public rights or licence notice. Do not enter private contract details.'
        for name in ('title_ar', 'alt_text_ar','caption_ar'):
            self.fields[name].widget.attrs.update({'dir':'rtl','lang':'ar'})
        for field in self.fields.values():
            if hasattr(field.widget, 'attrs'):
                field.widget.attrs.setdefault('class', 'input')

    def clean_seo_filename(self):
        value = self.cleaned_data['seo_filename']
        normalized = slugify(value)[:120]
        if value and not normalized:
            raise forms.ValidationError('Use a file name containing letters or numbers.')
        return normalized

    @transaction.atomic
    def save(self, commit=True):
        asset = super().save(commit=False)
        if not commit:
            return asset
        upload = self.cleaned_data.get('replace_file')
        new_seo = asset.seo_filename
        if upload:
            asset.original_name = (upload.name or '')[:255]
            upload = convert_to_webp(upload)
            asset.content_type = (getattr(upload, 'content_type', '') or '')[:128]
            asset.byte_size = int(upload.size or 0)
            from cms.media_assets import image_dimensions
            asset.width,asset.height=image_dimensions(upload)
            # S3 overwrites identical keys. Each replacement must have a new URL.
            from pathlib import Path
            from uuid import uuid4
            from cms.storage import cms_media_storage
            from cms.upload_paths import cms_media_upload_to
            storage = cms_media_storage()
            name = Path(cms_media_upload_to(asset, upload.name))
            asset.file.storage = storage
            asset.file.name = storage.save(f'{name.with_suffix("")}-{uuid4().hex[:12]}{name.suffix}', upload)
            from cms.media_assets import create_image_variants
            asset.variants = create_image_variants(asset, upload)
        elif new_seo and new_seo != self.old_seo_filename:
            # ModelForm validation has already assigned the new name to instance.
            asset.seo_filename = self.old_seo_filename
            rekey_media_file(asset, new_seo_filename=new_seo)
        asset.save()
        new_url = asset_public_url(asset, self.upload_request)
        if self.old_url and new_url and self.old_url != new_url:
            from cms.media_assets import replace_cms_references_to_url

            replace_cms_references_to_url(self.old_url, new_url)
        return asset
