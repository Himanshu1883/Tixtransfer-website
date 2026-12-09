"""Keep one canonical storefront href per tournament (football vs sports mega nav)."""

from __future__ import annotations

import time
from typing import Any

from api.models import Tournament
from cms.pages.entity_storefront_href import (
    clear_entity_page_href_index_cache,
    default_tournament_storefront_href,
    normalize_storefront_href,
    resolve_tournament_storefront_href,
)
from cms.pages.tournament_slug import tournament_page_slug
from cms.public_cache import bump_public_cache


def canonical_tournament_href_for_navigation(tournament: Tournament) -> str:
    """Use the admin-set path, normalizing old football-hub-prefixed values."""
    current = normalize_storefront_href(tournament.storefront_href or '')
    return current or resolve_tournament_storefront_href(tournament)


def sync_canonical_tournament_storefront_hrefs(
    *,
    max_seconds: float = 55.0,
    chunk_size: int = 250,
) -> dict[str, Any]:
    """
    Persist canonical hrefs on catalog rows (bounded runtime for production cron).
    """
    clear_entity_page_href_index_cache()
    started = time.monotonic()
    scanned = 0
    updated = 0
    skipped_deadline = 0

    for tournament in Tournament.objects.only(
        'tournament_id',
        'tournament_name',
        'storefront_href',
        'parent_category_name',
        'category_name',
    ).iterator(chunk_size=chunk_size):
        if time.monotonic() - started >= max_seconds:
            skipped_deadline = 1
            break
        scanned += 1
        canonical = canonical_tournament_href_for_navigation(tournament)
        if not canonical:
            continue
        current = (tournament.storefront_href or '').strip()
        if current == canonical:
            continue
        Tournament.objects.filter(pk=tournament.pk).update(storefront_href=canonical)
        updated += 1

    bump_public_cache()
    clear_entity_page_href_index_cache()
    elapsed = round(time.monotonic() - started, 2)
    return {
        'scanned': scanned,
        'updated': updated,
        'elapsed_seconds': elapsed,
        'hit_time_limit': bool(skipped_deadline),
    }
