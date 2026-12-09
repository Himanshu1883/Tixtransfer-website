"""S3 / disk paths for CMS media assets."""

from __future__ import annotations

from pathlib import Path

from django.utils.text import slugify


def cms_media_upload_to(instance, filename: str) -> str:
    ext = Path(filename).suffix.lower()[:12]
    if not ext or len(ext) > 12:
        ext = '.bin'
    label = (instance.seo_filename or instance.original_name or Path(filename).stem or 'image')
    slug = slugify(label)[:80] or 'image'
    token = instance.id.hex[:8]
    return f'cms/{slug}-{token}{ext}'
