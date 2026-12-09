"""Canonical CMS storefront event card fields (homepage shape)."""

from __future__ import annotations

from typing import Any, Iterable

from api.event_category import event_category_fields
from api.models import Event
from cms.catalog.curation import item_entity_ref
from cms.pages.catalogs.homepage import (
    _catalog_item_extra,
    _event_date_line,
    _event_price_line,
    _event_subtitle,
    _event_title,
    _event_venue_line,
)
from cms.pages.event_slug import event_page_slug, event_public_href

EVENT_CARD_EXTRA_KEYS = frozenset(
    {
        'date',
        'time',
        'match_date',
        'match_time',
        'city',
        'city_name',
        'country',
        'country_name',
        'seat_categories',
        'category_id',
        'category_name',
        'bg_image',
    }
)


def _event_city_name(event: Event) -> str:
    city = (event.city_name or '').strip()
    if city:
        return city
    if event.venue_id and event.venue is not None:
        return (event.venue.city_name or '').strip()
    return ''


def _event_country_name(event: Event) -> str:
    country = (event.country_name or '').strip()
    if country:
        return country
    if event.venue_id and event.venue is not None:
        return (event.venue.country_name or '').strip()
    return ''


def _event_time_line(event: Event) -> str:
    if (event.match_time or '').strip():
        return event.match_time.strip()
    if event.match_date:
        return event.match_date.strftime('%H:%M').lstrip('0')
    return ''


def event_location_fields(event: Event) -> dict[str, str]:
    city = _event_city_name(event)
    country = _event_country_name(event)
    return {
        'city': city,
        'city_name': city,
        'country': country,
        'country_name': country,
    }


def event_seat_categories(event: Event) -> list[dict[str, Any]]:
    from api.services.venue_blocks import serialize_seat_categories_for_event

    return serialize_seat_categories_for_event(event)


def event_bg_image(event: Event) -> str:
    """Card photo for this event. A saved photo wins. Otherwise the football or music default."""
    from cms.event_defaults import event_display_image

    return event_display_image(event)


def event_card_extra_fields(event: Event, *, tab: str = '') -> dict[str, Any]:
    return dict(_event_card_extra_fields(event, tab=tab))


from cms.public_cache import memoize_catalog_rows


@memoize_catalog_rows
def _event_card_extra_fields(event: Event, *, tab: str = '') -> dict[str, Any]:
    extra = _catalog_item_extra(
        'event',
        event.event_id,
        tab=tab,
        bg_image=event_bg_image(event),
        date=_event_date_line(event),
        time=_event_time_line(event),
        venue=_event_venue_line(event),
        price=_event_price_line(event),
        match_date=event.match_date.isoformat() if event.match_date else None,
        match_time=event.match_time or _event_time_line(event),
        seat_categories=event_seat_categories(event),
        **event_location_fields(event),
        **event_category_fields(event),
    )
    from cms.event_lifecycle import public_state
    state = public_state(event)
    extra.update(lifecycle=state, event_status=state['status'], can_purchase=state['can_purchase'], match_date=state['start'])
    from cms.module_copy import event_timezone
    zone = event_timezone(event)
    extra['venue_timezone'] = str(zone) if zone else ''
    # Only stored venue facts; do not query inventory or infer missing addresses.
    venue = event._state.fields_cache.get('venue')
    if venue:
        extra['venue_address'] = {key: value for key, value in {
            '@type': 'PostalAddress', 'streetAddress': venue.address,
            'addressLocality': venue.city_name, 'addressRegion': venue.address_region,
            'postalCode': venue.postal_code, 'addressCountry': venue.country_code or venue.country_name,
        }.items() if value}
        extra['schema_venue'] = {}
        if venue.latitude is not None and venue.longitude is not None:
            extra['schema_venue']['geo'] = {'@type': 'GeoCoordinates',
                'latitude': float(venue.latitude), 'longitude': float(venue.longitude)}

    extra['is_olympic_session'] = event.is_olympic_session
    extra['session_label'] = event.session_label
    if zone or state['status']=='rescheduled':
        from cms.event_lifecycle import effective_start
        from cms.module_copy import event_timezone
        from django.utils import timezone
        start = effective_start(event)
        local=start.astimezone(zone or timezone.get_current_timezone()) if start else None
        if local:
            extra.update(date=_event_date_line(event), time=local.strftime('%H:%M'), match_time=local.strftime('%H:%M'))
    if not state['can_purchase']:extra['price']=''
    return extra


def event_to_cms_section_item(
    event: Event,
    tab: str,
    sort_order: int,
    *,
    badge: str | None = None,
    subtitle: str | None = None,
    body: str | None = None,
) -> dict[str, Any]:
    slug = event_page_slug(event)
    category = event_category_fields(event)
    location = event_location_fields(event)
    item_extra = event_card_extra_fields(event, tab=tab)
    performer = getattr(event, 'performer_a', None)
    performer_photo = ''
    if performer is not None:
        performer_photo = (performer.bg_image or performer.image or '').strip()
    from cms.event_defaults import event_fallback_image, event_own_image, is_card_photo
    performer_photo = performer_photo if is_card_photo(performer_photo) else ''
    own_image = event_own_image(event) or performer_photo
    fallback = '' if own_image else event_fallback_image(event)
    bg = own_image or fallback
    image_url = own_image or fallback
    if bg:
        item_extra['bg_image'] = bg
    return {
        'id': event.event_id,
        'title': _event_title(event),
        'subtitle': subtitle if subtitle is not None else _event_subtitle(event),
        'body': body if body is not None else '',
        'slug': slug,
        'href': event_public_href(event, slug),
        'image_url': image_url,
        'bg_image': bg,
        'badge': badge if badge is not None else tab,
        'is_visible': True,
        'sort_order': sort_order,
        **category,
        **location,
        'extra': item_extra,
    }


def apply_event_card_catalog_fields(item: dict[str, Any], event: Event) -> dict[str, Any]:
    """Catalog Event is the source of truth for card visuals and fixture fields."""
    category = event_category_fields(event)
    location = event_location_fields(event)
    row = dict(item)
    row.update(category)
    row.update(location)
    from cms.event_defaults import event_fallback_image, event_own_image, is_card_photo
    cms_bg = (row.get('bg_image') if (row.get('extra') or {}).get('bg_image_source') == 'cms' else '') or ''
    cms_bg = cms_bg if is_card_photo(cms_bg) else ''
    own = event_own_image(event)
    fallback = '' if cms_bg or own else event_fallback_image(event)
    bg = cms_bg or own or fallback
    image_url = own or fallback
    row['bg_image'] = bg
    row['image_url'] = image_url
    row['title'] = _event_title(event)
    row['subtitle'] = _event_subtitle(event)
    extra = dict(row.get('extra') or {})
    tab = str(extra.get('tab') or '')
    catalog_extra = event_card_extra_fields(event, tab=tab)
    for key, value in catalog_extra.items():
        if key in ('entity_type', 'entity_id', 'source'):
            extra.setdefault(key, value)
            continue
        extra[key] = value
    extra['bg_image'] = bg
    extra['background_image'] = bg
    row['extra'] = extra
    return row


def _collect_event_ids(items: Iterable[dict[str, Any]]) -> list[str]:
    ids: list[str] = []
    for item in items:
        ref = item_entity_ref(item)
        if ref and ref[0] == 'event':
            ids.append(ref[1])
    return ids


# Every relation a card reads. Rows loaded with these can serve any section, tab or page window.
CARD_RECORD_RELATIONS = ('category', 'category__parent', 'tournament__category__parent', 'venue',
                         'seo_lifecycle', 'performer_a', 'performer_b')


def _request_event_records():
    from cms.public_cache import _request_memo
    memo = _request_memo.get()
    return memo.setdefault('event_card_records', {}) if memo is not None else None


def remember_event_records(rows):
    """Share fully-loaded event rows (all CARD_RECORD_RELATIONS) with later card work in this request."""
    records = _request_event_records()
    if records is not None:
        records.update((row.event_id, row) for row in rows)
    return rows


def _event_records(event_ids):
    """Load each event and its relations once across sections/tabs in a request."""
    records = _request_event_records()
    if records is None:
        records = {}
    missing = set(event_ids).difference(records)
    if missing:
        records.update((identity, None) for identity in missing)
        records.update((row.event_id, row) for row in Event.objects.filter(
            event_id__in=missing,
        ).select_related(*CARD_RECORD_RELATIONS))
    return records


def enrich_event_card_list(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    event_ids = _collect_event_ids(items)
    if not event_ids:
        return items
    events_by_id = _event_records(event_ids)
    enriched: list[dict[str, Any]] = []
    for item in items:
        ref = item_entity_ref(item)
        if ref and ref[0] == 'event':
            event = events_by_id.get(ref[1])
            if event is not None:
                enriched.append(apply_event_card_catalog_fields(item, event))
                continue
        enriched.append(item)
    return enriched


def enrich_nav_event_tree(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    event_ids: list[str] = []

    def walk(tree: list[dict[str, Any]]) -> None:
        for node in tree:
            extra = node.get('extra') or {}
            if extra.get('entity_type') == 'event' and extra.get('entity_id'):
                event_ids.append(str(extra['entity_id']))
            children = node.get('children')
            if isinstance(children, list) and children:
                walk(children)

    walk(nodes)
    if not event_ids:
        return nodes
    events_by_id = _event_records(event_ids)

    def patch(tree: list[dict[str, Any]]) -> list[dict[str, Any]]:
        patched: list[dict[str, Any]] = []
        for node in tree:
            row = dict(node)
            extra = row.get('extra') or {}
            if extra.get('entity_type') == 'event':
                event = events_by_id.get(str(extra.get('entity_id') or ''))
                if event is not None:
                    row = apply_event_card_catalog_fields(row, event)
            children = row.get('children')
            if isinstance(children, list) and children:
                row['children'] = patch(children)
            patched.append(row)
        return patched

    return patch(nodes)


def enrich_section_event_cards(section_payload: dict[str, Any]) -> dict[str, Any]:
    payload = dict(section_payload)
    items = payload.get('items')
    if isinstance(items, list) and items:
        payload['items'] = enrich_event_card_list(items)
    extra = dict(payload.get('extra') or {})
    grouped = extra.get('items_by_tab')
    if isinstance(grouped, dict):
        extra['items_by_tab'] = {
            tab: enrich_event_card_list(list(rows or [])) for tab, rows in grouped.items()
        }
        payload['extra'] = extra
    children = payload.get('children')
    if isinstance(children, list) and children:
        payload['children'] = enrich_nav_event_tree(children)
    return payload
