from __future__ import annotations
from cms.event_lifecycle import upcoming_events as lifecycle_upcoming_events

from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify

from api.models import Event, Performer, Tournament
from cms.catalog.navigation import football_events_filter
from cms.pages.kinds import (
    ENTITY_ARTIST,
    ENTITY_TEAM,
    ENTITY_TOURNAMENT,
)
from cms.pages.catalogs.homepage import FOOTBALL_CATEGORY_FILTER
from cms.models import SitePage
from cms.public_cache import (
    get_cached_catalog_blob,
    get_cached_catalog_index,
    set_cached_catalog_blob,
    set_cached_catalog_index,
)


def _tickets_slug(label: str, fallback: str) -> str:
    from cms.slugs import replace_restricted_slug_terms, storefront_slugify

    base = replace_restricted_slug_terms(storefront_slugify(label)[:70] or storefront_slugify(fallback)[:70] or fallback)
    if not base.endswith('-tickets'):
        return f'{base}-tickets'
    return base


def _entity_api_href(kind: str, slug: str) -> str:
    if kind == ENTITY_TEAM:
        return f'/api/cms/football-teams/{slug}/'
    if kind == ENTITY_TOURNAMENT:
        return f'/api/cms/football-tournaments/{slug}/'
    if kind == ENTITY_ARTIST:
        return f'/api/cms/artists/{slug}/'
    return f'/api/cms/pages/{slug}/'


def _entity_row(
    *,
    kind: str,
    entity_id: str,
    title: str,
    slug: str,
    href: str,
    image_url: str = '',
    subtitle: str = '',
    event_count: int = 0,
    ticket_count: int = 0,
    cms_page_slug: str | None = None,
) -> dict:
    page_slug = cms_page_slug or slug
    return {
        'kind': kind,
        'id': entity_id,
        'title': title,
        'slug': slug,
        'href': href,
        'api_href': _entity_api_href(kind, page_slug),
        'image_url': image_url,
        'subtitle': subtitle,
        'event_count': event_count,
        'ticket_count': ticket_count,
        'cms_page_slug': cms_page_slug,
        'has_cms_page': bool(cms_page_slug),
    }


def _cms_slug_map(kind: str) -> dict[str, str]:
    cache_key = f'cms_slug_map:{kind}'
    cached = get_cached_catalog_blob(cache_key)
    if isinstance(cached, dict):
        return cached
    pages = SitePage.objects.filter(
        page_type=SitePage.TYPE_ENTITY_DETAIL,
        is_published=True,
        extra__entity_kind=kind,
    ).values_list('slug', 'extra__catalog_id', 'extra__entity_id', 'extra__competition_scope')
    mapping: dict[str, str] = {}
    for slug, catalog_id, entity_id, scope in pages:
        catalog_id = str(catalog_id or entity_id or '').strip()
        if catalog_id and (not scope or catalog_id not in mapping):
            mapping[catalog_id] = slug
    set_cached_catalog_blob(cache_key, mapping)
    return mapping


def build_teams_index(limit: int | None = 500) -> list[dict]:
    cached = get_cached_catalog_index(f'teams:v4:{limit}')
    if cached is not None:
        return cached
    cms_by_id = _cms_slug_map(ENTITY_TEAM)
    buckets: dict[str, dict] = {}
    now = timezone.now()
    event_rows = (
        lifecycle_upcoming_events(now=now)
        .filter(football_events_filter())
        .values(
            'team_id_a',
            'team_name_a',
            'team_image_a',
            'team_id_b',
            'team_name_b',
            'team_image_b',
            'stadium_name',
            'city_name',
            'country_name',
            'tournament_name',
        )
        .iterator(chunk_size=500)
    )
    for event in event_rows:
        stadium = (event.get('stadium_name') or '').strip()
        city = (event.get('city_name') or '').strip()
        venue_label = stadium or city
        for side in ('a', 'b'):
            if side == 'a':
                name = (event.get('team_name_a') or '').strip()
                team_id = (event.get('team_id_a') or '').strip()
                image = (event.get('team_image_a') or '').strip()
            else:
                name = (event.get('team_name_b') or '').strip()
                team_id = (event.get('team_id_b') or '').strip()
                image = (event.get('team_image_b') or '').strip()
            if not name:
                continue
            key = team_id or slugify(name) or name
            bucket = buckets.get(key)
            if bucket is None:
                slug = _tickets_slug(name, key)
                bucket = {
                    'key': key,
                    'name': name,
                    'image': image or '',
                    'count': 0,
                    'slug': slug,
                    'venue': venue_label,
                }
                buckets[key] = bucket
            bucket['count'] += 1
            if image and not bucket['image']:
                bucket['image'] = image
            if venue_label and not bucket['venue']:
                bucket['venue'] = venue_label
            from cms.pages.teams_directory import apply_team_bucket_fields

            apply_team_bucket_fields(bucket, event, side=side)

    ordered = sorted(buckets.values(), key=lambda r: (-r['count'], r['name'].lower()))[:limit]
    items: list[dict] = []
    for row in ordered:
        cms_slug = cms_by_id.get(row['key'])
        from cms.pages.teams_directory import entity_row_from_team_bucket, finalize_team_bucket_row

        finalized = finalize_team_bucket_row(row)
        items.append(entity_row_from_team_bucket(finalized, cms_slug, enrich=False))
    from cms.catalog.team_cards import batch_team_bg_images
    from cms.pages.entity_storefront_href import batch_team_storefront_hrefs
    from cms.catalog.catalog_entity_bg import enrich_catalog_backgrounds
    backgrounds = batch_team_bg_images([(row['id'], row['title']) for row in items])
    hrefs = batch_team_storefront_hrefs([row['id'] for row in items])
    for row in items:
        row['bg_image'] = backgrounds.get(row['id'], '')
        row['extra']['bg_image'] = row['bg_image']
        row['href'] = hrefs.get(row['id'], row['href'])
    items = enrich_catalog_backgrounds(items)
    set_cached_catalog_index(f'teams:v4:{limit}', items)
    return items


def build_tournaments_index(limit: int = 500) -> list[dict]:
    cached = get_cached_catalog_index('tournaments:v2')
    if cached is not None:
        return cached
    cms_by_id = _cms_slug_map(ENTITY_TOURNAMENT)
    now = timezone.now()
    from cms.event_lifecycle import upcoming_events
    future_events = upcoming_events(now=now).filter(FOOTBALL_CATEGORY_FILTER)
    counts: dict[str, int] = {}
    event_tournament_ids: set[str] = set()
    fk_rows = (
        future_events.filter(tournament_id__isnull=False)
        .values('tournament_id')
        .annotate(event_total=models.Count('pk'))
    )
    for row in fk_rows:
        tid = str(row['tournament_id'] or '').strip()
        if not tid:
            continue
        event_tournament_ids.add(tid)
        counts[tid] = int(row['event_total'] or 0)
    for row in future_events.exclude(tournament_id_external='').values('tournament_id_external').annotate(
        event_total=models.Count('pk')
    ):
        tid = str(row['tournament_id_external'] or '').strip()
        if not tid:
            continue
        event_tournament_ids.add(tid)
        counts[tid] = counts.get(tid, 0) + int(row['event_total'] or 0)

    qs = Tournament.objects.filter(
        models.Q(tournament_id__in=event_tournament_ids) | models.Q(total_match__gt=0),
    ).order_by('-total_match', 'tournament_name')
    tournaments = list(qs[: max(limit, len(event_tournament_ids))])
    if event_tournament_ids:
        by_id = {t.tournament_id: t for t in tournaments}
        for tid in event_tournament_ids:
            if tid not in by_id:
                extra = Tournament.objects.filter(tournament_id=tid).first()
                if extra:
                    tournaments.append(extra)
                    by_id[tid] = extra
    tournaments.sort(
        key=lambda t: (-counts.get(t.tournament_id, t.total_match or 0), (t.tournament_name or '').lower()),
    )
    tournaments = tournaments[:limit]
    items: list[dict] = []
    for tournament in tournaments:
        tid = tournament.tournament_id
        cms_slug = cms_by_id.get(tid)
        from cms.pages.tournament_directory import enrich_tournament_directory_row

        base = {
            'event_count': counts.get(tid, tournament.total_match or 0),
            'ticket_count': 0,
            'cms_page_slug': cms_slug,
        }
        items.append(enrich_tournament_directory_row(base, tournament))
    set_cached_catalog_index('tournaments:v2', items)
    return items


def build_artists_index(limit: int = 500) -> list[dict]:
    cached = get_cached_catalog_index('artists')
    if cached is not None:
        return cached
    cms_by_id = _cms_slug_map(ENTITY_ARTIST)
    markers = ('music', 'concert', 'comedy', 'theatre', 'theater', 'show')
    marker_q = Q()
    for marker in markers:
        marker_q |= (
            Q(parent_category_name__icontains=marker)
            | Q(category_name__icontains=marker)
            | Q(subcategory_name__icontains=marker)
            | Q(tournament_name__icontains=marker)
        )
    performer_counts: dict[str, int] = {}
    performer_names: dict[str, str] = {}
    now = timezone.now()
    event_rows = (
        lifecycle_upcoming_events(now=now)
        .filter(marker_q)
        .values('team_id_a', 'team_name_a', 'team_id_b', 'team_name_b')
        .iterator(chunk_size=500)
    )
    for event in event_rows:
        for team_id, name in (
            ((event.get('team_id_a') or '').strip(), (event.get('team_name_a') or '').strip()),
            ((event.get('team_id_b') or '').strip(), (event.get('team_name_b') or '').strip()),
        ):
            if not name:
                continue
            pid = team_id or slugify(name)
            performer_counts[pid] = performer_counts.get(pid, 0) + 1
            performer_names.setdefault(pid, name)

    for performer in Performer.objects.only('performer_id', 'name').order_by('name')[:limit]:
        pid = performer.performer_id
        if pid not in performer_names:
            performer_names[pid] = performer.name or pid
            performer_counts.setdefault(pid, 0)

    ordered = sorted(
        performer_names.items(),
        key=lambda pair: (-performer_counts.get(pair[0], 0), pair[1].lower()),
    )[:limit]
    performer_ids = [pid for pid, _ in ordered]
    performers = {
        row.performer_id: row
        for row in Performer.objects.filter(performer_id__in=performer_ids).only(
            'performer_id',
            'name',
            'image',
        )
    }
    items: list[dict] = []
    for pid, name in ordered:
        slug = _tickets_slug(name, pid)
        cms_slug = cms_by_id.get(pid)
        image = ''
        perf = performers.get(pid)
        if perf:
            if perf.name:
                name = perf.name
            image = perf.image or ''
        items.append(
            _entity_row(
                kind=ENTITY_ARTIST,
                entity_id=pid,
                title=name,
                slug=slug,
                href=f'/{cms_slug or slug}',
                image_url=image,
                event_count=performer_counts.get(pid, 0),
                cms_page_slug=cms_slug or slug,
            )
        )
    from cms.catalog.catalog_entity_bg import enrich_catalog_backgrounds
    items = enrich_catalog_backgrounds(items)
    set_cached_catalog_index('artists', items)
    return items


def _slug_lookup_variants(slug: str) -> set[str]:
    needle = (slug or '').strip().lower()
    if not needle:
        return set()
    variants = {needle}
    if needle.endswith('-tickets'):
        base = needle[: -len('-tickets')].rstrip('-')
        if base:
            variants.add(base)
    else:
        variants.add(f'{needle}-tickets')
    return variants


def _find_catalog_row_by_identifier(identifier: str, rows: list[dict]) -> dict | None:
    """Match catalog row by team/tournament/artist id or storefront slug."""
    needle = (identifier or '').strip()
    if not needle:
        return None
    needle_lower = needle.lower()
    for row in rows:
        row_id = str(row.get('id') or '').strip()
        if row_id and row_id.lower() == needle_lower:
            return row
    variants = _slug_lookup_variants(needle)
    if not variants:
        return None
    for row in rows:
        row_slug = (row.get('slug') or '').lower()
        if row_slug in variants:
            return row
        cms_slug = (row.get('cms_page_slug') or '').lower()
        if cms_slug and cms_slug in variants:
            return row
    return None


def find_artist_catalog_row(identifier: str) -> dict | None:
    """Match storefront slug (e.g. taylor-swift-tickets) or catalog id."""
    return _find_catalog_row_by_identifier(identifier, build_artists_index(limit=5000))


def find_team_catalog_row(identifier: str) -> dict | None:
    return _find_catalog_row_by_identifier(identifier, build_teams_index(limit=5000))


def find_tournament_catalog_row(identifier: str) -> dict | None:
    return _find_catalog_row_by_identifier(identifier, build_tournaments_index(limit=5000))
