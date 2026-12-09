from __future__ import annotations

from typing import Any

from api.models import Category, Event, Tournament


def _cached_category(event: Event) -> Category | None:
    cache_key = 'category'
    fields_cache = event._state.fields_cache
    if cache_key in fields_cache:
        return fields_cache[cache_key]
    if not event.category_id:
        return None
    return Category.objects.filter(pk=event.category_id).select_related('parent').first()


def _cached_tournament(event: Event) -> Tournament | None:
    cache_key = 'tournament'
    fields_cache = event._state.fields_cache
    if cache_key in fields_cache:
        return fields_cache[cache_key]
    if not event.tournament_id:
        return None
    return (
        Tournament.objects.filter(pk=event.tournament_id)
        .select_related('category', 'category__parent')
        .first()
    )


def resolve_event_category(event: Event) -> dict[str, Any]:
    """Resolve category id and display names for API/catalog payloads."""
    category_id = event.category_id
    category_name = (event.category_name or event.subcategory_name or '').strip()
    parent_category_name = (event.parent_category_name or '').strip()
    subcategory_name = (event.subcategory_name or '').strip()

    category = _cached_category(event)
    if category is not None:
        category_id = category.pk
        category_name = (category.name or category_name).strip()
        if category.parent_id:
            parent = category.parent
            if parent is not None:
                parent_category_name = (parent.name or parent_category_name).strip()
    else:
        tournament = _cached_tournament(event)
        if tournament is not None:
            if tournament.category_id:
                category_id = tournament.category_id
                tour_cat = tournament.category
                if tour_cat is not None:
                    category_name = (
                        tour_cat.name or category_name or (tournament.category_name or '').strip()
                    ).strip()
                    if tour_cat.parent_id and tour_cat.parent is not None:
                        parent_category_name = (
                            tour_cat.parent.name
                            or parent_category_name
                            or (tournament.parent_category_name or '').strip()
                        ).strip()
                else:
                    category_name = category_name or (tournament.category_name or '').strip()
                    parent_category_name = parent_category_name or (
                        tournament.parent_category_name or ''
                    ).strip()
            else:
                category_name = category_name or (tournament.category_name or '').strip()
                parent_category_name = parent_category_name or (
                    tournament.parent_category_name or ''
                ).strip()

    if not subcategory_name and category_name:
        subcategory_name = category_name

    return {
        'category_id': category_id,
        'category_name': category_name,
        'parent_category_name': parent_category_name,
        'subcategory_name': subcategory_name,
    }


def event_category_fields(event: Event) -> dict[str, Any]:
    """Minimal category fields for catalog cards and search hits."""
    resolved = resolve_event_category(event)
    return {
        'category_id': resolved['category_id'],
        'category_name': resolved['category_name'],
    }


# Backward-compatible alias
event_category_pair = event_category_fields


def apply_event_category_fields_to_representation(event: Event, data: dict) -> dict:
    """Patch serialized event dict with resolved category fields."""
    resolved = resolve_event_category(event)
    category_id = resolved['category_id']
    if category_id is not None:
        data['category_id'] = category_id
    data['category_name'] = resolved['category_name']
    data['parent_category_name'] = resolved['parent_category_name']
    if resolved['subcategory_name']:
        data['subcategory_name'] = resolved['subcategory_name']
    return data
