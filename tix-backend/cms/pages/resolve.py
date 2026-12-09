from __future__ import annotations

from urllib.parse import unquote

from django.utils.text import slugify

from cms.pages.entity_catalog import (
    find_artist_catalog_row,
    find_team_catalog_row,
    find_tournament_catalog_row,
)
from cms.pages.event_slug import event_page_slug, resolve_event
from cms.pages.factory import ensure_event_entity_page, ensure_tournament_entity_page_for_model
from cms.pages.tournament_slug import resolve_tournament
from cms.pages.kinds import ENTITY_ARTIST, ENTITY_EVENT, ENTITY_SPORTS_CATEGORY, ENTITY_TEAM, ENTITY_TOURNAMENT
from cms.pages.factory import (
    ensure_artist_entity_page,
    ensure_team_entity_page,
    ensure_tournament_entity_page,
)
from django.db.models import Q

from cms.models import SitePage


def _published_entity_page(slug: str) -> SitePage | None:
    # Sports category pages resolve only through /api/cms/sports-categories/<slug>/.
    return (
        SitePage.objects.filter(
            slug=slug,
            page_type=SitePage.TYPE_ENTITY_DETAIL,
            is_published=True,
        )
        .exclude(extra__entity_kind=ENTITY_SPORTS_CATEGORY)
        .prefetch_related('menus__items', 'sections__items')
        .first()
    )


def _published_entity_page_by_catalog_id(kind: str, catalog_id: str) -> SitePage | None:
    trimmed = (catalog_id or '').strip()
    if not trimmed:
        return None
    return (
        SitePage.objects.filter(
            page_type=SitePage.TYPE_ENTITY_DETAIL,
            is_published=True,
            extra__entity_kind=kind,
        )
        .filter(Q(extra__catalog_id=trimmed) | Q(extra__entity_id=trimmed))
        .prefetch_related('menus__items', 'sections__items')
        .first()
    )


def get_or_create_published_entity_page(slug: str) -> SitePage | None:
    """Resolve team, tournament, or artist detail CMS page by storefront slug."""
    page = _published_entity_page(slug)
    if page is not None:
        return page

    row = find_artist_catalog_row(slug)
    if row:
        return ensure_artist_entity_page(
            row['id'],
            row['title'],
            slug=row['slug'],
            image_url=row.get('image_url') or '',
        )

    row = find_team_catalog_row(slug)
    if row:
        return ensure_team_entity_page(
            row['id'],
            row['title'],
            slug=row['slug'],
            image_url=row.get('image_url') or '',
            subtitle=row.get('subtitle') or '',
        )

    row = find_tournament_catalog_row(slug)
    if row:
        return ensure_tournament_entity_page(
            row['id'],
            row['title'],
            slug=row['slug'],
            image_url=row.get('image_url') or '',
            subtitle=row.get('subtitle') or '',
        )

    return None


def get_or_create_published_artist_page(slug: str) -> SitePage | None:
    row = find_artist_catalog_row(slug)
    if row is None:
        return _published_entity_page(slug)
    page = _published_entity_page(slug)
    if page is not None:
        return page
    return ensure_artist_entity_page(row['id'], row['title'], slug=row['slug'])


def _upgrade_team_entity_page_if_needed(page: SitePage) -> SitePage:
    from cms.content.team_entity_page import add_missing_team_entity_sections

    if (page.extra or {}).get('entity_kind') != ENTITY_TEAM:
        return page
    add_missing_team_entity_sections(page)
    return page


def page_by_storefront_alias(pages, path):
    """Resolve an exact saved alias on both production and development databases."""
    from django.db import connections
    if connections[pages.db].features.supports_json_field_contains:
        return pages.filter(extra__storefront_aliases__contains=[path]).first()
    for row in pages.prefetch_related(None).only('pk', 'extra').iterator():
        aliases = (row.extra or {}).get('storefront_aliases')
        if isinstance(aliases, list) and path in aliases:
            return pages.get(pk=row.pk)
    return None


def _normalize_slug(slug: str) -> str:
    value = (slug or '').strip()
    for _ in range(2):
        decoded = unquote(value)
        if decoded == value:
            break
        value = decoded
    return value


def _slug_lookup_candidates(slug: str) -> list[str]:
    raw = _normalize_slug(slug)
    values = [raw]
    slugged = slugify(raw)
    if slugged and slugged not in values:
        values.append(slugged)
    out: list[str] = []
    for value in values:
        if not value:
            continue
        for item in (value, value if value.endswith('-tickets') else f'{value}-tickets'):
            if item not in out:
                out.append(item)
    return out


def published_entity_by_storefront_path(kind: str, slug: str):
    """Find a published page by live storefront path, including apostrophe URLs."""
    hrefs = []
    for value in _slug_lookup_candidates(slug):
        hrefs.append('/' + value.lstrip('/'))
    pages = SitePage.objects.filter(
        page_type=SitePage.TYPE_ENTITY_DETAIL,
        is_published=True,
        extra__entity_kind=kind,
    )
    for href in dict.fromkeys(hrefs):
        page = pages.filter(extra__storefront_href=href).first()
        if page is not None:
            return page
        alias = page_by_storefront_alias(pages, href)
        if alias is not None:
            return alias
        page = pages.filter(extra__storefront_slug=href.lstrip('/')).first()
        if page is not None:
            return page
    return None


def published_tournament_alias(slug):
    """An explicit published tournament alias owns its route, including legacy artist collisions."""
    return page_by_storefront_alias(
        SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL,
            extra__entity_kind=ENTITY_TOURNAMENT, is_published=True), '/' + slug,
    )


def get_or_create_published_team_page(identifier: str) -> SitePage | None:
    trimmed = (identifier or '').strip()
    pages = SitePage.objects.filter(
        page_type=SitePage.TYPE_ENTITY_DETAIL, is_published=True, extra__entity_kind=ENTITY_TEAM,
    ).prefetch_related('menus__items', 'sections__items')
    # Legacy imports may leave the ticket slug on an artist duplicate while the
    # real team page uses the bare slug, including teams without upcoming games.
    variants = [trimmed, trimmed[:-8] if trimmed.endswith('-tickets') else trimmed + '-tickets']
    from cms.content.team_pack_registry import _aliases
    source_alias = _aliases().get(trimmed.removesuffix('-tickets'))
    if source_alias:
        variants.extend([source_alias, source_alias + '-tickets'])
    # Prefer the catalogue-backed page over old source-only placeholder duplicates.
    from django.db.models import Case, When, Value, IntegerField
    candidate = pages.filter(slug__in=variants).annotate(
        source_only_rank=Case(
            When(Q(extra__catalog_id__isnull=True) | Q(extra__catalog_id=''), then=Value(1)),
            default=Value(0), output_field=IntegerField()),
    ).order_by('source_only_rank', 'pk').first()
    if candidate is not None:
        return _upgrade_team_entity_page_if_needed(candidate)
    candidate = pages.filter(extra__storefront_href='/' + trimmed).first()
    if candidate is None:
        candidate = page_by_storefront_alias(pages, '/' + trimmed)
    if candidate is not None:
        return _upgrade_team_entity_page_if_needed(candidate)
    page = _published_entity_page(trimmed)
    if page is not None and (page.extra or {}).get('entity_kind') == ENTITY_TEAM:
        return _upgrade_team_entity_page_if_needed(page)
    page = _published_entity_page_by_catalog_id(ENTITY_TEAM, trimmed)
    if page is not None:
        return _upgrade_team_entity_page_if_needed(page)
    row = find_team_catalog_row(trimmed)
    if row is None:
        return None
    page = _published_entity_page(row['slug'])
    if page is not None:
        return page
    return ensure_team_entity_page(
        row['id'],
        row['title'],
        slug=row['slug'],
        image_url=row.get('image_url') or '',
        subtitle=row.get('subtitle') or '',
    )


def get_or_create_published_event_page(slug: str) -> SitePage | None:
    page = _published_entity_page(slug)
    if page is not None:
        if (page.extra or {}).get('entity_kind') == ENTITY_EVENT:
            return page
        return None
    href = '/' + (slug or '').lstrip('/')
    page = (
        SitePage.objects.filter(
            page_type=SitePage.TYPE_ENTITY_DETAIL,
            is_published=True,
            extra__entity_kind=ENTITY_EVENT,
        )
        .filter(Q(extra__storefront_href=href) | Q(extra__storefront_slug=slug))
        .prefetch_related('menus__items', 'sections__items')
        .first()
    )
    if page is not None:
        return page

    event = resolve_event(slug)
    if event is None:
        return None

    # Reached by another slug (e.g. the public /<tournament>-<match>-tickets one): use the page
    # the event already has rather than creating a second one under this slug.
    page = SitePage.objects.filter(
        page_type=SitePage.TYPE_ENTITY_DETAIL,
        extra__entity_kind=ENTITY_EVENT,
        extra__event_id=event.event_id,
    ).order_by('pk').first()
    if page is None:
        # Never take over another event's page (same pairing, another season): suffix the id.
        taken = set(SitePage.objects.filter(slug=event_page_slug(event)).values_list('slug', flat=True))
        page = ensure_event_entity_page(event, slug=event_page_slug(event, existing=taken))
    return page if page.is_published else None


def get_or_create_published_tournament_page(slug: str) -> SitePage | None:
    slug = _normalize_slug(slug)
    slug_candidates = _slug_lookup_candidates(slug)
    trimmed = slug_candidates[0] if slug_candidates else slug

    # A sports category page owns its slug: e.g. the "NFL" tournament must not answer for
    # nfl-tickets (the NFL category page), or the storefront would show the tournament there.
    # The tournament keeps its own page under a disambiguated slug.
    from cms.pages.sports_category_pages import categories_for_page_slug

    owned = f'{trimmed}-tickets' if trimmed and not trimmed.endswith('-tickets') else trimmed
    owned_slugs = list(dict.fromkeys([owned, slugify(owned)]))
    if any(
        item and (
            SitePage.objects.filter(slug=item, extra__entity_kind=ENTITY_SPORTS_CATEGORY).exists()
            or categories_for_page_slug(item)
        )
        for item in owned_slugs
    ):
        return None

    href_page = published_entity_by_storefront_path(ENTITY_TOURNAMENT, slug)
    if href_page is not None:
        return href_page

    for candidate in slug_candidates:
        alias = published_tournament_alias(candidate)
        if alias is not None:
            return alias

    for candidate in slug_candidates:
        page = _published_entity_page(candidate)
        if page is None:
            continue
        if (page.extra or {}).get('entity_kind') == ENTITY_TOURNAMENT:
            return page
        return None

    tournament = resolve_tournament(slug)
    if tournament is None and slug_candidates[-1] != slug:
        tournament = resolve_tournament(slug_candidates[-1])
    if tournament is not None:
        # Catalog identity survives an admin rename. Never recreate the original slug.
        existing = SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind=ENTITY_TOURNAMENT).filter(
            Q(extra__catalog_id=str(tournament.pk)) | Q(extra__entity_id=str(tournament.pk))).first()
        if existing is not None:
            return existing if existing.is_published else None
        page = ensure_tournament_entity_page_for_model(tournament, slug=slug)
        return page if page.is_published else None

    row = find_tournament_catalog_row(slug)
    if row is None:
        return None
    page = ensure_tournament_entity_page(
        row['id'],
        row['title'],
        slug=row['slug'],
        image_url=row.get('image_url') or '',
        subtitle=row.get('subtitle') or '',
    )
    return page if page.is_published else None
