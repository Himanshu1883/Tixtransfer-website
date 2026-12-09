"""Storefront slugs and URLs for tournament entity pages."""

from __future__ import annotations

from api.models import Tournament
from cms.models import SitePage
from cms.pages.factory import entity_page_slug
from cms.pages.kinds import DIRECTORY_FOOTBALL_TOURNAMENTS, ENTITY_TOURNAMENT


def tournament_page_slug(tournament: Tournament) -> str:
    name = tournament.tournament_name or tournament.tournament_id
    return entity_page_slug(name, tournament.tournament_id)


def tournament_public_href(tournament: Tournament, slug: str | None = None) -> str:
    from cms.pages.entity_storefront_href import resolve_tournament_storefront_href

    return resolve_tournament_storefront_href(tournament, slug=slug)


def tournament_catalog_href(tournament: Tournament, slug: str | None = None) -> str:
    """Alternate storefront path (alias)."""
    page_slug = slug or tournament_page_slug(tournament)
    return f'/tournaments/{page_slug}'


def _tournament_queryset():
    return Tournament.objects.select_related('category', 'category__parent')


def resolve_tournament(identifier: str) -> Tournament | None:
    trimmed = (identifier or '').strip()
    if not trimmed:
        return None

    tournament = _tournament_queryset().filter(tournament_id=trimmed).first()
    if tournament is not None:
        return tournament

    page = (
        SitePage.objects.filter(
            page_type=SitePage.TYPE_ENTITY_DETAIL,
            slug=trimmed,
        )
        .filter(extra__entity_kind=ENTITY_TOURNAMENT)
        .first()
    )
    if page is not None:
        extra = page.extra or {}
        tid = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
        if tid:
            return _tournament_queryset().filter(tournament_id=tid).first()

    page = SitePage.objects.filter(
        page_type=SitePage.TYPE_ENTITY_DETAIL,
        extra__storefront_slug=trimmed,
    ).first()
    if page is not None and (page.extra or {}).get('entity_kind') == ENTITY_TOURNAMENT:
        extra = page.extra or {}
        tid = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
        if tid:
            return _tournament_queryset().filter(tournament_id=tid).first()

    for row in _tournament_queryset().order_by('-total_match', 'tournament_name')[:5000]:
        if tournament_page_slug(row) == trimmed:
            return row
    return None
