"""S3 storage for admin-uploaded CMS media."""

from __future__ import annotations

from django.conf import settings

try:
    from storages.backends.s3boto3 import S3Boto3Storage
except ImportError:  # pragma: no cover - optional until django-storages installed
    S3Boto3Storage = None  # type: ignore[misc, assignment]


if S3Boto3Storage is None:
    class S3CmsMediaStorage:  # type: ignore[no-redef]
        def __init__(self, *args, **kwargs):
            raise RuntimeError('django-storages is required for S3 CMS media. pip install django-storages boto3')
else:
    class S3CmsMediaStorage(S3Boto3Storage):
        """
        Objects under AWS_BUCKET_FOLDER (e.g. backend-uploads/v3).

        No object ACLs — modern buckets use "Bucket owner enforced" and reject public-read ACL.
        Make objects readable via bucket policy on this prefix (see README / .env.example).
        """

        default_acl = None
        file_overwrite = True
        querystring_auth = False

        def _save(self, name, content):
            # Safety net for any code path that saves straight to storage: CMS media is WebP.
            # SVG (venue seating maps, checked before they get here) is stored as SVG.
            from cms.image_validation import convert_to_webp, is_svg_name, validated_svg, webp_name
            if name.endswith('-fallback.jpg'):
                # Generated JPEG fallbacks must retain their advertised format.
                from cms.image_validation import validate_image
                from PIL import Image
                validate_image(content)
                content.seek(0)
                with Image.open(content) as image:
                    jpeg = image.format == 'JPEG'
                content.seek(0)
                if jpeg:
                    return super()._save(name, content)
            if is_svg_name(name):
                return super()._save(name, validated_svg(content, name))
            converted = convert_to_webp(content, name)
            return super()._save(webp_name(name), converted)

        def __init__(self, *args, **kwargs):
            kwargs.setdefault('location', getattr(settings, 'AWS_BUCKET_FOLDER', '').strip('/'))
            kwargs.setdefault('bucket_name', getattr(settings, 'AWS_STORAGE_BUCKET_NAME', None))
            kwargs.setdefault('region_name', getattr(settings, 'AWS_S3_REGION_NAME', None))
            custom = getattr(settings, 'AWS_S3_CUSTOM_DOMAIN', None)
            if custom:
                kwargs.setdefault('custom_domain', custom)
            super().__init__(*args, **kwargs)


def cms_media_storage():
    """Storage backend for CmsMediaAsset.file (S3 when enabled, else local MEDIA_ROOT)."""
    if getattr(settings, 'USE_S3_CMS_MEDIA', False):
        from django.core.files.storage import storages

        return storages['cms_media']
    from django.core.files.storage import FileSystemStorage

    return FileSystemStorage(location=settings.MEDIA_ROOT, base_url=settings.MEDIA_URL)
