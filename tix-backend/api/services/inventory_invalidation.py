"""Explicit per-event invalidation; does not flush the stable catalog cache."""
from django.db import transaction
from django.core.cache import cache


def invalidate_event_inventory(event_id):
    event_id = str(event_id)
    def clear():
        from cms.derived_cache import invalidate_event_derivatives
        invalidate_event_derivatives(event_id)
        key = f'event:inventory:v1:{event_id}'
        cache.delete_many([key, f'event:inventory-db:v1:{event_id}', key + ':supplier-rows', f'event:inventory-summary:v1:{event_id}'])
    transaction.on_commit(clear)
