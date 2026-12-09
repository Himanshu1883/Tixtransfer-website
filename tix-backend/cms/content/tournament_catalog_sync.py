"""Fast tournament catalog sync: CMS entity pages + storefront_href for all APIs."""

from __future__ import annotations

from typing import Callable

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from api.models import Event, Tournament
from cms.models import PageSection, SitePage
from cms.pages.catalogs.homepage import FOOTBALL_CATEGORY_FILTER
from cms.pages.factory import _entity_extra, entity_page_slug
from cms.pages.kinds import ENTITY_TOURNAMENT
from cms.pages.entity_storefront_href import clear_entity_page_href_index_cache, normalize_storefront_href
from cms.public_cache import bump_public_cache
from cms.content.tournament_entity_page import add_missing_tournament_entity_sections
from cms.content.tournament_pack_registry import (
    PRIORITY_TOURNAMENT_SLUGS,
    canonical_tournament_slug_for_name,
    get_tournament_copy_pack,
)

LogFn = Callable[[str], None] | None

_SPORTS_PATH_HINTS = (
    'tennis',
    'formula 1',
    'formula one',
    ' f1 ',
    'nfl',
    'nba',
    'golf',
    'rugby',
    'cricket',
    'motogp',
    'boxing',
    'ufc',
)
_MUSIC_PATH_HINTS = ('concert', 'festival', 'comedy', 'theatre', 'theater', 'ballet')


def storefront_path_prefix_for_name(name: str) -> str:
    lowered = f' {(name or "").strip().lower()} '
    if any(hint in lowered for hint in _MUSIC_PATH_HINTS):
        return '/music-show-tickets'
    if any(hint in lowered for hint in _SPORTS_PATH_HINTS):
        return '/sports-tickets'
    return '/football-tickets'


def storefront_href_for_slug(name: str, page_slug: str) -> str:
    slug = (page_slug or '').strip().strip('/')
    if not slug:
        return ''
    prefix = storefront_path_prefix_for_name(name)
    if prefix == '/football-tickets':
        return normalize_storefront_href(f'/{slug}')
    return normalize_storefront_href(f'{prefix}/{slug}')


def _load_tournament_pages_by_catalog_id() -> dict[str, SitePage]:
    pages = SitePage.objects.filter(
        page_type=SitePage.TYPE_ENTITY_DETAIL,
        extra__entity_kind=ENTITY_TOURNAMENT,
    ).only('id', 'slug', 'title', 'extra', 'seo_title', 'seo_description')
    by_id: dict[str, SitePage] = {}
    for page in pages:
        extra = page.extra or {}
        catalog_id = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
        if catalog_id:
            by_id[catalog_id] = page
    return by_id


def _tournament_ids_with_upcoming_events() -> dict[str, int]:
    now = timezone.now()
    future = Event.objects.filter(FOOTBALL_CATEGORY_FILTER).filter(
        Q(match_date__gte=now) | Q(match_date__isnull=True),
    )
    counts: dict[str, int] = {}
    for row in future.filter(tournament_id__isnull=False).values('tournament_id').annotate(
        total=Count('pk'),
    ):
        tid = str(row['tournament_id'] or '').strip()
        if tid:
            counts[tid] = int(row['total'] or 0)
    for row in future.exclude(tournament_id_external='').values('tournament_id_external').annotate(
        total=Count('pk'),
    ):
        tid = str(row['tournament_id_external'] or '').strip()
        if tid:
            counts[tid] = counts.get(tid, 0) + int(row['total'] or 0)
    return counts


def _iter_tournaments_for_sync(limit: int) -> list[Tournament]:
    event_counts = _tournament_ids_with_upcoming_events()
    event_ids = set(event_counts)
    qs = (
        Tournament.objects.filter(Q(tournament_id__in=event_ids) | Q(total_match__gt=0))
        .order_by('-total_match', 'tournament_name')
    )
    cap = max(limit, len(event_ids))
    tournaments = list(qs[:cap])
    by_id = {t.tournament_id: t for t in tournaments}
    missing = [tid for tid in event_ids if tid not in by_id]
    if missing:
        for row in Tournament.objects.filter(tournament_id__in=missing):
            tournaments.append(row)
            by_id[row.tournament_id] = row
    tournaments.sort(
        key=lambda t: (
            -event_counts.get(t.tournament_id, t.total_match or 0),
            (t.tournament_name or '').lower(),
        ),
    )
    return tournaments[:limit]


def _invalidate_tournament_catalog_caches() -> None:
    clear_entity_page_href_index_cache()


def _resolve_page_slug(tournament: Tournament) -> str:
    name = tournament.tournament_name or tournament.tournament_id
    return canonical_tournament_slug_for_name(name) or entity_page_slug(name, tournament.tournament_id)


@transaction.atomic
def sync_tournament_catalog_fast(
    *,
    limit: int = 10_000,
    ensure_sections: bool = False,
    apply_priority_packs: bool = True,
    log: LogFn = None,
) -> int:
    """
    Ensure every active tournament has:
    - ``Tournament.storefront_href`` (canonical storefront path)
    - a published CMS entity page slug (for ``/api/cms/tournaments/<slug>/``)

    Skips heavy section rewrites unless ``ensure_sections`` is True.
    """
    limit = max(1, int(limit or 10_000))
    if log:
        log(f'Loading tournaments (limit {limit})…')
    tournaments = _iter_tournaments_for_sync(limit)
    if not tournaments:
        if log:
            log('No tournaments to sync.')
        return 0

    pages_by_catalog = _load_tournament_pages_by_catalog_id()
    pages_by_slug = {
        p.slug: p
        for p in SitePage.objects.filter(
            page_type=SitePage.TYPE_ENTITY_DETAIL,
            extra__entity_kind=ENTITY_TOURNAMENT,
        ).only('id', 'slug')
    }

    href_updates: list[Tournament] = []
    bg_updates: list[Tournament] = []
    pages_to_create: list[SitePage] = []
    pages_to_update: list[SitePage] = []
    priority_pages: list[SitePage] = []
    created_slugs: list[str] = []

    for tournament in tournaments:
        tid = tournament.tournament_id
        name = (tournament.tournament_name or tid).strip()
        page_slug = _resolve_page_slug(tournament)
        page = pages_by_catalog.get(tid) or pages_by_slug.get(page_slug)
        page_href = normalize_storefront_href(str((page.extra or {}).get('storefront_href') or '')) if page else ''
        href = normalize_storefront_href(tournament.storefront_href or '') or page_href or storefront_href_for_slug(name, page_slug)
        if href and (tournament.storefront_href or '').strip() != href:
            tournament.storefront_href = href
            href_updates.append(tournament)

        from cms.catalog.tournament_cards import tournament_bg_image

        resolved_bg = tournament_bg_image(tournament)
        if resolved_bg and not (tournament.bg_image or '').strip():
            tournament.bg_image = resolved_bg
            bg_updates.append(tournament)

        subtitle = tournament.parent_category_name or tournament.category_name or ''
        image_url = tournament.tournament_image or ''
        if page is None:
            extra = _entity_extra(
                ENTITY_TOURNAMENT,
                tid,
                name,
                page_slug,
                image_url=image_url,
                subtitle=subtitle,
            )
            extra['storefront_slug'] = page_slug
            extra['storefront_href'] = href
            page = SitePage(
                slug=page_slug,
                title=name,
                page_type=SitePage.TYPE_ENTITY_DETAIL,
                is_published=True,
                seo_title=f'{name} Tickets | 1BoxOffice',
                seo_description=(
                    f'{name} tickets — verified resale listings with 150% money-back guarantee.'
                ),
                extra=extra,
            )
            pages_to_create.append(page)
            created_slugs.append(page_slug)
            pages_by_slug[page_slug] = page
            pages_by_catalog[tid] = page
            if page_slug in PRIORITY_TOURNAMENT_SLUGS:
                priority_pages.append(page)
            continue

        extra = dict(page.extra or {})
        merged = _entity_extra(
            ENTITY_TOURNAMENT,
            tid,
            name,
            page.slug,
            image_url=image_url or extra.get('image_url') or '',
            subtitle=subtitle or extra.get('subtitle') or '',
        )
        merged['storefront_slug'] = page.slug
        if href:
            merged['storefront_href'] = href
        if extra != merged or page.title != name:
            page.extra = merged
            page.title = name
            page.seo_title = f'{name} Tickets | 1BoxOffice'
            pages_to_update.append(page)
        if page.slug in PRIORITY_TOURNAMENT_SLUGS and apply_priority_packs:
            priority_pages.append(page)

    if href_updates:
        Tournament.objects.bulk_update(href_updates, ['storefront_href'], batch_size=500)
        if log:
            log(f'Updated storefront_href on {len(href_updates)} tournament(s).')
    if bg_updates:
        Tournament.objects.bulk_update(bg_updates, ['bg_image'], batch_size=500)
        if log:
            log(f'Backfilled bg_image on {len(bg_updates)} tournament(s).')

    created_pages: list[SitePage] = []
    if pages_to_create:
        SitePage.objects.bulk_create(pages_to_create, batch_size=200)
        if created_slugs:
            created_pages = list(SitePage.objects.filter(slug__in=created_slugs))
        if log:
            log(f'Created {len(pages_to_create)} tournament CMS page(s).')

    if pages_to_update:
        SitePage.objects.bulk_update(
            pages_to_update,
            ['extra', 'title', 'seo_title', 'updated_at'],
            batch_size=200,
        )
        if log:
            log(f'Updated {len(pages_to_update)} tournament CMS page(s).')

    section_count = 0
    for page in created_pages:
        if ensure_sections:
            from cms.content.tournament_entity_page import seed_tournament_entity_page_sections

            seed_tournament_entity_page_sections(page, replace=False)
        else:
            section_count += add_missing_tournament_entity_sections(page)

    if ensure_sections:
        from cms.content.tournament_entity_page import seed_tournament_entity_page_sections

        existing_ids = [p.pk for p in pages_by_catalog.values() if p.pk]
        for page in SitePage.objects.filter(pk__in=existing_ids).iterator(chunk_size=200):
            seed_tournament_entity_page_sections(page, replace=False)

    if apply_priority_packs and priority_pages:
        from cms.content.tournament_pack_apply import apply_pack_for_page

        pack_applied = 0
        for page in priority_pages:
            if not page.pk:
                continue
            if not get_tournament_copy_pack(page.slug, str((page.extra or {}).get('title') or page.title)):
                continue
            if PageSection.objects.filter(page_id=page.pk).exists():
                continue
            apply_pack_for_page(page)
            pack_applied += 1
        if log and pack_applied:
            log(f'Applied priority copy packs on {pack_applied} page(s).')

    if log and section_count:
        log(f'Added missing sections on {section_count} new page(s).')

    _invalidate_tournament_catalog_caches()
    return len(tournaments)


def sync_tournament_catalog_and_bump_cache(**kwargs) -> int:
    count = sync_tournament_catalog_fast(**kwargs)
    bump_public_cache()
    return count
