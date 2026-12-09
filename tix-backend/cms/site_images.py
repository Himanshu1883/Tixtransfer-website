"""Host site images (scraper output) at /images/<path>."""

from __future__ import annotations

import mimetypes
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, HttpRequest, HttpResponseRedirect

from cms.site_image_catalog import (
    VERCEL_ASSETS_PREFIX,
    images_root,
    manifest_maps,
    pick_dest_for_name,
)

# Exact third-party URLs stored in older CMS rows → flat filenames (resolved via manifest).
LEGACY_URLS = {
    'https://images.pexels.com/photos/2413089/pexels-photo-2413089.jpeg?auto=compress&cs=tinysrgb&w=900': 'football-field.jpg',
    'https://images.pexels.com/photos/31160095/pexels-photo-31160095.jpeg?auto=compress&cs=tinysrgb&w=1600': 'football-hero.jpg',
    'https://images.pexels.com/photos/34622947/pexels-photo-34622947.jpeg?auto=compress&cs=tinysrgb&w=1400': 'concert-crowd.jpg',
    'https://images.pexels.com/photos/11892585/pexels-photo-11892585.jpeg?auto=compress&cs=tinysrgb&w=1600': 'football-ball.jpg',
}


def _safe_path(name: str) -> str | None:
    name = (name or '').replace('\\', '/').lstrip('/')
    if not name or '..' in Path(name).parts:
        return None
    return name


def resolve_image_path(name: str) -> Path | None:
    """Return absolute file path for a public /images/… URL segment."""
    safe = _safe_path(name)
    if safe is None:
        return None
    root = images_root()
    direct = (root / safe).resolve()
    if direct.is_relative_to(root) and direct.is_file():
        return direct
    mapped = pick_dest_for_name(safe)
    if mapped:
        target = (root / mapped).resolve()
        if target.is_relative_to(root) and target.is_file():
            return target
    return None


def image_file(name: str) -> Path | None:
    return resolve_image_path(name)


def hosted_name(value: str) -> str | None:
    if value.startswith('/images/'):
        return value[len('/images/') :]
    by_source, _, by_asset_key = manifest_maps()
    dest = by_source.get(value)
    if dest:
        return Path(dest).name
    if value.startswith(VERCEL_ASSETS_PREFIX):
        asset_key = value[len(VERCEL_ASSETS_PREFIX) :].split('?', 1)[0]
        if asset_key in by_asset_key:
            return Path(by_asset_key[asset_key]).name
        return asset_key
    legacy = LEGACY_URLS.get(value)
    if legacy:
        return legacy
    return None


_CDN_URL_MARKERS = (
    'listmyticket.s3.',
    'media.seatsbrokers.com',
    'seatsbrokers.com/backend-uploads/',
)


def _rewrite_string_url(value: str, request: HttpRequest) -> str:
    from cms.image_urls import normalize_image_url
    value = normalize_image_url(value)
    if value.startswith(('https://', 'http://')):
        if not (value.startswith(VERCEL_ASSETS_PREFIX) or value in LEGACY_URLS):
            if any(marker in value for marker in _CDN_URL_MARKERS):
                return value
            by_source, _, _ = manifest_maps()
            if value not in by_source:
                return value
    media_url = settings.MEDIA_URL
    if media_url and value.startswith(media_url):
        return request.build_absolute_uri(value)
    if value.startswith('/images/'):
        rel = value[len('/images/') :]
        from cms.media_assets import site_image_public_url

        s3_url = site_image_public_url(rel, request)
        if s3_url:
            return s3_url
        if resolve_image_path(rel) is not None:
            return request.build_absolute_uri(f'/images/{rel}')
        return value
    name = hosted_name(value)
    if name:
        from cms.media_assets import site_image_public_url

        s3_url = site_image_public_url(name, request)
        if s3_url:
            return s3_url
        by_source, _, by_asset_key = manifest_maps()
        dest = by_source.get(value)
        if dest:
            s3_url = site_image_public_url(dest, request)
            if s3_url:
                return s3_url
        if value.startswith(VERCEL_ASSETS_PREFIX):
            asset_key = value[len(VERCEL_ASSETS_PREFIX) :].split('?', 1)[0]
            dest = by_asset_key.get(asset_key)
            if dest:
                s3_url = site_image_public_url(dest, request)
                if s3_url:
                    return s3_url
        if resolve_image_path(name) is not None:
            return request.build_absolute_uri(f'/images/{name}')
    return value


def rewrite_image_urls(value, request: HttpRequest, *, _memo: dict[str, str] | None = None):
    """Turn known third-party / Vercel image URLs into this API's /images/ links."""
    if _memo is None:
        from cms.media_assets import library_lookup_cache
        with library_lookup_cache():
            return rewrite_image_urls(value, request, _memo={})
    if isinstance(value, str):
        if value in _memo:
            return _memo[value]
        rewritten = _rewrite_string_url(value, request)
        _memo[value] = rewritten
        return rewritten
    if isinstance(value, list):
        return [rewrite_image_urls(item, request, _memo=_memo) for item in value]
    if isinstance(value, dict):
        return {key: rewrite_image_urls(item, request, _memo=_memo) for key, item in value.items()}
    return value


def serve_site_image(request: HttpRequest, name: str):
    from cms.media_assets import site_image_public_url

    remote = site_image_public_url(name, request)
    if remote:
        return HttpResponseRedirect(remote, status=302)
    target = resolve_image_path(name)
    if target is None:
        raise Http404
    content_type = mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
    response = FileResponse(target.open('rb'), content_type=content_type)
    response['Cache-Control'] = 'public, max-age=86400'
    return response
