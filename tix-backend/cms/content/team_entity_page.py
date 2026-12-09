from __future__ import annotations

from cms.public_cache import batch_public_cache_invalidation
from cms.models import PageSection, SitePage
from cms.pages.catalogs.team_entity import (
    TEAM_ENTITY_SECTION_KEYS,
    dedupe_team_template_sections,
    team_template_keys_on_page,
)
from cms.pages.kinds import ENTITY_TEAM
from cms.content.core import _section


@batch_public_cache_invalidation()
def add_missing_team_entity_sections(page: SitePage) -> int:
    """Create any template sections that are missing; never delete or overwrite existing rows."""
    extra = page.extra or {}
    if extra.get('entity_kind') != ENTITY_TEAM:
        return 0
    dedupe_team_template_sections(page)
    present = team_template_keys_on_page(page)
    created = 0
    for index, key in enumerate(TEAM_ENTITY_SECTION_KEYS, start=1):
        if key in present:
            continue
        _section(
            page,
            key,
            index * 10,
            extra={'source': 'catalog', 'content': 'team_entity', 'template_key': key},
        )
        created += 1
    return created


def seed_team_entity_page_sections(page: SitePage, *, replace: bool = False) -> None:
    """
    Ensure team entity section keys exist on the page.

    replace=True deletes all sections first (explicit repair/sync only).
    Default is non-destructive: only adds missing template keys.
    """
    extra = page.extra or {}
    if extra.get('entity_kind') != ENTITY_TEAM:
        return

    if replace:
        PageSection.objects.filter(page=page).delete()

    add_missing_team_entity_sections(page)
