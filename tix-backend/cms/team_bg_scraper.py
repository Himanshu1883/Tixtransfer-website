"""Resolve and import team card background images onto Performer.bg_image."""

from __future__ import annotations

import mimetypes
import re

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils.text import slugify

from api.models import Performer
from cms.event_bg_scraper import (
    _download_image,
    _manifest_url_for_team,
    _wikipedia_photo_for_team,
    is_poor_event_bg_url,
    writable_staging_dir,
)
from cms.media_assets import asset_public_url, import_site_image_file, library_media_for_site_path


def resolve_team_bg_source_url(team_name: str) -> str | None:
    """Remote URL for a team card background (manifest action photo, then Wikipedia)."""
    name = (team_name or '').strip()
    if not name:
        return None
    url = _manifest_url_for_team(name)
    if url:
        return url
    return _wikipedia_photo_for_team(name)


def team_bg_library_path(team_id: str, ext: str = '.jpg') -> str:
    safe = re.sub(r'[^a-zA-Z0-9_-]+', '-', (team_id or '').strip())[:200]
    ext = ext if ext.startswith('.') else f'.{ext}'
    return f'teams/bg/{safe or "team"}{ext}'


def import_team_bg_to_cms(
    performer: Performer,
    source_url: str,
    *,
    force: bool = False,
) -> str | None:
    """Download, upload to CMS media (S3), set ``performer.bg_image``; return public URL."""
    source_url = (source_url or '').strip()
    if not source_url:
        return None

    existing_bg = (performer.bg_image or '').strip()
    if existing_bg and not force and not is_poor_event_bg_url(existing_bg):
        return existing_bg

    library_path = team_bg_library_path(performer.performer_id)
    lib_asset = library_media_for_site_path(library_path)
    if lib_asset and not force and not existing_bg:
        url = asset_public_url(lib_asset, None)
        if url:
            Performer.objects.filter(pk=performer.pk).update(bg_image=url)
            performer.bg_image = url
            return url

    downloaded = _download_image(source_url)
    if not downloaded:
        return None
    content, content_type = downloaded
    ext = mimetypes.guess_extension(content_type) or '.jpg'
    if ext == '.jpe':
        ext = '.jpg'
    library_path = team_bg_library_path(performer.performer_id, ext)

    tmp = writable_staging_dir('tmp-team-bg') / f'{performer.performer_id}{ext}'
    tmp.write_bytes(content)
    label = (performer.name or performer.performer_id)[:255]
    try:
        asset, _created = import_site_image_file(
            tmp,
            library_path,
            force=True,
            alt_text=f'{label} card background',
        )
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass

    public_url = asset_public_url(asset, None)
    if not public_url:
        uploaded = SimpleUploadedFile(
            name=tmp.name,
            content=content,
            content_type=content_type,
        )
        from cms.media_assets import persist_cms_media

        asset = persist_cms_media(
            uploaded,
            seo_filename=slugify(performer.name or performer.performer_id)[:120] + '-bg',
            alt_text=label,
        )
        asset.library_path = library_path
        asset.save(update_fields=['library_path', 'updated_at'])
        public_url = asset_public_url(asset, None)

    if public_url:
        Performer.objects.filter(pk=performer.pk).update(bg_image=public_url)
        performer.bg_image = public_url
    return public_url


def ensure_performer_for_team(team_id: str, team_name: str) -> Performer:
    tid = (team_id or '').strip()
    name = (team_name or '').strip()
    performer = Performer.objects.filter(performer_id=tid).first()
    if performer is None:
        performer = Performer(performer_id=tid, name=name)
        performer.save()
        return performer
    if name and not (performer.name or '').strip():
        performer.name = name
        performer.save(update_fields=['name', 'synced_at'])
    return performer
