"""Shared catalog event scoping (tournament, category) and concert detection."""

from __future__ import annotations

from typing import Any

from django.db.models import Q

from api.models import Event, Tournament
from cms.catalog.navigation import category_filter_from_extra

_MUSIC_MARKERS = ('music', 'concert', 'pop')
_NON_CONCERT_MARKERS = ('sport', 'football', 'soccer', 'comedy', 'theatre', 'theater', 'sightseeing', 'fireworks', 'ballet', 'dance', 'festival', 'award')


def _category_blob(*parts: str) -> str:
    return ' '.join((part or '').strip().lower() for part in parts if (part or '').strip())


def _blob_has_music_marker(blob: str) -> bool:
    return any(marker in blob for marker in _MUSIC_MARKERS)


def is_concert_event(event: Event) -> bool:
    """True when the event belongs in homepage / hub Concerts buckets."""
    scope = _category_blob(event.parent_category_name, event.category_name, event.subcategory_name, event.event_type)
    if any(marker in scope for marker in _NON_CONCERT_MARKERS) or 'fireworks' in (event.match_name or '').lower():
        return False
    if _blob_has_music_marker(
        _category_blob(
            event.parent_category_name,
            event.category_name,
            event.subcategory_name,
            event.tournament_name,
            event.event_type,
        )
    ):
        return True
    category = event.category
    if category is not None:
        parent_name = category.parent.name if category.parent_id else ''
        if _blob_has_music_marker(_category_blob(event.parent_category_name, event.category_name, parent_name, category.name)):
            return True
    tournament = event.tournament
    if tournament is not None:
        if _blob_has_music_marker(
            _category_blob(tournament.parent_category_name, tournament.category_name, tournament.tournament_name)
        ):
            return True
        t_cat = tournament.category
        if t_cat is not None:
            t_parent = t_cat.parent.name if t_cat.parent_id else ''
            if _blob_has_music_marker(_category_blob(tournament.parent_category_name, tournament.category_name, t_parent, t_cat.name)):
                return True
    return False


def _event_field_music_q() -> Q:
    combined = Q()
    for marker in _MUSIC_MARKERS:
        combined |= Q(parent_category_name__icontains=marker)
        combined |= Q(category_name__icontains=marker)
        combined |= Q(subcategory_name__icontains=marker)
        combined |= Q(tournament_name__icontains=marker)
        combined |= Q(event_type__icontains=marker)
    return combined


def _tournament_music_q() -> Q:
    combined = Q()
    for marker in _MUSIC_MARKERS:
        combined |= Q(parent_category_name__icontains=marker)
        combined |= Q(category_name__icontains=marker)
        combined |= Q(tournament_name__icontains=marker)
    return combined


def concert_events_filter_q() -> Q:
    """DB filter for concerts, excluding other music/show and sporting categories."""
    tournament_ids = list(Tournament.objects.filter(_tournament_music_q()).values_list('tournament_id', flat=True)[:800])
    scoped = _event_field_music_q()
    if tournament_ids:
        scoped |= Q(tournament_id_external__in=tournament_ids) | Q(tournament__tournament_id__in=tournament_ids)
    excluded = Q(match_name__icontains='fireworks')
    for marker in _NON_CONCERT_MARKERS:
        for field in ('parent_category_name', 'category_name', 'subcategory_name', 'event_type'):
            excluded |= Q(**{field + '__icontains': marker})
    return scoped & ~excluded


def music_kind_filter_q(kind):
    """Specific catalogue scopes shared by navigation and category pages."""
    if kind == 'concert':
        return concert_events_filter_q()
    terms = {
        'sightseeing': ('sightseeing', 'fireworks', 'attraction'),
        'stand-up-comedy': ('comedy', 'stand up', 'stand-up', 'max amini'),
        'award-show': ('award',), 'festivals': ('festival',),
        'ballet-and-dance': ('ballet', 'dance'), 'alternative-indie': ('alternative', 'indie'),
    }.get(kind, (kind,))
    scoped = Q(pk__in=[])
    for term in terms:
        for field in ('category_name', 'subcategory_name', 'parent_category_name', 'match_name'):
            scoped |= Q(**{field + '__icontains': term})
    return scoped


def tournament_ids_from_catalog_extra(extra: dict[str, Any] | None) -> list[str]:
    if not extra:
        return []
    ids: list[str] = []
    single = str(extra.get('catalog_tournament_id') or extra.get('tournament_id') or '').strip()
    if single:
        ids.append(single)
    for raw in extra.get('catalog_tournament_ids') or extra.get('tournament_ids') or []:
        tid = str(raw or '').strip()
        if tid and tid not in ids:
            ids.append(tid)
    return ids


def tournament_events_filter_q(tournament_ids: list[str]) -> Q:
    if not tournament_ids:
        return Q()
    # The joined external-ID condition already matches exactly the same rows
    # as looking up their PKs first. Avoid a separate query for every section.
    return (
        Q(tournament_id_external__in=tournament_ids)
        | Q(tournament__tournament_id__in=tournament_ids)
    )


def merge_catalog_extras(*layers: dict[str, Any] | None) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for layer in layers:
        if layer:
            merged.update(layer)
    return merged


def apply_catalog_extra_to_event_qs(qs, *extra_layers: dict[str, Any] | None):
    merged = merge_catalog_extras(*extra_layers)
    tournament_ids = tournament_ids_from_catalog_extra(merged)
    if tournament_ids:
        qs = qs.filter(tournament_events_filter_q(tournament_ids))
    category_q = category_filter_from_extra(merged)
    if category_q:
        qs = qs.filter(category_q)
    return qs


def apply_team_competition_scope(queryset, extra):
    """Keep competition landing pages separate from all national-team fixtures."""
    if extra.get('competition_scope') == 'uefa-nations-league':
        return queryset.filter(tournament_name__iregex=r'^(UEFA )?Nations League( 20[0-9]{2}(/[0-9]{2,4})?)?$')
    if extra.get('competition_scope') == 'football-world-cup':
        return queryset.filter(tournament_name__iregex=r'^(FIFA |Football )?World Cup( 20[0-9]{2})?$')
    return queryset
