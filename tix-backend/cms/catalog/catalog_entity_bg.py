"""Resolve ``bg_image`` from catalog tables — single source for API, CMS cards, and navigation."""

from __future__ import annotations

from typing import Any

from api.models import Category, Event, Performer, Tournament, Venue
from cms.catalog.event_cards import event_bg_image
from cms.catalog.team_cards import team_bg_image
from cms.catalog.tournament_cards import tournament_bg_image


def performer_bg_image(performer: Performer) -> str:
    return (performer.bg_image or '').strip()


def category_bg_image(category: Category) -> str:
    return (category.bg_image or '').strip()


def venue_bg_image(venue: Venue) -> str:
    return (venue.bg_image or '').strip()


def resolve_entity_bg_image(
    entity_type: str,
    entity_id: str,
    *,
    label: str = '',
) -> str:
    entity_type = (entity_type or '').strip().lower()
    entity_type = {'artist': 'performer', 'match': 'event'}.get(entity_type, entity_type)
    entity_id = (entity_id or '').strip()
    if not entity_type or not entity_id:
        return ''

    if entity_type == 'tournament':
        tournament = Tournament.objects.filter(tournament_id=entity_id).first()
        return tournament_bg_image(tournament) if tournament else ''

    if entity_type == 'event':
        event = Event.objects.filter(event_id=entity_id).first()
        return event_bg_image(event) if event else ''

    if entity_type in ('performer', 'artist'):
        performer = Performer.objects.filter(performer_id=entity_id).first()
        return performer_bg_image(performer) if performer else ''

    if entity_type == 'team':
        return team_bg_image(entity_id, label)

    if entity_type == 'category':
        try:
            category = Category.objects.filter(pk=int(entity_id)).first()
        except (TypeError, ValueError):
            category = None
        return category_bg_image(category) if category else ''

    if entity_type == 'venue':
        venue = Venue.objects.filter(venue_id=entity_id).first()
        return venue_bg_image(venue) if venue else ''

    return ''


def batch_resolve_entity_bg_images(refs: list[tuple[str, str, str]]) -> dict[tuple[str, str], str]:
    """One query per entity type. ``refs`` are (entity_type, entity_id, label)."""
    aliases = {'artist': 'performer', 'match': 'event'}
    grouped: dict[str, set[str]] = {}
    labels: dict[tuple[str, str], str] = {}
    for raw_type, raw_id, label in refs:
        entity_type = aliases.get((raw_type or '').strip().lower(), (raw_type or '').strip().lower())
        entity_id = (raw_id or '').strip()
        if not entity_type or not entity_id:
            continue
        grouped.setdefault(entity_type, set()).add(entity_id)
        labels[(entity_type, entity_id)] = label or ''

    found: dict[tuple[str, str], str] = {}
    if grouped.get('tournament'):
        for row in Tournament.objects.filter(tournament_id__in=grouped['tournament']):
            found[('tournament', row.tournament_id)] = tournament_bg_image(row)
    if grouped.get('event'):
        for row in Event.objects.filter(event_id__in=grouped['event']):
            found[('event', row.event_id)] = event_bg_image(row)
    if grouped.get('performer'):
        for row in Performer.objects.filter(performer_id__in=grouped['performer']):
            found[('performer', row.performer_id)] = performer_bg_image(row)
    if grouped.get('venue'):
        for row in Venue.objects.filter(venue_id__in=grouped['venue']):
            found[('venue', row.venue_id)] = venue_bg_image(row)
    if grouped.get('category'):
        ids = []
        for raw in grouped['category']:
            try:
                ids.append(int(raw))
            except (TypeError, ValueError):
                continue
        for row in Category.objects.filter(pk__in=ids):
            found[('category', str(row.pk))] = category_bg_image(row)
    if grouped.get('team'):
        from cms.catalog.team_cards import batch_team_bg_images

        team_refs = [(entity_id, labels.get(('team', entity_id), '')) for entity_id in grouped['team']]
        for entity_id, bg in batch_team_bg_images(team_refs).items():
            found[('team', entity_id)] = bg
    return found


def fill_missing_entity_backgrounds(rows: list[dict[str, Any]]) -> None:
    pending = [row for row in rows if not (row.get('bg_image') or '').strip() and row.get('entity_type') and row.get('entity_id')]
    if not pending:
        return
    found = batch_resolve_entity_bg_images(
        [(row['entity_type'], row['entity_id'], row.get('title') or '') for row in pending]
    )
    aliases = {'artist': 'performer', 'match': 'event'}
    for row in pending:
        entity_type = aliases.get(str(row['entity_type']).strip().lower(), str(row['entity_type']).strip().lower())
        row['bg_image'] = found.get((entity_type, str(row['entity_id']).strip()), '')


def attach_catalog_bg_image(row: dict[str, Any]) -> dict[str, Any]:
    """Set top-level and extra ``bg_image`` from catalog when the row references an entity."""
    payload = dict(row)
    extra = dict(payload.get('extra') or {})
    entity_type = str(extra.get('entity_type') or '').strip()
    entity_id = str(extra.get('entity_id') or '').strip()
    if not entity_type or not entity_id:
        return payload
    explicit = enrich_catalog_backgrounds({'kind': entity_type, 'catalog_id': entity_id})
    bg = explicit.get('bg_image') or (payload.get('bg_image') or extra.get('bg_image') or '').strip()
    if not bg:
        bg = resolve_entity_bg_image(entity_type, entity_id, label=str(payload.get('label') or payload.get('title') or ''))
    if bg:
        payload['bg_image'] = bg
        extra['bg_image'] = bg
        extra['background_image'] = bg
        payload['extra'] = extra
    return payload


def enrich_nav_entity_bg_tree(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Resolve catalog images once per entity type, retaining CMS/team fallbacks."""
    tree = enrich_catalog_backgrounds(nodes)
    from cms.catalog.team_cards import batch_team_bg_images
    refs = []

    def collect(rows):
        for row in rows:
            extra = row.get('extra') or {}
            if extra.get('entity_type') == 'team' and extra.get('entity_id') and not (row.get('bg_image') or extra.get('bg_image')):
                refs.append((str(extra['entity_id']), str(row.get('label') or row.get('title') or '')))
            if isinstance(row.get('children'), list):
                collect(row['children'])

    collect(tree)
    team_fallbacks = batch_team_bg_images(refs)

    def patch(rows):
        for row in rows:
            extra = dict(row.get('extra') or {})
            kind = str(extra.get('entity_type') or '').strip()
            identity = str(extra.get('entity_id') or '').strip()
            if kind and identity:
                bg = (row.get('bg_image') or extra.get('bg_image') or '').strip()
                if not bg and kind == 'team':
                    bg = team_fallbacks.get(identity, '')
                if bg:
                    row['bg_image'] = bg
                    row['extra'] = {**extra, 'bg_image': bg, 'background_image': bg}
            children = row.get('children')
            if isinstance(children, list):
                patch(children)

    patch(tree)
    return tree


def enrich_nav_catalog_tree(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from cms.catalog.event_cards import enrich_nav_event_tree
    from cms.catalog.tournament_cards import enrich_nav_tournament_tree

    tree = enrich_nav_tournament_tree(nodes)
    tree = enrich_nav_event_tree(tree)
    return enrich_nav_entity_bg_tree(tree)


def enrich_catalog_backgrounds(payload: Any) -> Any:
    """Overlay explicit catalog backgrounds on all referenced cards, in bounded queries.

    Includes nested tabs, menus, directory rows and admin previews. Only an explicit
    catalog image replaces fallbacks; an explicit CMS card choice takes precedence.
    """
    aliases = {'artist': 'performer', 'team': 'performer', 'match': 'event'}
    models = {'performer': Performer, 'event': Event, 'tournament': Tournament,
              'venue': Venue, 'category': Category}
    refs: dict[str, set[str]] = {}

    def reference(row):
        extra = row.get('extra') or {}
        if not isinstance(extra, dict):
            extra = {}
        kind = str(extra.get('entity_type') or extra.get('override_entity_type') or
                   extra.get('entity_kind') or row.get('kind') or row.get('type') or '')
        kind = aliases.get(kind, kind)
        identity = str(extra.get('catalog_entity_id') or extra.get('entity_id') or
                       row.get('catalog_id') or row.get('id') or '')
        if kind not in models or not identity or (kind == 'category' and not identity.isdigit()):
            return None
        return kind, identity

    def collect(value):
        if isinstance(value, list):
            for child in value:
                collect(child)
        elif isinstance(value, dict):
            ref = reference(value)
            if ref:
                refs.setdefault(ref[0], set()).add(ref[1])
            for child in value.values():
                if isinstance(child, (dict, list)):
                    collect(child)

    collect(payload)
    from cms.public_cache import _request_memo
    memo = _request_memo.get()
    backgrounds = memo.setdefault('catalog_backgrounds', {}) if memo is not None else {}
    for kind, ids in refs.items():
        missing = {identity for identity in ids if (kind, identity) not in backgrounds}
        if not missing:
            continue
        # Remember absent rows/images too, but only for this request.
        backgrounds.update(((kind, identity), '') for identity in missing)
        for identity, bg in models[kind].objects.filter(pk__in=missing).values_list('pk', 'bg_image'):
            backgrounds[(kind, str(identity))] = (bg or '').strip()

    from cms.image_urls import normalize_image_url

    def patch(value):
        if isinstance(value, list):
            return [patch(child) for child in value]
        if not isinstance(value, dict):
            # Numbers, booleans and None are most leaves; only strings can be image URLs.
            return normalize_image_url(value) if isinstance(value, str) else value
        row = {key: patch(child)
               for key, child in value.items()}
        extra = value.get('extra') or {}
        if not isinstance(extra, dict):
            extra = {}
        bg = (value.get('bg_image') if extra.get('bg_image_source') == 'cms' else '') or backgrounds.get(reference(value))
        if bg:
            bg = normalize_image_url(bg)
            row['bg_image'] = bg
            if 'background_image_url' in row:
                row['background_image_url'] = bg
            if 'extra' in row:
                row['extra'] = {**(row.get('extra') or {}), 'bg_image': bg, 'background_image': bg}
        return row

    return patch(payload)
