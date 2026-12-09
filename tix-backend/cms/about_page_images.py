"""About page (/about) section images → S3 + CMS background_image_url / bg_image."""

from __future__ import annotations

from pathlib import Path

from cms.place_directory_images import (
    apply_directory_images_to_cms,
    detect_scrape_source,
    directory_public_url,
    import_directory_library_files,
    import_scraped_directory_files,
    sync_directory_scraped_files,
)

PAGE_SLUG = 'about-us'
LIBRARY_PREFIX = 'more-tickets/about'

SECTION_SCRAPE_FILES: dict[str, str] = {
    'hero': f'{LIBRARY_PREFIX}/hero.jpg',
    'foundation-and-evolution': f'{LIBRARY_PREFIX}/sections/foundation-and-evolution.jpg',
    'our-presence-across-the-globe': f'{LIBRARY_PREFIX}/sections/our-presence-across-the-globe.jpg',
    'global-presence-and-strategic-connections': (
        f'{LIBRARY_PREFIX}/sections/global-presence-and-strategic-connections.jpg'
    ),
    'seamless-services-across-borders': f'{LIBRARY_PREFIX}/sections/seamless-services-across-borders.jpg',
    'customer-centric-approach': f'{LIBRARY_PREFIX}/sections/customer-centric-approach.jpg',
    'our-values': f'{LIBRARY_PREFIX}/sections/our-values.jpg',
    'trust-safety': f'{LIBRARY_PREFIX}/sections/trust-safety.jpg',
    'why-us': f'{LIBRARY_PREFIX}/sections/why-us.jpg',
    'partnerships': f'{LIBRARY_PREFIX}/sections/partnerships.jpg',
}

# Curated stock / Wikimedia photos (ticketing, stadiums, global fans).
SECTION_REMOTE_SOURCES: dict[str, str] = {
    'hero': (
        'https://upload.wikimedia.org/wikipedia/commons/thumb/f/f8/'
        'Liverpool_anfield_road_stadium.jpg/1920px-Liverpool_anfield_road_stadium.jpg'
    ),
    'foundation-and-evolution': (
        'https://upload.wikimedia.org/wikipedia/commons/thumb/6/6d/'
        'Stade_Bollaert_Delelis.JPG/1920px-Stade_Bollaert_Delelis.JPG'
    ),
    'our-presence-across-the-globe': (
        'https://upload.wikimedia.org/wikipedia/commons/thumb/9/97/'
        'The_Earth_seen_from_Apollo_17.jpg/1920px-The_Earth_seen_from_Apollo_17.jpg'
    ),
    'global-presence-and-strategic-connections': (
        'https://images.pexels.com/photos/270085/pexels-photo-270085.jpeg'
        '?auto=compress&cs=tinysrgb&w=2400'
    ),
    'seamless-services-across-borders': (
        'https://images.pexels.com/photos/7991579/pexels-photo-7991579.jpeg'
        '?auto=compress&cs=tinysrgb&w=2400'
    ),
    'customer-centric-approach': (
        'https://images.pexels.com/photos/3184418/pexels-photo-3184418.jpeg'
        '?auto=compress&cs=tinysrgb&w=2400'
    ),
    'our-values': (
        'https://upload.wikimedia.org/wikipedia/commons/thumb/6/6c/'
        'Emirates_Stadium_-_geograph.org.uk_-_5104036.jpg/1920px-'
        'Emirates_Stadium_-_geograph.org.uk_-_5104036.jpg'
    ),
    'trust-safety': (
        'https://upload.wikimedia.org/wikipedia/commons/thumb/6/68/'
        'Liverpool_v_Chelsea%2C_2005.jpg/1920px-Liverpool_v_Chelsea%2C_2005.jpg'
    ),
    'why-us': (
        'https://images.pexels.com/photos/362110/pexels-photo-362110.jpeg'
        '?auto=compress&cs=tinysrgb&w=2400'
    ),
    'partnerships': (
        'https://upload.wikimedia.org/wikipedia/commons/thumb/6/69/'
        'Hermandad_-_friendship.jpg/1920px-Hermandad_-_friendship.jpg'
    ),
}


def section_files_for_keys(section_keys: list[str] | None = None) -> dict[str, str]:
    """Subset of SECTION_SCRAPE_FILES for one-off scrape/import (e.g. partnerships only)."""
    if not section_keys:
        return dict(SECTION_SCRAPE_FILES)
    missing = [key for key in section_keys if key not in SECTION_SCRAPE_FILES]
    if missing:
        raise ValueError(f'Unknown about section key(s): {", ".join(missing)}')
    return {key: SECTION_SCRAPE_FILES[key] for key in section_keys}


def remote_sources_for_keys(section_keys: list[str] | None = None) -> dict[str, str]:
    if not section_keys:
        return dict(SECTION_REMOTE_SOURCES)
    missing = [key for key in section_keys if key not in SECTION_REMOTE_SOURCES]
    if missing:
        raise ValueError(f'No remote source for section key(s): {", ".join(missing)}')
    return {key: SECTION_REMOTE_SOURCES[key] for key in section_keys}


def about_page_public_url(relative: str) -> str:
    return directory_public_url(LIBRARY_PREFIX, relative)


def default_scrape_source_root() -> Path:
    return detect_scrape_source('tmp-about-scraped-images', 'ABOUT_SCRAPE_IMAGES_SOURCE')


def sync_scraped_files_to_site_images(source_root: Path) -> list[str]:
    return sync_directory_scraped_files(
        source_root,
        library_prefix=LIBRARY_PREFIX,
        section_files=SECTION_SCRAPE_FILES,
        thumbnail_sections=(),
    )


def import_about_page_from_scrape(
    source_root: Path,
    *,
    force: bool = False,
    section_files: dict[str, str] | None = None,
) -> dict[str, str]:
    return import_scraped_directory_files(
        source_root,
        library_prefix=LIBRARY_PREFIX,
        section_files=section_files or SECTION_SCRAPE_FILES,
        thumbnail_sections=(),
        force=force,
    )


def import_about_page_library_files(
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


def apply_about_page_images_to_cms(
    uploaded_urls: dict[str, str] | None = None,
    *,
    section_files: dict[str, str] | None = None,
) -> dict[str, int]:
    return apply_directory_images_to_cms(
        page_slug=PAGE_SLUG,
        library_prefix=LIBRARY_PREFIX,
        section_files=section_files or SECTION_SCRAPE_FILES,
        thumbnail_sections=(),
        href_prefix='about',
        uploaded_urls=uploaded_urls,
    )
