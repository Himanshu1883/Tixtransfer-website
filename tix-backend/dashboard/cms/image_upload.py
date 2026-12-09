"""Optional file upload fields paired with CMS image URL inputs."""

from __future__ import annotations

from django import forms
from django.core.exceptions import ValidationError

from cms.media_assets import save_cms_media

from cms.image_validation import ACCEPT_ATTR, ACCEPT_ATTR_WITH_SVG, image_upload_guidance, validate_image


def _validate_image_upload(upload, allow_svg: bool = False) -> None:
    if upload:
        validate_image(upload, allow_svg=allow_svg)


class ImageUploadFormMixin:
    """Add ``<field>_upload`` file inputs for each name in ``cms_image_upload_fields``."""

    cms_image_upload_fields: tuple[str, ...] = ()
    # Upload fields that also take an SVG, stored as SVG (venue seating maps, coloured block by
    # block inside the SVG). Set per form instance; see allow_svg_upload().
    cms_svg_upload_fields: tuple[str, ...] = ()

    def __init__(self, *args, upload_request=None, **kwargs):
        self.upload_request = upload_request
        super().__init__(*args, **kwargs)
        self._attach_image_upload_fields()

    def _attach_image_upload_fields(self) -> None:
        if not self.cms_image_upload_fields:
            return
        order = list(self.fields.keys())
        new_order: list[str] = []
        for name in order:
            new_order.append(name)
            if name not in self.cms_image_upload_fields:
                continue
            upload_name = f'{name}_upload'
            if upload_name in self.fields:
                continue
            label = self.fields[name].label or name.replace('_', ' ').title()
            self.fields[upload_name] = forms.FileField(
                required=False,
                label=f'Upload {label}',
                help_text=image_upload_guidance(name, getattr(self, 'instance', None)),
            )
            _style_upload_field(self.fields[upload_name])
            new_order.append(upload_name)
        self.order_fields(new_order)

    def clean(self):
        cleaned = super().clean()
        user = getattr(self.upload_request, 'user', None)
        for name in self.cms_image_upload_fields:
            upload_key = f'{name}_upload'
            upload = self.files.get(upload_key)
            if not upload:
                continue
            allow_svg = name in self.cms_svg_upload_fields
            try:
                _validate_image_upload(upload, allow_svg=allow_svg)
            except ValidationError as exc:
                self.add_error(upload_key, exc)
                continue
            cleaned[name] = save_cms_media(upload, user=user, request=self.upload_request, allow_svg=allow_svg)
        return cleaned

    def allow_svg_upload(self, name: str) -> None:
        """Let the `<name>_upload` field take an SVG too (stored as SVG, not converted)."""
        self.cms_svg_upload_fields = (*self.cms_svg_upload_fields, name)
        field = self.fields.get(f'{name}_upload')
        if field is not None:
            field.widget.attrs['accept'] = ACCEPT_ATTR_WITH_SVG
            field.widget.attrs['data-allow-svg'] = '1'


def _style_upload_field(field: forms.Field) -> None:
    field.widget.attrs['class'] = 'input'
    field.widget.attrs['accept'] = ACCEPT_ATTR
