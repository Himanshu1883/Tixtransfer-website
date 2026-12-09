"""Countries directory (/countries) scraped images → S3 + CMS background_image_url / bg_image."""

from __future__ import annotations

from pathlib import Path

from cms.pages.kinds import DIRECTORY_COUNTRIES
from cms.place_directory_images import (
    apply_directory_images_to_cms,
    detect_scrape_source,
    directory_public_url,
    import_directory_library_files,
    import_scraped_directory_files,
    sync_directory_scraped_files,
)

LIBRARY_PREFIX = 'more-tickets/countries'

SECTION_SCRAPE_FILES: dict[str, str] = {
    'hero': f'{LIBRARY_PREFIX}/directory/hero.jpg',
    'content-intro': f'{LIBRARY_PREFIX}/directory/content-intro.jpg',
    'browse-europe': f'{LIBRARY_PREFIX}/sections/browse-europe.jpg',
    'browse-middle-east': f'{LIBRARY_PREFIX}/sections/browse-middle-east.jpg',
    'why-us': f'{LIBRARY_PREFIX}/sections/why-us.jpg',
}

FEATURE_THUMBNAIL_SECTIONS = (
    'browse-europe',
    'browse-middle-east',
)

SECTION_REMOTE_SOURCES: dict[str, str | list[str]] = {
    'hero': 'https://images.pexels.com/photos/1486222/pexels-photo-1486222.jpeg?auto=compress&cs=tinysrgb&w=2400',
    'content-intro': 'https://images.pexels.com/photos/28808436/pexels-photo-28808436.jpeg?auto=compress&cs=tinysrgb&w=1600',
    'why-us': 'https://images.pexels.com/photos/362110/pexels-photo-362110.jpeg?auto=compress&cs=tinysrgb&w=2400',
    'browse-europe': [
        'https://images.pexels.com/photos/39757690/pexels-photo-39757690.jpeg?auto=compress&cs=tinysrgb&w=1600',
        'https://images.pexels.com/photos/41257/pexels-photo-41257.jpeg?auto=compress&cs=tinysrgb&w=1600',
    ],
    'browse-middle-east': 'https://images.pexels.com/photos/2044434/pexels-photo-2044434.jpeg?auto=compress&cs=tinysrgb&w=1600',
}

THUMBNAIL_REMOTE_SOURCES: dict[str, str] = {
    'browse-europe__united-kingdom.jpg': 'https://images.pexels.com/photos/460672/pexels-photo-460672.jpeg?auto=compress&cs=tinysrgb&w=1200',
    'browse-europe__ireland.jpg': "https://commons.wikimedia.org/wiki/Special:FilePath/Ha'penny_Bridge%2C_Dublin.jpg?width=1200",
    'browse-europe__spain.jpg': 'https://images.pexels.com/photos/1388030/pexels-photo-1388030.jpeg?auto=compress&cs=tinysrgb&w=1200',
    'browse-middle-east__united-arab-emirates.jpg': 'https://images.pexels.com/photos/2044434/pexels-photo-2044434.jpeg?auto=compress&cs=tinysrgb&w=1200',
    'browse-middle-east__qatar.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Doha_Skyline.jpg?width=1200',
}


def countries_directory_public_url(relative: str) -> str:
    return directory_public_url(LIBRARY_PREFIX, relative)


def default_scrape_source_root() -> Path:
    return detect_scrape_source('tmp-countries-scraped-images', 'COUNTRIES_SCRAPE_IMAGES_SOURCE')


def sync_scraped_files_to_site_images(source_root: Path) -> list[str]:
    return sync_directory_scraped_files(
        source_root,
        library_prefix=LIBRARY_PREFIX,
        section_files=SECTION_SCRAPE_FILES,
        thumbnail_sections=FEATURE_THUMBNAIL_SECTIONS,
    )


def import_countries_from_scrape(source_root: Path, *, force: bool = False) -> dict[str, str]:
    return import_scraped_directory_files(
        source_root,
        library_prefix=LIBRARY_PREFIX,
        section_files=SECTION_SCRAPE_FILES,
        thumbnail_sections=FEATURE_THUMBNAIL_SECTIONS,
        force=force,
    )


def import_countries_directory_library_files(
    library_paths: list[str] | None = None,
    *,
    force: bool = False,
) -> dict[str, str]:
    return import_directory_library_files(
        library_paths,
        library_prefix=LIBRARY_PREFIX,
        section_files=SECTION_SCRAPE_FILES,
        force=force,
    )


def apply_countries_directory_images_to_cms(uploaded_urls: dict[str, str] | None = None) -> dict[str, int]:
    return apply_directory_images_to_cms(
        page_slug=DIRECTORY_COUNTRIES,
        library_prefix=LIBRARY_PREFIX,
        section_files=SECTION_SCRAPE_FILES,
        thumbnail_sections=FEATURE_THUMBNAIL_SECTIONS,
        href_prefix='countries',
        uploaded_urls=uploaded_urls,
    )
