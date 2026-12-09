from __future__ import annotations

from cms.pages.catalogs.places import build_place_directory_section_items
from cms.pages.directory import build_directory_section_items
from cms.pages.kinds import (
    DIRECTORY_ARTISTS,
    DIRECTORY_FOOTBALL_TEAMS,
    DIRECTORY_FOOTBALL_TOURNAMENTS,
)
from cms.pages.catalogs.football import (
    FOOTBALL_CATALOG_SECTION_KEYS,
    build_category_hub_catalog_section_items,
    section_uses_football_catalog,
)
from cms.models import PageSection, SitePage
from cms.pages.catalogs.music import MUSIC_CATALOG_SECTION_KEYS, section_uses_music_catalog

FOOTBALL_DIRECTORY_SLUGS = frozenset({DIRECTORY_FOOTBALL_TEAMS, DIRECTORY_FOOTBALL_TOURNAMENTS})


def directory_catalog_nav_slug(page: SitePage) -> str | None:
    if page.slug in FOOTBALL_DIRECTORY_SLUGS:
        return 'football-tickets'
    if page.slug == DIRECTORY_ARTISTS:
        return 'music-show-tickets'
    return None


class _DirectoryCatalogPageProxy:
    """Treat a directory page as a category hub for shared football/music catalog builders."""

    def __init__(self, page: SitePage, nav_slug: str) -> None:
        self.pk = page.pk
        self.slug = page.slug
        self.page_type = SitePage.TYPE_CATEGORY_HUB
        self.extra = {**(page.extra or {}), 'catalog_nav_slug': nav_slug}


def directory_catalog_proxy(page: SitePage) -> _DirectoryCatalogPageProxy | None:
    nav_slug = directory_catalog_nav_slug(page)
    if not nav_slug:
        return None
    return _DirectoryCatalogPageProxy(page, nav_slug)


def directory_uses_football_catalog(section: PageSection, page: SitePage) -> bool:
    if page.page_type != SitePage.TYPE_DIRECTORY or page.slug not in FOOTBALL_DIRECTORY_SLUGS:
        return False
    extra = section.extra or {}
    if extra.get('source') == 'cms':
        return False
    if extra.get('source') == 'catalog':
        return True
    if section.key == 'entity-grid':
        return True
    return section.key in FOOTBALL_CATALOG_SECTION_KEYS


def directory_uses_music_catalog(section: PageSection, page: SitePage) -> bool:
    if page.page_type != SitePage.TYPE_DIRECTORY or page.slug != DIRECTORY_ARTISTS:
        return False
    extra = section.extra or {}
    if extra.get('source') == 'cms':
        return False
    if extra.get('source') == 'catalog':
        return True
    if section.key == 'entity-grid':
        return True
    return section.key in MUSIC_CATALOG_SECTION_KEYS


def build_directory_hub_catalog_section_items(
    section_key: str,
    page: SitePage,
    section: PageSection,
    *,
    apply_hidden: bool = True,
) -> list[dict] | None:
    if section_key == 'entity-grid':
        return build_directory_section_items(section_key, page)

    place_items = build_place_directory_section_items(section_key, page, section)
    if place_items is not None:
        return place_items

    proxy = directory_catalog_proxy(page)
    if proxy is None:
        return None
    if page.slug in FOOTBALL_DIRECTORY_SLUGS and not directory_uses_football_catalog(section, page):
        return None
    if page.slug == DIRECTORY_ARTISTS and not directory_uses_music_catalog(section, page):
        return None
    return build_category_hub_catalog_section_items(
        section_key,
        proxy,
        section,
        apply_hidden=apply_hidden,
    )
