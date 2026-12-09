from __future__ import annotations

from django.db import models

from api.models import Event, Tournament
from api.serializers import TournamentDetailSerializer
from cms.pages.catalogs.homepage import FOOTBALL_CATEGORY_FILTER
from cms.pages.tournament_slug import (
    tournament_catalog_href,
    tournament_page_slug,
    tournament_public_href,
)


def _upcoming_event_count(tournament: Tournament) -> int:
    from django.utils import timezone

    now = timezone.now()
    return (
        Event.objects.filter(FOOTBALL_CATEGORY_FILTER)
        .filter(models.Q(tournament_id=tournament.tournament_id) | models.Q(tournament_id_external=tournament.tournament_id))
        .filter(models.Q(match_date__gte=now) | models.Q(match_date__isnull=True))
        .count()
    )


def serialize_tournament_for_cms(
    tournament: Tournament,
    *,
    locale: str = 'en',
    slug: str | None = None,
) -> dict:
    page_slug = slug or tournament_page_slug(tournament)
    serializer = TournamentDetailSerializer(tournament, context={'locale': locale, 'request': None})
    payload = dict(serializer.data)
    payload['slug'] = page_slug
    from cms.pages.entity_storefront_href import resolve_tournament_storefront_href

    payload['storefront_href'] = resolve_tournament_storefront_href(tournament, slug=page_slug)
    payload['href'] = tournament_public_href(tournament, page_slug)
    payload['href_catalog'] = tournament_catalog_href(tournament, page_slug)
    payload['upcoming_event_count'] = _upcoming_event_count(tournament)
    if tournament.category_id and tournament.category:
        payload['category'] = {
            'category_id': tournament.category_id,
            'name': tournament.category.name,
            'slug': tournament.category.slug,
            'parent_id': tournament.category.parent_id,
        }
    return payload
