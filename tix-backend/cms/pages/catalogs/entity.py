from __future__ import annotations

from cms.pages.catalogs.directory_hub import (
    build_directory_hub_catalog_section_items,
    directory_uses_football_catalog,
    directory_uses_music_catalog,
)
from cms.pages.catalogs.entity_detail import build_entity_detail_section_items
from cms.pages.catalogs.team_entity import TEAM_ENTITY_SECTION_KEYS, team_entity_uses_catalog
from cms.pages.catalogs.tournament_entity import TOURNAMENT_ENTITY_SECTION_KEYS, tournament_entity_uses_catalog
from cms.pages.kinds import DIRECTORY_ARTISTS, DIRECTORY_FOOTBALL_TEAMS, DIRECTORY_FOOTBALL_TOURNAMENTS
from cms.pages.catalogs.football import FOOTBALL_CATALOG_SECTION_KEYS
from cms.models import PageSection, SitePage
from cms.pages.catalogs.music import MUSIC_CATALOG_SECTION_KEYS

DIRECTORY_CATALOG_SECTION_KEYS = frozenset({'entity-grid'}) | FOOTBALL_CATALOG_SECTION_KEYS | MUSIC_CATALOG_SECTION_KEYS
ENTITY_DETAIL_CATALOG_SECTION_KEYS = frozenset(
    {
        'upcoming-events',
        'upcoming-fixtures',
        'featured-fixtures',
        'related-events',
        'event-facts',
        'browse-other-teams',
        'club-info',
    }
    | frozenset(TEAM_ENTITY_SECTION_KEYS)
    | frozenset(TOURNAMENT_ENTITY_SECTION_KEYS),
)


def section_uses_directory_catalog(section: PageSection, page: SitePage) -> bool:
    if page.page_type != SitePage.TYPE_DIRECTORY:
        return False
    if page.slug in (DIRECTORY_FOOTBALL_TEAMS, DIRECTORY_FOOTBALL_TOURNAMENTS):
        return directory_uses_football_catalog(section, page)
    if page.slug == DIRECTORY_ARTISTS:
        return directory_uses_music_catalog(section, page)
    extra = section.extra or {}
    if extra.get('source') == 'cms':
        return False
    if extra.get('source') == 'catalog':
        return True
    return section.key in DIRECTORY_CATALOG_SECTION_KEYS


def section_uses_entity_detail_catalog(section: PageSection, page: SitePage) -> bool:
    if page.page_type != SitePage.TYPE_ENTITY_DETAIL:
        return False
    from cms.pages.catalogs.sports_category import is_sports_category_page, sports_category_uses_catalog

    if is_sports_category_page(page):
        return sports_category_uses_catalog(section, page)
    if team_entity_uses_catalog(section, page):
        return True
    if tournament_entity_uses_catalog(section, page):
        return True
    extra = section.extra or {}
    if extra.get('source') == 'cms':
        return False
    if extra.get('source') == 'catalog':
        return True
    return section.key in ENTITY_DETAIL_CATALOG_SECTION_KEYS


def build_entity_page_catalog_section_items(
    section_key: str,
    page: SitePage,
    section: PageSection | None = None,
) -> list[dict] | None:
    if page.page_type == SitePage.TYPE_DIRECTORY:
        if section is None:
            from cms.pages.directory import build_directory_section_items

            return build_directory_section_items(section_key, page)
        return build_directory_hub_catalog_section_items(section_key, page, section)
    if page.page_type == SitePage.TYPE_ENTITY_DETAIL:
        return build_entity_detail_section_items(section_key, page, section)
    return None
