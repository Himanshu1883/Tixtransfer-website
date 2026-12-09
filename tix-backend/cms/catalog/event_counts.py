"""Upcoming event counts for CMS cards (teams, tournaments, competitions)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

from django.db.models import Count, Q

from api.models import Event, Tournament


def _upcoming_events_qs():
    from cms.pages.catalogs.homepage import _upcoming_events

    return _upcoming_events()


def format_upcoming_events_label(count: int, *, unit: str = 'match') -> str:
    n = max(0, int(count or 0))
    if unit == 'match':
        word = 'match' if n == 1 else 'matches'
        return f'{n} upcoming {word}'
    if unit == 'event':
        word = 'event' if n == 1 else 'events'
        return f'{n} upcoming {word}'
    if unit == 'game':
        word = 'game' if n == 1 else 'games'
        return f'{n} upcoming {word}'
    return f'{n} upcoming'


def apply_card_event_count(
    item: dict[str, Any],
    count: int,
    *,
    unit: str = 'match',
    refresh_body: bool = True,
) -> dict[str, Any]:
    row = dict(item)
    n = max(0, int(count or 0))
    label = format_upcoming_events_label(n, unit=unit)
    extra = dict(row.get('extra') or {})
    extra['event_count'] = n
    row['event_count'] = n
    if refresh_body:
        body = (row.get('body') or '').strip()
        if not body or 'upcoming' in body.lower() or body.endswith('matches') or body.endswith('games'):
            row['body'] = label
        detail = (extra.get('detail') or '').strip()
        if not detail or 'upcoming' in detail.lower():
            extra['detail'] = label
    row['extra'] = extra
    return row


def team_events_filter(team_id: str, name: str) -> Q:
    """Match the same home/away identity and legacy names as a team page."""
    identity = str(team_id or '').strip()
    title = str(name or '').strip()
    match = Q(team_id_a=identity) | Q(team_id_b=identity) if identity else Q(pk__in=[])
    if title:
        match |= Q(team_name_a__iexact=title) | Q(team_name_b__iexact=title)
    return match


def batch_team_event_counts(refs: Iterable[tuple[str, str]]) -> dict[str, int]:
    """Count the full catalogue, once per fixture, with bounded aggregate queries.

    An ID and a legacy name are alternative matches, not alternative totals: a club
    can have fixtures stored under several supplier IDs or only its name. Never
    prefer a partial ID count or add the two sides of the same fixture twice.
    """
    refs = list(dict.fromkeys((str(tid or '').strip(), str(name or '').strip()) for tid, name in refs))
    counts = {}
    for start in range(0, len(refs), 50):
        batch = refs[start:start + 50]
        scope = Q(pk__in=[])
        aggregates = {}
        for index, (team_id, name) in enumerate(batch):
            match = team_events_filter(team_id, name)
            scope |= match
            aggregates[f'team_{index}'] = Count('pk', filter=match)
        values = _upcoming_events_qs().filter(scope).aggregate(**aggregates)
        for index, (team_id, name) in enumerate(batch):
            counts[team_id or name] = values[f'team_{index}']
    return counts


def batch_tournament_event_counts(tournament_ids: Iterable[str]) -> dict[str, int]:
    ids = {str(tid).strip() for tid in tournament_ids if str(tid or '').strip()}
    if not ids:
        return {}
    counts: dict[str, int] = defaultdict(int)
    qs = _upcoming_events_qs().filter(
        Q(tournament_id__in=ids) | Q(tournament_id_external__in=ids)
    )
    for tid, tid_ext in qs.values_list('tournament_id', 'tournament_id_external').iterator(chunk_size=500):
        if tid and str(tid) in ids:
            counts[str(tid)] += 1
        if tid_ext and tid_ext != tid and str(tid_ext) in ids:
            counts[str(tid_ext)] += 1
    return dict(counts)


def count_upcoming_events_for_tournament(tournament_id: str, tournament_name: str = '') -> int:
    tid = (tournament_id or '').strip()
    if tid:
        batched = batch_tournament_event_counts([tid])
        if tid in batched:
            return batched[tid]
    name = (tournament_name or '').strip()
    if name:
        return (
            _upcoming_events_qs()
            .filter(Q(tournament_name__iexact=name) | Q(tournament_name__icontains=name))
            .count()
        )
    return 0


def resolve_tournament_for_card(item: dict[str, Any]) -> Tournament | None:
    from cms.catalog.curation import item_entity_ref

    ref = item_entity_ref(item)
    if ref and ref[0] == 'tournament':
        return Tournament.objects.filter(tournament_id=ref[1]).first()
    extra = item.get('extra') or {}
    entity_id = str(extra.get('entity_id') or extra.get('catalog_entity_id') or '').strip()
    title = str(item.get('title') or '').strip()
    if entity_id and not entity_id.startswith('trending-'):
        row = Tournament.objects.filter(tournament_id=entity_id).first()
        if row:
            return row
    if title:
        row = Tournament.objects.filter(tournament_name__iexact=title).first()
        if row:
            return row
        row = Tournament.objects.filter(tournament_name__icontains=title).order_by('-total_match').first()
        if row:
            return row
    return None


def enrich_cards_with_event_counts(
    items: list[dict[str, Any]],
    *,
    default_unit: str = 'match',
    tournaments_by_id: dict[str, Tournament] | None = None,
    tournament_counts: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    from cms.catalog.curation import item_entity_ref

    team_refs: list[tuple[str, str]] = []
    tournament_ids: list[str] = []
    for item in items:
        ref = item_entity_ref(item)
        extra = item.get('extra') or {}
        entity_type = str(extra.get('entity_type') or (ref[0] if ref else '') or '').lower()
        if entity_type == 'team' or (ref and ref[0] == 'team'):
            team_id = ref[1] if ref and ref[0] == 'team' else str(extra.get('entity_id') or '')
            team_refs.append((team_id, str(item.get('title') or '')))
        elif entity_type in ('tournament', 'competition') or (ref and ref[0] == 'tournament'):
            tid = ref[1] if ref and ref[0] == 'tournament' else str(extra.get('entity_id') or '')
            if tid and not tid.startswith('trending-'):
                tournament_ids.append(tid)

    team_counts = batch_team_event_counts(team_refs)
    tour_counts = batch_tournament_event_counts(tournament_ids) if tournament_counts is None else tournament_counts

    enriched: list[dict[str, Any]] = []
    for item in items:
        row = dict(item)
        extra = dict(row.get('extra') or {})
        entity_type = str(extra.get('entity_type') or '').lower()
        ref = item_entity_ref(row)
        if ref:
            entity_type = ref[0]

        existing = int(extra.get('event_count') or row.get('event_count') or 0)
        if entity_type == 'team':
            team_id = ref[1] if ref and ref[0] == 'team' else str(extra.get('entity_id') or '')
            key = team_id or str(row.get('title') or '')
            count = team_counts.get(key, 0)
            enriched.append(apply_card_event_count(row, count, unit=default_unit))
            continue

        if entity_type in ('tournament', 'competition'):
            tournament = (tournaments_by_id or {}).get(ref[1]) if ref and ref[0] == 'tournament' else None
            if tournament is None:
                tournament = resolve_tournament_for_card(row)
            if tournament is not None:
                tid = tournament.tournament_id
                count = existing or tour_counts.get(tid, 0)
                if not count:
                    count = count_upcoming_events_for_tournament(tid, tournament.tournament_name or '')
                enriched.append(apply_card_event_count(row, count, unit=default_unit))
                continue

        if existing:
            enriched.append(apply_card_event_count(row, existing, unit=default_unit, refresh_body=False))
        else:
            enriched.append(row)
    return enriched
