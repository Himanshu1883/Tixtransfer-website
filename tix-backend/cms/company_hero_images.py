"""Hero background images for company CMS pages (track-order, faqs, sell-tickets)."""

from __future__ import annotations

import shutil
from pathlib import Path

from django.conf import settings

from cms.place_directory_images import (
    _apply_section_image,
    _cms_image_value,
    detect_scrape_source,
    directory_public_url,
    import_directory_library_files,
    import_scraped_directory_files,
)
from cms.models import PageSection, SitePage

LIBRARY_PREFIX = 'more-tickets/company-heroes'

PAGE_SLUGS: tuple[str, ...] = ('track-order', 'faqs', 'sell-tickets')

HERO_LIBRARY_FILES: dict[str, str] = {
    slug: f'{LIBRARY_PREFIX}/{slug}.jpg' for slug in PAGE_SLUGS
}

# Curated stock / Wikimedia (order tracking, help, resale).
PAGE_REMOTE_SOURCES: dict[str, str] = {
    'track-order': (
        'https://images.pexels.com/photos/4391470/pexels-photo-4391470.jpeg'
        '?auto=compress&cs=tinysrgb&w=2400'
    ),
    'faqs': (
        'https://images.pexels.com/photos/7688336/pexels-photo-7688336.jpeg'
        '?auto=compress&cs=tinysrgb&w=2400'
    ),
    'sell-tickets': (
        'https://images.pexels.com/photos/2747449/pexels-photo-2747449.jpeg'
        '?auto=compress&cs=tinysrgb&w=2400'
    ),
}


def company_hero_public_url(relative: str) -> str:
    return directory_public_url(LIBRARY_PREFIX, relative)


def default_scrape_source_root() -> Path:
    return detect_scrape_source('tmp-company-hero-scraped-images', 'COMPANY_HERO_SCRAPE_IMAGES_SOURCE')


def _site_images_root() -> Path:
    from cms.place_directory_images import _site_images_root as shared_root

    return shared_root()


def _normalize_page_slugs(page_slugs: list[str] | None) -> tuple[str, ...]:
    if not page_slugs:
        return PAGE_SLUGS
    allowed = set(PAGE_SLUGS)
    chosen = tuple(slug for slug in page_slugs if slug in allowed)
    return chosen or PAGE_SLUGS


def sync_scraped_files_to_site_images(
    source_root: Path,
    *,
    page_slugs: list[str] | None = None,
) -> list[str]:
    source_root = source_root.resolve()
    if not source_root.is_dir():
        raise FileNotFoundError(f'Scrape folder not found: {source_root}')

    dest_root = _site_images_root()
    touched: list[str] = []

    for slug in _normalize_page_slugs(page_slugs):
        library_path = HERO_LIBRARY_FILES[slug]
        src = source_root / f'{slug}.jpg'
        if not src.is_file():
            continue
        dest = dest_root / library_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        touched.append(library_path)

    return touched


def import_company_heroes_from_scrape(
    source_root: Path,
    *,
    force: bool = False,
    page_slugs: list[str] | None = None,
) -> dict[str, str]:
    mapping = {slug: HERO_LIBRARY_FILES[slug] for slug in _normalize_page_slugs(page_slugs)}
    return import_scraped_directory_files(
        source_root,
        library_prefix=LIBRARY_PREFIX,
        section_files=mapping,
        thumbnail_sections=(),
        force=force,
    )


def import_company_hero_library_files(
    library_paths: list[str] | None = None,
    *,
    force: bool = False,
) -> dict[str, str]:
    return import_directory_library_files(
        library_paths,
        library_prefix=LIBRARY_PREFIX,
        section_files=HERO_LIBRARY_FILES,
        force=force,
    )


def apply_company_hero_images_to_cms(
    uploaded_urls: dict[str, str] | None = None,
    *,
    page_slugs: list[str] | None = None,
) -> dict[str, int]:
    uploaded_urls = uploaded_urls or {}
    stats = {'sections': 0, 'items': 0}

    for slug in _normalize_page_slugs(page_slugs):
        page = SitePage.objects.filter(slug=slug).first()
        if page is None:
            continue
        section = PageSection.objects.filter(page=page, key='hero').first()
        if section is None:
            continue
        library_path = HERO_LIBRARY_FILES[slug]
        image_value = _cms_image_value(library_path, uploaded_urls, LIBRARY_PREFIX)
        _apply_section_image(section, image_value)
        stats['sections'] += 1

    return stats
