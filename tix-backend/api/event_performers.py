from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from django.db.models import Q

from api.models import Event, Performer

EventSide = Literal['a', 'b']


@dataclass(frozen=True)
class EventSideDisplay:
    performer_id: str
    name: str
    image: str


def _cached_performer(event: Event, side: EventSide) -> Performer | None:
    cache_key = 'performer_a' if side == 'a' else 'performer_b'
    fields_cache = event._state.fields_cache
    if cache_key in fields_cache:
        return fields_cache[cache_key]
    fk_id = event.performer_a_id if side == 'a' else event.performer_b_id
    if not fk_id:
        return None
    return Performer.objects.filter(pk=fk_id).first()


def _side_attrs(event: Event, side: EventSide) -> tuple:
    if side == 'a':
        return (
            _cached_performer(event, side),
            event.team_id_a,
            event.team_name_a,
            event.team_image_a,
        )
    return (
        _cached_performer(event, side),
        event.team_id_b,
        event.team_name_b,
        event.team_image_b,
    )


def event_side_display(event: Event, side: EventSide) -> EventSideDisplay:
    """Resolve performer id, name, and image for an event side.

    When ``performer_a`` / ``performer_b`` is set, the linked ``Performer`` row is the
    source of truth (admin edits). Denormalized ``team_*`` fields are fallbacks only.
    """
    performer, team_id, team_name, team_image = _side_attrs(event, side)
    if performer is not None:
        return EventSideDisplay(
            performer_id=performer.performer_id,
            name=(performer.name or team_name or '').strip(),
            image=(performer.image or team_image or '').strip(),
        )
    pid = (team_id or '').strip()
    if pid and not team_name and not team_image:
        cached = getattr(event, f'_performer_lookup_{side}', None)
        if cached is None:
            cached = Performer.objects.filter(performer_id=pid).first()
            setattr(event, f'_performer_lookup_{side}', cached)
        if cached is not None:
            return EventSideDisplay(
                performer_id=cached.performer_id,
                name=(cached.name or team_name or '').strip(),
                image=(cached.image or team_image or '').strip(),
            )
    return EventSideDisplay(
        performer_id=pid,
        name=(team_name or '').strip(),
        image=(team_image or '').strip(),
    )


def apply_event_performer_fields_to_representation(event: Event, data: dict) -> dict:
    """Patch serialized event dict so team_* fields reflect linked performers."""
    side_a = event_side_display(event, 'a')
    side_b = event_side_display(event, 'b')
    if side_a.name or side_a.image or side_a.performer_id:
        if side_a.name:
            data['team_name_a'] = side_a.name
        if side_a.image:
            data['team_image_a'] = side_a.image
        if side_a.performer_id:
            data['team_id_a'] = side_a.performer_id
    if side_b.name or side_b.image or side_b.performer_id:
        if side_b.name:
            data['team_name_b'] = side_b.name
        if side_b.image:
            data['team_image_b'] = side_b.image
        if side_b.performer_id:
            data['team_id_b'] = side_b.performer_id
    return data


def propagate_performer_to_events(performer: Performer) -> int:
    """Copy performer name/image onto denormalized event columns for consistency."""
    pid = performer.performer_id
    name = performer.name or ''
    image = performer.image or ''
    updated = 0
    updated += Event.objects.filter(performer_a_id=pid).update(
        team_id_a=pid,
        team_name_a=name,
        team_image_a=image,
    )
    updated += Event.objects.filter(performer_b_id=pid).update(
        team_id_b=pid,
        team_name_b=name,
        team_image_b=image,
    )
    if name or image:
        q_a = Q(team_id_a=pid) & ~Q(performer_a_id=pid)
        q_b = Q(team_id_b=pid) & ~Q(performer_b_id=pid)
        updated += Event.objects.filter(q_a).update(team_name_a=name, team_image_a=image)
        updated += Event.objects.filter(q_b).update(team_name_b=name, team_image_b=image)
    return updated


def refresh_cms_entity_pages_for_performer(performer: Performer) -> None:
    """Refresh artist/team CMS page metadata when a performer row changes."""
    from cms.models import SitePage
    from cms.pages.factory import ensure_artist_entity_page, ensure_team_entity_page
    from cms.pages.kinds import ENTITY_ARTIST, ENTITY_TEAM

    pid = performer.performer_id
    name = performer.name or pid
    image = performer.image or ''

    for page in SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL):
        extra = page.extra or {}
        if str(extra.get('catalog_id') or '').strip() != pid:
            continue
        kind = extra.get('entity_kind')
        if kind == ENTITY_ARTIST:
            ensure_artist_entity_page(pid, name, slug=page.slug, image_url=image)
        elif kind == ENTITY_TEAM:
            ensure_team_entity_page(pid, name, slug=page.slug, image_url=image)


def after_performer_saved(performer: Performer) -> None:
    propagate_performer_to_events(performer)
    from api.services.catalog_reset import reset_import_active
    from api.services.catalog_import import catalog_import_active
    if not reset_import_active() and not catalog_import_active():
        refresh_cms_entity_pages_for_performer(performer)
