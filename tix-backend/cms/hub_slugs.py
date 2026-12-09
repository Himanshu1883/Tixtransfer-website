"""Reserved storefront slugs — category hubs and directories must keep these."""

from __future__ import annotations

from cms.models import SitePage
from cms.slugs import storefront_slugify
from cms.pages.kinds import (
    DIRECTORY_ARTISTS,
    DIRECTORY_CITIES,
    DIRECTORY_COUNTRIES,
    DIRECTORY_FOOTBALL_TEAMS,
    DIRECTORY_FOOTBALL_TOURNAMENTS,
    DIRECTORY_VENUES,
)

CATEGORY_HUB_SLUGS = frozenset(
    {
        'football-tickets',
        'music-show-tickets',
        'sports-tickets',
        'more-tickets',
    }
)

DIRECTORY_PAGE_SLUGS = frozenset(
    {
        DIRECTORY_FOOTBALL_TEAMS,
        DIRECTORY_FOOTBALL_TOURNAMENTS,
        DIRECTORY_ARTISTS,
        DIRECTORY_VENUES,
        DIRECTORY_CITIES,
        DIRECTORY_COUNTRIES,
    }
)

CORE_PAGE_SLUGS = frozenset(
    {
        '1boxoffice',
        'topbar',
        'footer',
        'auth',
        'request-ticket',
    }
)

RESERVED_SITE_SLUGS = CATEGORY_HUB_SLUGS | DIRECTORY_PAGE_SLUGS | CORE_PAGE_SLUGS


def disambiguate_entity_slug(slug: str, catalog_id: str) -> str:
    """Pick a non-reserved slug when an entity would collide with a hub/directory."""
    catalog_id = (catalog_id or '').strip() or 'item'
    stem = slug
    if stem.endswith('-tickets'):
        stem = stem[: -len('-tickets')].rstrip('-')
    stem = storefront_slugify(stem)[:50] or 'performer'
    candidate = f'{stem}-{catalog_id[:12]}-tickets'[:80]
    if candidate not in RESERVED_SITE_SLUGS:
        return candidate
    return f'{stem}-{catalog_id}-tickets'[:80]


def reclaim_slug_for_hub(slug: str, *, hub_page_type: str = SitePage.TYPE_CATEGORY_HUB) -> None:
    """Move a non-hub page off a reserved slug so the category/directory hub can use it."""
    if slug not in RESERVED_SITE_SLUGS:
        return
    conflict = (
        SitePage.objects.filter(slug=slug)
        .exclude(page_type=hub_page_type)
        .first()
    )
    if conflict is None:
        return
    extra = conflict.extra or {}
    catalog_id = str(extra.get('catalog_id') or extra.get('entity_id') or conflict.pk)
    new_slug = disambiguate_entity_slug(slug, catalog_id)
    while SitePage.objects.filter(slug=new_slug).exclude(pk=conflict.pk).exists():
        new_slug = f'{new_slug[:72]}-{conflict.pk}'[:80]
    conflict.slug = new_slug
    extra = dict(extra)
    extra['slug_reclaimed_from'] = slug
    conflict.extra = extra
    conflict.save(update_fields=['slug', 'extra', 'updated_at'])


def safe_entity_page_slug(name: str, catalog_id: str, *, preferred: str | None = None) -> str:
    from cms.pages.factory import entity_page_slug

    slug = (preferred or '').strip() or entity_page_slug(name, catalog_id)
    if slug in RESERVED_SITE_SLUGS:
        return disambiguate_entity_slug(slug, catalog_id)
    existing = SitePage.objects.filter(slug=slug).first()
    if existing and existing.page_type != SitePage.TYPE_ENTITY_DETAIL:
        return disambiguate_entity_slug(slug, catalog_id)
    # Sports category pages (e.g. basketball-tickets) own their slug: a performer or team with
    # the same name gets a disambiguated one instead of overwriting the category page.
    from cms.pages.kinds import ENTITY_SPORTS_CATEGORY

    if existing and (existing.extra or {}).get('entity_kind') == ENTITY_SPORTS_CATEGORY:
        return disambiguate_entity_slug(slug, catalog_id)
    return slug
