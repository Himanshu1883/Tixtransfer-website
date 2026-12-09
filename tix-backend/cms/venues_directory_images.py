"""Venues directory (/venues) scraped images → site_images library paths, S3 import, CMS rows."""

from __future__ import annotations

import shutil
from pathlib import Path

from django.conf import settings

from cms.media_assets import asset_public_url, import_site_image_file
from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_VENUES
from cms.place_directory_images import detect_scrape_source, import_scraped_directory_files

LIBRARY_PREFIX = 'more-tickets/venues'

# Scrape output filenames (under tmp-venues-scraped-images/) → library path under SITE_IMAGES_ROOT.
SECTION_SCRAPE_FILES: dict[str, str] = {
    'hero': f'{LIBRARY_PREFIX}/directory/hero.jpg',
    'content-intro': f'{LIBRARY_PREFIX}/directory/content-intro.jpg',
    'premier-league-grounds': f'{LIBRARY_PREFIX}/sections/premier-league-grounds.jpg',
    'european-grounds': f'{LIBRARY_PREFIX}/sections/european-grounds.jpg',
    'world-cup-stadiums': f'{LIBRARY_PREFIX}/sections/world-cup-stadiums.jpg',
    'arenas': f'{LIBRARY_PREFIX}/sections/arenas.jpg',
    'international-fans': f'{LIBRARY_PREFIX}/sections/international-fans.jpg',
    'why-us': f'{LIBRARY_PREFIX}/sections/why-us.jpg',
}

FEATURE_THUMBNAIL_SECTIONS = (
    'premier-league-grounds',
    'european-grounds',
    'world-cup-stadiums',
)

SECTION_REMOTE_SOURCES: dict[str, str | list[str]] = {
    'hero': [
        'https://images.pexels.com/photos/39757690/pexels-photo-39757690.jpeg?auto=compress&cs=tinysrgb&w=2400',
        'https://images.pexels.com/photos/41257/pexels-photo-41257.jpeg?auto=compress&cs=tinysrgb&w=2400',
    ],
    'content-intro': 'https://images.pexels.com/photos/1615842/pexels-photo-1615842.jpeg?auto=compress&cs=tinysrgb&w=1600',
    'premier-league-grounds': 'https://images.pexels.com/photos/11014210/pexels-photo-11014210.jpeg?auto=compress&cs=tinysrgb&w=1600',
    'european-grounds': 'https://images.pexels.com/photos/1103969/pexels-photo-1103969.jpeg?auto=compress&cs=tinysrgb&w=1600',
    'world-cup-stadiums': 'https://commons.wikimedia.org/wiki/Special:FilePath/Estadio_Azteca_07b.jpg',
    'arenas': 'https://images.pexels.com/photos/14373428/pexels-photo-14373428.jpeg?auto=compress&cs=tinysrgb&w=1600',
    'international-fans': 'https://images.pexels.com/photos/5699979/pexels-photo-5699979.jpeg?auto=compress&cs=tinysrgb&w=1600',
    'why-us': 'https://images.pexels.com/photos/30651230/pexels-photo-30651230.jpeg?auto=compress&cs=tinysrgb&w=2400',
}

THUMBNAIL_REMOTE_SOURCES: dict[str, str] = {
    'premier-league-grounds__anfield.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Liverpool_anfield_road_stadium.jpg?width=1200',
    'premier-league-grounds__emirates-stadium.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Emirates_Stadium%2C_Arsenal%27s_home_ground.jpg?width=1200',
    'premier-league-grounds__etihad-stadium.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Manchester_city_etihad_stadium_%28cropped%29.jpg?width=1200',
    'european-grounds__allianz-arena.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Allianz-Arena-M%C3%BCnchen.jpg?width=1200',
    'european-grounds__allianz-stadium.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Turin_Juventus_Stadium_1.jpg?width=1200',
    'european-grounds__deutsche-bank-park.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Deutsche_bank_park.jpg?width=1200',
    'world-cup-stadiums__estadio-azteca.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Estadio_Azteca_07b.jpg?width=1200',
    'world-cup-stadiums__at-t-stadium.jpg': 'https://images.pexels.com/photos/7738883/pexels-photo-7738883.jpeg?auto=compress&cs=tinysrgb&w=1200',
    'world-cup-stadiums__arrowhead-stadium.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Kansas_City_Arrowhead_Stadium.jpg?width=1200',
}


def venues_directory_public_url(relative: str) -> str:
    """Public `/images/…` path rewritten to S3 in API responses."""
    relative = relative.replace('\\', '/').strip().lstrip('/')
    if relative.startswith('more-tickets/'):
        return f'/images/{relative}'
    return f'/images/{LIBRARY_PREFIX}/{relative}'


def default_scrape_source_root() -> Path:
    return detect_scrape_source('tmp-venues-scraped-images', 'VENUES_SCRAPE_IMAGES_SOURCE')


def _site_images_root() -> Path:
    from cms.place_directory_images import _site_images_root as shared_root

    return shared_root()


def sync_scraped_files_to_site_images(source_root: Path) -> list[str]:
    """Copy scraped JPGs into SITE_IMAGES_ROOT; return library paths touched."""
    source_root = source_root.resolve()
    if not source_root.is_dir():
        raise FileNotFoundError(f'Scrape folder not found: {source_root}')

    dest_root = _site_images_root()
    touched: list[str] = []

    for section_key, library_path in SECTION_SCRAPE_FILES.items():
        scrape_name = {
            'hero': 'hero.jpg',
            'content-intro': 'content-intro.jpg',
        }.get(section_key, f'{section_key}.jpg')
        src = source_root / scrape_name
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
            if section not in FEATURE_THUMBNAIL_SECTIONS:
                continue
            library_path = f'{LIBRARY_PREFIX}/thumbnails/{section}/{slug}.jpg'
            dest = dest_root / library_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
            touched.append(library_path)

    return touched


def import_venues_from_scrape(source_root: Path, *, force: bool = False) -> dict[str, str]:
    return import_scraped_directory_files(
        source_root,
        library_prefix=LIBRARY_PREFIX,
        section_files=SECTION_SCRAPE_FILES,
        thumbnail_sections=FEATURE_THUMBNAIL_SECTIONS,
        force=force,
    )


def import_venues_directory_library_files(
    library_paths: list[str] | None = None,
    *,
    force: bool = False,
) -> dict[str, str]:
    """
    Upload library files to S3 (or local media). Returns library_path → stored public URL
    (absolute when asset has public_url).
    """
    root = _site_images_root()
    paths = library_paths or list(SECTION_SCRAPE_FILES.values())
    thumb_root = root / LIBRARY_PREFIX / 'thumbnails'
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


def _cms_image_value(library_path: str, uploaded_urls: dict[str, str]) -> str:
    """Prefer S3 URL in DB when uploaded; else `/images/…` for rewrite at read time."""
    if library_path in uploaded_urls and uploaded_urls[library_path]:
        return uploaded_urls[library_path]
    return venues_directory_public_url(library_path)


def _apply_section_image(section: PageSection, image_value: str) -> None:
    extra = dict(section.extra or {})
    extra['background_image'] = image_value
    extra['bg_image'] = image_value
    section.background_image_url = image_value
    section.extra = extra
    section.save(update_fields=['background_image_url', 'extra', 'updated_at'])


def _item_href_slug(href: str) -> str:
    href = (href or '').strip().rstrip('/')
    if '/venues/' in href:
        return href.split('/venues/', 1)[-1].split('?', 1)[0]
    return href.lstrip('/')


def _apply_item_image(item: SectionItem, image_value: str) -> None:
    extra = dict(item.extra or {})
    extra['bg_image'] = image_value
    extra['image_url'] = image_value
    item.image_url = image_value
    item.bg_image = image_value
    item.extra = extra
    item.save(update_fields=['image_url', 'bg_image', 'extra', 'updated_at'])


def apply_venues_directory_images_to_cms(uploaded_urls: dict[str, str] | None = None) -> dict[str, int]:
    """Patch venues directory PageSections / items with background_image_url and bg_image."""
    uploaded_urls = uploaded_urls or {}
    page = SitePage.objects.filter(slug=DIRECTORY_VENUES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_VENUES!r}')

    stats = {'sections': 0, 'items': 0}

    for section_key, library_path in SECTION_SCRAPE_FILES.items():
        section = PageSection.objects.filter(page=page, key=section_key).first()
        if section is None:
            continue
        if library_path not in uploaded_urls:
            continue
        image_value = uploaded_urls[library_path]
        _apply_section_image(section, image_value)
        stats['sections'] += 1

    for section_key in FEATURE_THUMBNAIL_SECTIONS:
        section = PageSection.objects.filter(page=page, key=section_key).first()
        if section is None:
            continue
        for item in section.items.all():
            slug = _item_href_slug(item.href)
            if not slug:
                continue
            library_path = f'{LIBRARY_PREFIX}/thumbnails/{section_key}/{slug}.jpg'
            if library_path not in uploaded_urls:
                continue
            image_value = uploaded_urls[library_path]
            _apply_item_image(item, image_value)
            stats['items'] += 1

    return stats
