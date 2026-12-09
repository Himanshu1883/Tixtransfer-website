"""GET /api/cms/resolve/<slug>/ — which kind of storefront page a root slug is.

The storefront's /<slug> route renders one of several page kinds and used to find out which by
asking each kind's detail endpoint in turn (music category, performer, tournament, sports
category, team, venue, fixture): up to seven calls in a row, most of them 404s. This answers in
one call, checking the kinds in the same order and with the same slug rules as the storefront
(src/app/[slug]/page.tsx), using the same lookups as each detail endpoint. The storefront then
asks only for that kind (and anything after it in the order), so its own rendering rules apply
unchanged.

Response: {"data": {"kind": "<kind>"}}; 404 when no kind matches.
"""
from django.core.cache import cache
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from cms.api.base import APIView
from cms.public_cache import content_cache_version

# The storefront's order; the first kind that exists wins.
KINDS = ('music_category', 'performer', 'tournament', 'sports_category', 'team', 'venue', 'event')


def _tickets(slug: str) -> str:
    return slug if slug.endswith('-tickets') else f'{slug}-tickets'


def _music_category(slug: str) -> bool:
    from cms.pages.music_category_pages import resolve
    return resolve(slug) is not None


def _performer(slug: str) -> bool:
    from cms.pages.performer_pages import published_performer_page
    return published_performer_page(_tickets(slug)) is not None


def _tournament(slug: str) -> bool:
    from cms.pages.resolve import get_or_create_published_tournament_page
    suffixed = _tickets(slug)
    return any(
        get_or_create_published_tournament_page(candidate) is not None
        for candidate in dict.fromkeys([suffixed, suffixed.removesuffix('-tickets')])
    )


def _sports_category(slug: str) -> bool:
    from cms.pages.sports_category_pages import get_or_create_published_sports_category_page
    return get_or_create_published_sports_category_page(slug) is not None


def _team(slug: str) -> bool:
    from cms.pages.resolve import get_or_create_published_team_page
    page = get_or_create_published_team_page(slug)
    return page is not None and page.sections.exists()


def _venue(slug: str) -> bool:
    from cms.venue_pages import resolve_venue_page
    return resolve_venue_page(slug, 'detail') is not None


def is_event_storefront_slug(slug: str) -> bool:
    """Live fixture URLs end in -tickets, or -tickets-<date> when two matches share a card."""
    return slug.endswith('-tickets') or '-tickets-' in slug


def _event(slug: str) -> bool:
    if not is_event_storefront_slug(slug):
        return False
    from cms.pages.resolve import get_or_create_published_event_page
    return get_or_create_published_event_page(slug) is not None


CHECKS = {
    'music_category': _music_category,
    'performer': _performer,
    'tournament': _tournament,
    'sports_category': _sports_category,
    'team': _team,
    'venue': _venue,
    'event': _event,
}


def resolve_slug_kind(slug: str) -> str | None:
    """The first page kind `slug` is, in the storefront's order; cached until the next CMS change.
    Keyed on the content revision: ticket stock changes don't change which kind a slug is, and
    re-running the lookups after every stock rotation was ~9% of API samples under load."""
    key = f'cms:resolve:v5:{content_cache_version()}:{slug}'
    cached = cache.get(key)
    if cached is not None:
        return cached or None
    kind = next((name for name in KINDS if CHECKS[name](slug)), None)
    cache.set(key, kind or '', 3600)
    return kind


class CmsResolveSlugView(APIView):
    """Which kind of storefront page a root slug is (music category, performer, tournament, sports
    category, team, venue or event), so the storefront fetches only that page: {"data": {"kind": …}},
    404 when nothing matches."""

    permission_classes = [AllowAny]

    def get(self, request, slug: str):
        from urllib.parse import unquote

        kind = resolve_slug_kind(unquote(unquote(slug)))
        if kind is None:
            return Response({'error': {'status_code': 404, 'message': 'No page for this slug.', 'details': {}}}, status=404)
        return Response({'data': {'kind': kind}}, headers={'Cache-Control': 'no-store'})
