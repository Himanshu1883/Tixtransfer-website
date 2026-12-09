"""Explicit cache publication for bulk visibility writes (signals are bypassed)."""
from django.db import transaction
from cms.public_cache import bump_public_cache


def update_visibility(queryset, **values):
    updated = queryset.update(**values)
    if updated:
        # A shared navigation/page may reference many events; inventory-only
        # invalidation cannot invalidate its stable cached membership.
        transaction.on_commit(bump_public_cache)
    return updated
