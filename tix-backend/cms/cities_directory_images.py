"""Cities directory (/cities) scraped images → S3 + CMS background_image_url / bg_image."""

from __future__ import annotations

from pathlib import Path

from cms.pages.kinds import DIRECTORY_CITIES
from cms.place_directory_images import (
    apply_directory_images_to_cms,
    detect_scrape_source,
    directory_public_url,
    import_directory_library_files,
    import_scraped_directory_files,
    sync_directory_scraped_files,
)

LIBRARY_PREFIX = 'more-tickets/cities'

SECTION_SCRAPE_FILES: dict[str, str] = {
    'hero': f'{LIBRARY_PREFIX}/directory/hero.jpg',
    'content-intro': f'{LIBRARY_PREFIX}/directory/content-intro.jpg',
    'middle-east-gulf': f'{LIBRARY_PREFIX}/sections/middle-east-gulf.jpg',
    'united-kingdom-cities': f'{LIBRARY_PREFIX}/sections/united-kingdom-cities.jpg',
    'germany-cities': f'{LIBRARY_PREFIX}/sections/germany-cities.jpg',
    'france-spain-italy-cities': f'{LIBRARY_PREFIX}/sections/france-spain-italy-cities.jpg',
    'europe-capitals': f'{LIBRARY_PREFIX}/sections/europe-capitals.jpg',
    'why-us': f'{LIBRARY_PREFIX}/sections/why-us.jpg',
}

FEATURE_THUMBNAIL_SECTIONS = (
    'middle-east-gulf',
    'united-kingdom-cities',
    'germany-cities',
    'france-spain-italy-cities',
    'europe-capitals',
)

SECTION_REMOTE_SOURCES: dict[str, str | list[str]] = {
    'hero': 'https://images.pexels.com/photos/460672/pexels-photo-460672.jpeg?auto=compress&cs=tinysrgb&w=2400',
    'content-intro': [
        'https://images.pexels.com/photos/64287/pexels-photo-64287.jpeg?auto=compress&cs=tinysrgb&w=1600',
        'https://images.pexels.com/photos/466685/pexels-photo-466685.jpeg?auto=compress&cs=tinysrgb&w=1600',
    ],
    'why-us': 'https://images.pexels.com/photos/362110/pexels-photo-362110.jpeg?auto=compress&cs=tinysrgb&w=2400',
    'middle-east-gulf': 'https://images.pexels.com/photos/2044434/pexels-photo-2044434.jpeg?auto=compress&cs=tinysrgb&w=1600',
    'united-kingdom-cities': 'https://images.pexels.com/photos/672532/pexels-photo-672532.jpeg?auto=compress&cs=tinysrgb&w=1600',
    'germany-cities': 'https://images.pexels.com/photos/109629/pexels-photo-109629.jpeg?auto=compress&cs=tinysrgb&w=1600',
    'france-spain-italy-cities': 'https://images.pexels.com/photos/338515/pexels-photo-338515.jpeg?auto=compress&cs=tinysrgb&w=1600',
    'europe-capitals': 'https://images.pexels.com/photos/1549326/pexels-photo-1549326.jpeg?auto=compress&cs=tinysrgb&w=1600',
}

THUMBNAIL_REMOTE_SOURCES: dict[str, str] = {
    'middle-east-gulf__abu-dhabi.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Abu_Dhabi_Skyline.jpg?width=1200',
    'middle-east-gulf__dubai.jpg': 'https://images.pexels.com/photos/2044434/pexels-photo-2044434.jpeg?auto=compress&cs=tinysrgb&w=1200',
    'middle-east-gulf__doha.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Doha_Skyline.jpg?width=1200',
    'united-kingdom-cities__london.jpg': 'https://images.pexels.com/photos/460672/pexels-photo-460672.jpeg?auto=compress&cs=tinysrgb&w=1200',
    'united-kingdom-cities__manchester.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Manchester_Skyline.jpg?width=1200',
    'united-kingdom-cities__liverpool.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Liverpool_Pier_Head.jpg?width=1200',
    'germany-cities__berlin.jpg': 'https://images.pexels.com/photos/109629/pexels-photo-109629.jpeg?auto=compress&cs=tinysrgb&w=1200',
    'germany-cities__munich.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Munich_skyline.jpg?width=1200',
    'germany-cities__dortmund.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Westfalenstadion.jpg?width=1200',
    'france-spain-italy-cities__paris.jpg': 'https://images.pexels.com/photos/338515/pexels-photo-338515.jpeg?auto=compress&cs=tinysrgb&w=1200',
    'france-spain-italy-cities__lyon.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Lyon_France.jpg?width=1200',
    'france-spain-italy-cities__barcelona.jpg': 'https://images.pexels.com/photos/1388030/pexels-photo-1388030.jpeg?auto=compress&cs=tinysrgb&w=1200',
    'europe-capitals__dublin.jpg': "https://commons.wikimedia.org/wiki/Special:FilePath/Ha'penny_Bridge%2C_Dublin.jpg?width=1200",
    'europe-capitals__istanbul.jpg': 'https://images.pexels.com/photos/1549326/pexels-photo-1549326.jpeg?auto=compress&cs=tinysrgb&w=1200',
    'europe-capitals__warsaw.jpg': 'https://commons.wikimedia.org/wiki/Special:FilePath/Warsaw_skyline.jpg?width=1200',
}


def cities_directory_public_url(relative: str) -> str:
    return directory_public_url(LIBRARY_PREFIX, relative)


def default_scrape_source_root() -> Path:
    return detect_scrape_source('tmp-cities-scraped-images', 'CITIES_SCRAPE_IMAGES_SOURCE')


def sync_scraped_files_to_site_images(source_root: Path) -> list[str]:
    return sync_directory_scraped_files(
        source_root,
        library_prefix=LIBRARY_PREFIX,
        section_files=SECTION_SCRAPE_FILES,
        thumbnail_sections=FEATURE_THUMBNAIL_SECTIONS,
    )


def import_cities_from_scrape(source_root: Path, *, force: bool = False) -> dict[str, str]:
    return import_scraped_directory_files(
        source_root,
        library_prefix=LIBRARY_PREFIX,
        section_files=SECTION_SCRAPE_FILES,
        thumbnail_sections=FEATURE_THUMBNAIL_SECTIONS,
        force=force,
    )


def import_cities_directory_library_files(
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


def apply_cities_directory_images_to_cms(uploaded_urls: dict[str, str] | None = None) -> dict[str, int]:
    return apply_directory_images_to_cms(
        page_slug=DIRECTORY_CITIES,
        library_prefix=LIBRARY_PREFIX,
        section_files=SECTION_SCRAPE_FILES,
        thumbnail_sections=FEATURE_THUMBNAIL_SECTIONS,
        href_prefix='cities',
        uploaded_urls=uploaded_urls,
    )
