"""Storefront slugs and URLs for event detail pages (live site pattern)."""

from __future__ import annotations

from django.utils.text import slugify

from api.models import Event
from cms.slugs import storefront_slugify
from cms.models import SitePage
from cms.pages.kinds import ENTITY_EVENT


def event_page_slug(event: Event, *, existing: set[str] | None = None) -> str:
    """Stable slug for CMS entity pages (/api/cms/events/<slug>/)."""
    from cms.slugs import replace_restricted_slug_terms

    base = replace_restricted_slug_terms(storefront_slugify(event.match_name or '')[:70])
    if not base:
        base = slugify(event.event_id)[:70] or event.event_id
    slug = base
    if existing is not None:
        if slug in existing:
            suffix = slugify(event.event_id)[:12] or event.event_id[-12:]
            slug = f'{base}-{suffix}'[:80]
        existing.add(slug)
    return slug


MUSIC_CATEGORY_MARKERS = ('music', 'concert', 'comedy', 'theatre', 'theater', 'festival', 'show')


def _music_artist_base(event: Event, tournament: str) -> str | None:
    """A music show with no tournament is listed under its artist's page: 'Ed Sheeran in London'
    -> ed-sheeran-tickets/event/<id>, the same page the artist's own URL uses."""
    if tournament or not event.performer_a_id:
        return None
    blob = ' '.join(str(getattr(event, field, '') or '').lower()
                    for field in ('parent_category_name', 'category_name', 'subcategory_name'))
    if not any(marker in blob for marker in MUSIC_CATEGORY_MARKERS):
        return None
    name = storefront_slugify((event.performer_a.name or '').strip())[:80]
    if not name:
        return None
    from cms.slugs import replace_restricted_slug_terms

    return replace_restricted_slug_terms(f'{name}-tickets')[:150]


def event_storefront_slug(event: Event) -> str:
    """Path segment before /event/<event_id> (e.g. premier-league-...-tickets)."""
    tournament = storefront_slugify((event.tournament_name or '').strip())
    match = storefront_slugify((event.match_name or '').strip())
    if match == 'abu-dhabi-grand-prix-saturday-pass' and tournament in ('abu-dhabi-formula-1', 'f1', 'formula-1'):
        return 'f1-abu-dhabi-grand-prix-saturday-pass-tickets'
    artist_base = _music_artist_base(event, tournament)
    if artist_base:
        return artist_base
    if tournament and match:
        base = f'{tournament}-{match}'
    elif match:
        base = match
    elif tournament:
        base = tournament
    else:
        base = slugify(event.event_id) or event.event_id
    if not str(base).endswith('-tickets'):
        base = f'{base}-tickets'
    from cms.slugs import replace_restricted_slug_terms

    return replace_restricted_slug_terms(str(base))[:150]


def swapped_vs_storefront_slug(event: Event) -> str | None:
    """Home/away reversed slug, e.g. arsenal-vs-chelsea when the event is Chelsea vs Arsenal."""
    match = storefront_slugify((event.match_name or '').strip())
    if '-vs-' not in match:
        return None
    home, away = match.split('-vs-', 1)
    if not home or not away or home == away:
        return None
    tournament = storefront_slugify((event.tournament_name or '').strip())
    swapped = f'{away}-vs-{home}'
    base = f'{tournament}-{swapped}' if tournament else swapped
    if not str(base).endswith('-tickets'):
        base = f'{base}-tickets'
    from cms.slugs import replace_restricted_slug_terms

    return replace_restricted_slug_terms(str(base))[:150]


def event_public_href(event: Event, slug: str | None = None) -> str:
    """Storefront path matching staging.1boxoffice.com (locale prefix added by frontend)."""
    if slug and str(slug).endswith('-tickets'):
        path_slug = slug
    else:
        path_slug = event_storefront_slug(event)
    event_id = str(event.external_numeric_id or event.event_id or '').strip()
    return f'/{path_slug}/event/{event_id}'


def _event_queryset():
    return Event.objects.select_related(
        'tournament',
        'category',
        'category__parent',
        'venue',
        'performer_a',
        'performer_b',
    )


def resolve_event(identifier: str) -> Event | None:
    """Resolve an event by primary key (event_id) or CMS storefront slug."""
    trimmed = (identifier or '').strip()
    if not trimmed:
        return None
    if trimmed.isdigit() and len(trimmed) <= 18:
        event = _event_queryset().filter(external_numeric_id=int(trimmed)).first()
        if event is not None:
            return event
        from hashlib import md5
        event = _event_queryset().filter(event_id=md5(trimmed.encode()).hexdigest()).first()
        if event is not None:
            return event
    event = _event_queryset().filter(event_id=trimmed).first()
    if event is not None:
        return event

    page = (
        SitePage.objects.filter(
            page_type=SitePage.TYPE_ENTITY_DETAIL,
            slug=trimmed,
        )
        .filter(extra__entity_kind=ENTITY_EVENT)
        .first()
    )
    if page is not None:
        extra = page.extra or {}
        event_id = str(extra.get('catalog_id') or extra.get('event_id') or '').strip()
        if event_id:
            return _event_queryset().filter(event_id=event_id).first()

    page = SitePage.objects.filter(
        page_type=SitePage.TYPE_ENTITY_DETAIL,
        extra__storefront_slug=trimmed,
    ).first()
    if page is not None:
        extra = page.extra or {}
        event_id = str(extra.get('catalog_id') or extra.get('event_id') or '').strip()
        if event_id:
            return _event_queryset().filter(event_id=event_id).first()

    if trimmed.endswith('-tickets'):
        for row in Event.objects.select_related('performer_a').only(
            'event_id',
            'match_name',
            'tournament_name',
            'parent_category_name',
            'category_name',
            'subcategory_name',
            'performer_a__name',
        ).order_by('-match_date')[:8000]:
            legacy = slugify(f'{row.tournament_name}-{row.match_name}') + '-tickets'
            if event_storefront_slug(row) == trimmed or legacy == trimmed:
                return _event_queryset().filter(event_id=row.event_id).first()

    for event in Event.objects.only('event_id', 'match_name').order_by('-match_date')[:8000]:
        if event_page_slug(event) == trimmed:
            return _event_queryset().filter(event_id=event.event_id).first()
    return None
