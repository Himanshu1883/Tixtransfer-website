"""Persist admin-uploaded images and return public URLs for CMS fields."""

from __future__ import annotations

import mimetypes
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from django.http import HttpRequest
from django.utils.text import slugify

from cms.models import CmsMediaAsset
from cms.storage import cms_media_storage
from cms.upload_paths import cms_media_upload_to


def public_media_url(relative_url: str, request: HttpRequest | None = None) -> str:
    """Turn a storage URL into an absolute https URL."""
    if not relative_url:
        return ''
    if relative_url.startswith(('http://', 'https://')):
        return relative_url
    if request is not None:
        try:
            return request.build_absolute_uri(relative_url)
        except Exception:
            host = request.META.get('HTTP_HOST', 'localhost').split(',')[0].strip()
            scheme = 'https' if request.is_secure() else 'http'
            path = relative_url if relative_url.startswith('/') else f'/{relative_url}'
            return f'{scheme}://{host}{path}'
    base = (getattr(settings, 'PUBLIC_API_BASE_URL', None) or '').strip()
    if base:
        path = relative_url if relative_url.startswith('/') else f'/{relative_url}'
        return f'{base}{path}'
    return relative_url


def asset_public_url(asset: CmsMediaAsset, request: HttpRequest | None = None) -> str:
    return public_media_url(asset.public_url, request)


def _default_seo_name(uploaded: UploadedFile) -> str:
    stem = Path(uploaded.name or 'image').stem
    return slugify(stem)[:120] or 'image'


def image_dimensions(upload):
    from PIL import Image
    try:
        upload.seek(0)
        from io import BytesIO
        with Image.open(BytesIO(upload.read())) as image: return image.size
    except (OSError,ValueError): return None,None
    finally: upload.seek(0)


def persist_cms_media(
    uploaded: UploadedFile,
    *,
    user=None,
    seo_filename: str = '',
    alt_text: str = '',
    allow_svg: bool = False,
    generate_variants: bool = True,
    storage=None,
) -> CmsMediaAsset:
    """Store file in S3 (or disk) and create a ``CmsMediaAsset`` row. `allow_svg`: an SVG is
    stored as checked SVG (venue seating maps) rather than rejected."""
    from cms.image_validation import convert_to_webp
    original_name = uploaded.name or ''
    seo = (seo_filename or _default_seo_name(uploaded))[:120]
    # Every CMS image is stored as WebP (JPG/PNG/… converted, oversized images scaled down).
    uploaded = convert_to_webp(uploaded, allow_svg=allow_svg)
    asset = CmsMediaAsset(
        original_name=original_name[:255],
        seo_filename=seo,
        alt_text=(alt_text or '')[:255],
        content_type=(uploaded.content_type or '')[:128],
        byte_size=int(uploaded.size or 0),
        uploaded_by=user if getattr(user, 'is_authenticated', False) else None,
    )
    asset.width,asset.height=image_dimensions(uploaded)
    storage = storage or cms_media_storage()
    asset.file.storage = storage
    asset.file.save(uploaded.name, uploaded, save=False)
    asset.variants = create_image_variants(asset, uploaded) if generate_variants else []
    asset.save()
    return asset


def save_cms_media(
    uploaded: UploadedFile,
    *,
    user=None,
    request: HttpRequest | None = None,
    seo_filename: str = '',
    alt_text: str = '',
    allow_svg: bool = False,
    generate_variants: bool = True,
    storage=None,
) -> str:
    """Store file in S3 (or disk) + DB row; return absolute URL for URLField columns."""
    asset = persist_cms_media(
        uploaded,
        user=user,
        seo_filename=seo_filename,
        alt_text=alt_text,
        allow_svg=allow_svg,
        generate_variants=generate_variants,
        storage=storage,
    )
    return asset_public_url(asset, request)


def rekey_media_file(asset: CmsMediaAsset, *, new_seo_filename: str) -> None:
    """Rename stored object when admin changes SEO filename (new slug in path)."""
    new_seo = slugify(new_seo_filename)[:120]
    if not new_seo or new_seo == slugify(asset.seo_filename or ''):
        if new_seo and new_seo != (asset.seo_filename or ''):
            asset.seo_filename = new_seo
            asset.save(update_fields=['seo_filename', 'updated_at'])
        return
    if not asset.file:
        asset.seo_filename = new_seo
        return
    old_name = asset.file.name
    asset.seo_filename = new_seo
    new_name = cms_media_upload_to(asset, Path(old_name).name)
    if new_name == old_name:
        return
    # A later rename back to an earlier SEO name must not overwrite history on S3.
    from uuid import uuid4
    target = Path(new_name)
    new_name = f'{target.with_suffix("")}-{uuid4().hex[:12]}{target.suffix}'
    storage = cms_media_storage()
    asset.file.storage = storage
    with storage.open(old_name, 'rb') as handle:
        new_name = storage.save(new_name, ContentFile(handle.read()))
    # Retain the old object for the audited replacement history and recovery.
    asset.file.name = new_name
    asset.save(update_fields=['seo_filename', 'file', 'updated_at'])


SITE_IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg', '.avif', '.ico'}


_library_lookup_cache = ContextVar('cms_library_lookup_cache', default=None)


@contextmanager
def library_lookup_cache():
    """Deduplicate image aliases and missing paths within one response only."""
    token = _library_lookup_cache.set({})
    try:
        yield
    finally:
        _library_lookup_cache.reset(token)


def library_media_for_site_path(relative: str) -> CmsMediaAsset | None:
    relative = (relative or '').replace('\\', '/').strip().lstrip('/')
    if not relative or '..' in Path(relative).parts:
        return None
    memo = _library_lookup_cache.get()
    if memo is None:
        return CmsMediaAsset.objects.filter(library_path=relative).first()
    if relative not in memo:
        memo[relative] = CmsMediaAsset.objects.filter(library_path=relative).first()
    return memo[relative]


def site_image_public_url(relative: str, request: HttpRequest | None = None) -> str | None:
    """S3 (or media) URL for an imported site_images file, if present in the library."""
    from cms.site_image_catalog import manifest_maps, pick_dest_for_name

    def _url_for_path(path: str) -> str | None:
        asset = library_media_for_site_path(path)
        if asset is None:
            return None
        return asset_public_url(asset, request)

    hit = _url_for_path(relative)
    if hit:
        return hit
    mapped = pick_dest_for_name(relative)
    if mapped:
        hit = _url_for_path(mapped)
        if hit:
            return hit
    _, by_basename, _ = manifest_maps()
    base = Path(relative).name
    for dest in by_basename.get(base, []):
        hit = _url_for_path(dest)
        if hit:
            return hit
    return None


def import_site_image_file(
    absolute_path: Path,
    library_path: str,
    *,
    force: bool = False,
    alt_text: str = '',
) -> tuple[CmsMediaAsset, bool]:
    """
    Upload one file from site_images/ to CMS media storage and create/update DB row.
    Returns (asset, created).
    """
    library_path = library_path.replace('\\', '/').strip().lstrip('/')
    existing = CmsMediaAsset.objects.filter(library_path=library_path).first()
    if existing and not force:
        return existing, False

    content_type = mimetypes.guess_type(absolute_path.name)[0] or 'application/octet-stream'
    stem = absolute_path.stem
    seo = slugify(stem)[:120] or 'image'
    if existing:
        asset = existing
        asset.seo_filename = seo
        asset.alt_text = (alt_text or asset.alt_text or '')[:255]
        asset.content_type = content_type[:128]
        asset.byte_size = absolute_path.stat().st_size
        asset.original_name = absolute_path.name[:255]
        created = False
    else:
        asset = CmsMediaAsset(
            library_path=library_path,
            original_name=absolute_path.name[:255],
            seo_filename=seo,
            alt_text=(alt_text or '')[:255],
            content_type=content_type[:128],
            byte_size=absolute_path.stat().st_size,
        )
        created = True

    storage = cms_media_storage()
    asset.file.storage = storage
    with absolute_path.open('rb') as handle:
        asset.file.save(absolute_path.name, ContentFile(handle.read()), save=False)
    asset.save()
    return asset, created


def replace_cms_references_to_url(old_url: str, new_url: str) -> int:
    """Update CMS rows that still point at a renamed media URL."""
    if not old_url or not new_url or old_url == new_url:
        return 0
    import re
    from urllib.parse import urlsplit
    from django.db import models
    from django.db.models import Q
    from cms.models import BlogPost, NavItem, NavMenu, PageSection, SectionItem, SitePage
    from api.models import Category, City, Country, Event, Performer, Tournament, Venue

    old_path, new_path = urlsplit(old_url).path, urlsplit(new_url).path
    replacements = {old_url: new_url, old_path: new_path}
    def replace(value):
        if isinstance(value, dict):
            return {key: replace(child) for key, child in value.items()}
        if isinstance(value, list):
            return [replace(child) for child in value]
        if not isinstance(value, str):
            return value
        if value in replacements:
            return replacements[value]
        if value.startswith(('http://', 'https://')) and urlsplit(value).path == old_path:
            return new_url
        # Rich text: replace complete quoted URLs, never partial URL prefixes.
        for old, new in replacements.items():
            value = re.sub(r"([\"'])" + re.escape(old) + r"\1", lambda match: match[1] + new + match[1], value)
        return value

    updated = 0
    for model in (SitePage, PageSection, SectionItem, NavItem, NavMenu, BlogPost,
                  Event, Performer, Tournament, Venue, Category, City, Country):
        fields = [field.name for field in model._meta.concrete_fields
                  if isinstance(field, models.URLField) or field.name in ('extra', 'body', 'body_html',
                      'content_html', 'team_image_a', 'team_image_b', 'stadium_image', 'bg_image', 'image')]
        if not fields:
            continue
        query = Q()
        for field in fields:
            query |= Q(**{field + '__icontains': old_path})
        for row in model.objects.filter(query).iterator(chunk_size=200):
            changed = []
            for field in fields:
                before = getattr(row, field)
                after = replace(before)
                if after != before:
                    setattr(row, field, after)
                    changed.append(field)
            if changed:
                if hasattr(row, 'updated_at'):
                    changed.append('updated_at')
                row.save(update_fields=changed)
                updated += 1
    return updated


def create_image_variants(asset, upload):
    """Bounded responsive derivatives from a validated raster, never a remote fetch.

    Storage names are immutable, so replacement does not break earlier revisions.
    SVG seating plans retain their existing vector delivery path.
    """
    from io import BytesIO
    from PIL import Image
    if asset.content_type == 'image/svg+xml':
        return []
    upload.seek(0)
    try:
        with Image.open(BytesIO(upload.read())) as source:
            if getattr(source, 'is_animated', False):
                return []
            image = source.copy()
        widths = [width for width in (320, 640, 960, 1440, 1920) if width < image.width]
        storage = cms_media_storage()
        stem = str(Path(asset.file.name).with_suffix(''))
        variants = []
        for width in widths:
            resized = image.copy()
            resized.thumbnail((width, image.height), Image.Resampling.LANCZOS)
            stream = BytesIO()
            resized.save(stream, format='WEBP', quality=82, method=4)
            body = stream.getvalue()
            name = storage.save(f'{stem}-{width}w.webp', ContentFile(body))
            variants.append({'file': name, 'width': resized.width, 'height': resized.height,
                             'content_type': 'image/webp', 'byte_size': len(body)})
        # A conventional fallback, including alpha compositing for transparent uploads.
        rgba = image.convert('RGBA')
        fallback = Image.new('RGB', image.size, 'white')
        fallback.paste(rgba, mask=rgba.getchannel('A'))
        stream = BytesIO()
        fallback.save(stream, format='JPEG', quality=82, optimize=True)
        body = stream.getvalue()
        name = storage.save(f'{stem}-fallback.jpg', ContentFile(body))
        variants.append({'file': name, 'width': image.width, 'height': image.height,
                         'content_type': 'image/jpeg', 'byte_size': len(body), 'fallback': True})
        return variants
    finally:
        upload.seek(0)


def public_image_variants(asset, request=None):
    storage = cms_media_storage()
    return [{**{key: value for key, value in variant.items() if key != 'file'},
             'content_type': mimetypes.guess_type(variant['file'])[0] or variant.get('content_type', ''),
             'url': public_media_url(storage.url(variant['file']), request)}
            for variant in asset.variants if isinstance(variant, dict) and variant.get('file')]
