"""Shared scrape → S3 → CMS wiring for More Tickets directory pages."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import requests
from django.conf import settings

from cms.media_assets import asset_public_url, import_site_image_file
from cms.models import PageSection, SectionItem, SitePage

_SESSION = requests.Session()
_SESSION.headers.update(
    {
        'User-Agent': '1boxoffice-cms/1.0 (+https://1boxoffice.vercel.app/)',
        'Accept': 'image/*,*/*;q=0.8',
    }
)


def _is_under_api_root(path: Path) -> bool:
    try:
        path.resolve().relative_to(Path(settings.BASE_DIR).resolve())
        return True
    except ValueError:
        return False


def _dir_is_writable(path: Path) -> bool:
    if not _is_under_api_root(path):
        return False
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / '.write-test'
        probe.write_text('ok', encoding='utf-8')
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _site_images_root() -> Path:
    """Local staging only inside the API repo. Never /var/www/html/site_images."""
    fallback = Path(settings.BASE_DIR).resolve() / 'tmp-site-images'
    configured = Path(settings.SITE_IMAGES_ROOT).resolve()
    if _dir_is_writable(configured):
        return configured
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def directory_public_url(library_prefix: str, relative: str) -> str:
    relative = relative.replace('\\', '/').strip().lstrip('/')
    if relative.startswith('more-tickets/'):
        return f'/images/{relative}'
    return f'/images/{library_prefix}/{relative}'


def detect_scrape_source(folder_name: str, env_name: str) -> Path:
    env = os.environ.get(env_name, '').strip()
    if env:
        return Path(env).expanduser().resolve()
    base = Path(settings.BASE_DIR).resolve()
    candidates = [
        base.parent.parent / '1boxoffice_Website' / '1boxV3' / folder_name,
        base.parent / '1boxV3' / folder_name,
        base / folder_name,
    ]
    for path in candidates:
        if path.is_dir():
            return path
    # API-only servers (e.g. /var/www/html/1boxV3-api) have no frontend checkout.
    # Stage downloads inside the API repo, which the deploy user can write.
    return base / folder_name


def scrape_section_filename(section_key: str) -> str:
    return {
        'hero': 'hero.jpg',
        'content-intro': 'content-intro.jpg',
    }.get(section_key, f'{section_key}.jpg')


def download_remote_image(urls: str | list[str], dest: Path, *, force: bool = False) -> bool:
    """Download the first working URL into dest. Returns True on success."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and not force and dest.stat().st_size >= 1024:
        return True
    candidates = [urls] if isinstance(urls, str) else [u for u in urls if u]
    last_error: Exception | None = None
    for url in candidates:
        try:
            response = _SESSION.get(url, timeout=90, allow_redirects=True)
            response.raise_for_status()
        except requests.RequestException as exc:
            last_error = exc
            continue
        content = response.content
        if len(content) < 1024:
            continue
        dest.write_bytes(content)
        return True
    if last_error:
        raise last_error
    return False


def scrape_remote_catalog(
    dest_root: Path,
    *,
    section_sources: dict[str, str | list[str]],
    thumbnail_sources: dict[str, str] | None = None,
    force: bool = False,
) -> dict[str, int]:
    """Download section JPGs and optional feature-thumbnails into dest_root."""
    dest_root.mkdir(parents=True, exist_ok=True)
    stats = {'written': 0, 'skipped': 0, 'failed': 0}
    for section_key, urls in section_sources.items():
        outfile = dest_root / scrape_section_filename(section_key)
        try:
            existed = outfile.is_file() and not force
            ok = download_remote_image(urls, outfile, force=force)
        except requests.RequestException:
            stats['failed'] += 1
            continue
        if not ok:
            stats['failed'] += 1
        elif existed:
            stats['skipped'] += 1
        else:
            stats['written'] += 1
    for filename, url in (thumbnail_sources or {}).items():
        outfile = dest_root / 'feature-thumbnails' / filename
        try:
            existed = outfile.is_file() and not force
            ok = download_remote_image(url, outfile, force=force)
        except requests.RequestException:
            stats['failed'] += 1
            continue
        if not ok:
            stats['failed'] += 1
        elif existed:
            stats['skipped'] += 1
        else:
            stats['written'] += 1
    return stats


def import_scraped_directory_files(
    source_root: Path,
    *,
    library_prefix: str,
    section_files: dict[str, str],
    thumbnail_sections: tuple[str, ...] = (),
    force: bool = False,
) -> dict[str, str]:
    """Upload scrape-folder JPGs to S3 (cms_media_assets) without writing SITE_IMAGES_ROOT."""
    source_root = source_root.resolve()
    if not source_root.is_dir():
        raise FileNotFoundError(f'Scrape folder not found: {source_root}')
    urls: dict[str, str] = {}
    for section_key, library_path in section_files.items():
        src = source_root / scrape_section_filename(section_key)
        if not src.is_file():
            continue
        asset, _created = import_site_image_file(src, library_path, force=force)
        urls[library_path] = asset_public_url(asset)
    thumb_dir = source_root / 'feature-thumbnails'
    if thumb_dir.is_dir():
        for path in sorted(thumb_dir.glob('*.jpg')):
            name = path.name
            if '__' not in name:
                continue
            section, slug_part = name.split('__', 1)
            slug = slug_part.removesuffix('.jpg')
            if thumbnail_sections and section not in thumbnail_sections:
                continue
            library_path = f'{library_prefix}/thumbnails/{section}/{slug}.jpg'
            asset, _created = import_site_image_file(path, library_path, force=force)
            urls[library_path] = asset_public_url(asset)
    return urls


def sync_directory_scraped_files(
    source_root: Path,
    *,
    library_prefix: str,
    section_files: dict[str, str],
    thumbnail_sections: tuple[str, ...],
) -> list[str]:
    source_root = source_root.resolve()
    if not source_root.is_dir():
        raise FileNotFoundError(f'Scrape folder not found: {source_root}')

    dest_root = _site_images_root()
    touched: list[str] = []

    for section_key, library_path in section_files.items():
        src = source_root / scrape_section_filename(section_key)
        if not src.is_file():
            continue
        dest = dest_root / library_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        touched.append(library_path)

    thumb_dir = source_root / 'feature-thumbnails'
    if thumb_dir.is_dir():
        for path in sorted(thumb_dir.glob('*.jpg')):
            name = path.name
            if '__' not in name:
                continue
            section, slug_part = name.split('__', 1)
            slug = slug_part.removesuffix('.jpg')
            if section not in thumbnail_sections:
                continue
            library_path = f'{library_prefix}/thumbnails/{section}/{slug}.jpg'
            dest = dest_root / library_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
            touched.append(library_path)

    return touched


def import_directory_library_files(
    library_paths: list[str] | None,
    *,
    library_prefix: str,
    section_files: dict[str, str],
    force: bool = False,
) -> dict[str, str]:
    root = _site_images_root()
    paths = list(library_paths or section_files.values())
    thumb_root = root / library_prefix / 'thumbnails'
    if thumb_root.is_dir():
        for path in sorted(thumb_root.rglob('*.jpg')):
            rel = path.relative_to(root).as_posix()
            if rel not in paths:
                paths.append(rel)

    urls: dict[str, str] = {}
    for library_path in paths:
        absolute = root / library_path
        if not absolute.is_file():
            continue
        asset, _created = import_site_image_file(absolute, library_path, force=force)
        urls[library_path] = asset_public_url(asset)
    return urls


def _cms_image_value(library_path: str, uploaded_urls: dict[str, str], library_prefix: str) -> str:
    if library_path in uploaded_urls and uploaded_urls[library_path]:
        return uploaded_urls[library_path]
    return directory_public_url(library_prefix, library_path)


def _apply_section_image(section: PageSection, image_value: str) -> None:
    extra = dict(section.extra or {})
    extra['background_image'] = image_value
    extra['bg_image'] = image_value
    extra['image_url'] = image_value
    section.background_image_url = image_value
    section.extra = extra
    section.save(update_fields=['background_image_url', 'extra', 'updated_at'])


def _item_href_slug(href: str, prefix: str) -> str:
    href = (href or '').strip().rstrip('/')
    marker = f'/{prefix}/'
    if marker in href:
        return href.split(marker, 1)[-1].split('?', 1)[0]
    return href.lstrip('/')


def _apply_item_image(item: SectionItem, image_value: str) -> None:
    extra = dict(item.extra or {})
    extra['bg_image'] = image_value
    extra['image_url'] = image_value
    item.image_url = image_value
    item.bg_image = image_value
    item.extra = extra
    item.save(update_fields=['image_url', 'bg_image', 'extra', 'updated_at'])


def apply_directory_images_to_cms(
    *,
    page_slug: str,
    library_prefix: str,
    section_files: dict[str, str],
    thumbnail_sections: tuple[str, ...],
    href_prefix: str,
    uploaded_urls: dict[str, str] | None = None,
) -> dict[str, int]:
    uploaded_urls = uploaded_urls or {}
    page = SitePage.objects.filter(slug=page_slug).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={page_slug!r}')

    stats = {'sections': 0, 'items': 0}

    for section_key, library_path in section_files.items():
        section = PageSection.objects.filter(page=page, key=section_key).first()
        if section is None:
            continue
        if library_path not in uploaded_urls:
            continue
        image_value = uploaded_urls[library_path]
        _apply_section_image(section, image_value)
        stats['sections'] += 1

    for section_key in thumbnail_sections:
        section = PageSection.objects.filter(page=page, key=section_key).first()
        if section is None:
            continue
        for item in section.items.all():
            slug = _item_href_slug(item.href, href_prefix)
            if not slug:
                continue
            library_path = f'{library_prefix}/thumbnails/{section_key}/{slug}.jpg'
            if library_path not in uploaded_urls:
                continue
            image_value = uploaded_urls[library_path]
            _apply_item_image(item, image_value)
            stats['items'] += 1

    return stats
