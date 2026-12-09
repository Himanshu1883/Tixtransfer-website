"""The seating map a venue page shows: the venue's own SVG, coloured block by block.

The map is chosen in this order:
  1. the CMS ``seating-map`` image, when an admin set it (``cms_preserved``) and no other
     venue page uses the same file;
  2. ``Venue.image`` (the SeatsBrokers map), unless another venue uses the same file;
  3. the seeded CMS ``seating-map`` image, unless another venue page uses the same file;
  4. none: the page shows its "no map yet" state.

A file used by several venues is a placeholder (e.g. ``tba-map-…svg`` is Juventus' Allianz
Stadium and was attached to A. Le Coq Arena), so it is never shown as a venue's own map.

Blocks come from ``Venue.blocks``: ``full_block_name`` is the SVG's ``data-section``, and each
block keeps its own ``block_color``. A category's legend colour is its blocks' most common colour.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from api.models import Venue
from cms.models import PageSection
from cms.preserve import is_cms_preserved

_COLOR = re.compile(
    r'^(#[0-9a-f]{3,8}|rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*(,\s*(0|1|0?\.\d+)\s*)?\))$',
    re.IGNORECASE,
)


# SeatsBrokers gives blocks it has no colour for a placeholder black (all 85 blocks of Ahoy
# Rotterdam, some blocks of 124 other venues); treated as no colour, so they keep the map's own.
_PLACEHOLDER_BLACK = re.compile(r'^(#000(000)?(ff)?|rgba?\(\s*0\s*,\s*0\s*,\s*0\s*(,\s*1(\.0+)?\s*)?\))$', re.IGNORECASE)


def clean_color(value: Any) -> str:
    color = str(value or '').strip()
    return color if _COLOR.match(color) and not _PLACEHOLDER_BLACK.match(color) else ''


def _venue_image_is_own(venue: Venue) -> bool:
    return bool(venue.image) and not Venue.objects.filter(image=venue.image).exclude(pk=venue.pk).exists()


def _cms_image_is_own(section: PageSection) -> bool:
    return not (
        PageSection.objects.filter(
            key='seating-map',
            page__extra__venue_view=(section.page.extra or {}).get('venue_view'),
            background_image_url=section.background_image_url,
        )
        .exclude(pk=section.pk)
        .exists()
    )


def resolve_map(venue: Venue | None, section: PageSection | None) -> tuple[str, str]:
    """(url, source) of the map to show; source is cms_override / venue / cms / none."""
    cms_url = section.background_image_url if section else ''
    # Saving any edit marks a section preserved, so a placeholder still in the field must not
    # become the "admin's choice": the override only counts for a file no other venue page uses.
    cms_is_own = bool(cms_url) and _cms_image_is_own(section)
    if cms_is_own and is_cms_preserved(section.extra):
        return cms_url, 'cms_override'
    if venue and _venue_image_is_own(venue):
        return venue.image, 'venue'
    if cms_is_own:
        return cms_url, 'cms'
    return '', 'none'


def seat_categories_with_colors(venue: Venue | None) -> list[dict[str, Any]]:
    """``Venue.seat_categories`` (plus any category only its blocks name), each with the colour
    and block count of its blocks when it has some."""
    if not venue:
        return []
    colors: dict[int, Counter] = {}
    block_counts: Counter = Counter()
    names: dict[int, str] = {}
    for block in venue.blocks or []:
        if not isinstance(block, dict):
            continue
        try:
            category_id = int(block.get('category_id'))
        except (TypeError, ValueError):
            continue
        block_counts[category_id] += 1
        color = clean_color(block.get('block_color'))
        if color:
            colors.setdefault(category_id, Counter())[color] += 1
        name = str(block.get('category_name') or '').strip()
        if name:
            names.setdefault(category_id, name)

    rows: list[dict[str, Any]] = []
    seen: set[int] = set()
    for row in venue.seat_categories or []:
        if not isinstance(row, dict):
            continue
        try:
            category_id = int(row.get('category_id'))
        except (TypeError, ValueError):
            continue
        seen.add(category_id)
        rows.append({**row, 'category_id': category_id})
    for category_id in sorted(set(names) - seen):
        rows.append({'category_id': category_id, 'category_name': names[category_id]})

    for row in rows:
        if block_counts[row['category_id']]:
            row['block_count'] = block_counts[row['category_id']]
        if colors.get(row['category_id']):
            row['color'] = colors[row['category_id']].most_common(1)[0][0]
    return rows


def build_seat_map(venue: Venue | None, section: PageSection | None) -> dict[str, Any]:
    url, source = resolve_map(venue, section)
    blocks: list[dict[str, Any]] = []
    if url and venue:
        for block in venue.blocks or []:
            if not isinstance(block, dict):
                continue
            section_key = str(block.get('full_block_name') or '').strip().lower()
            color = clean_color(block.get('block_color'))
            try:
                category_id = int(block.get('category_id'))
            except (TypeError, ValueError):
                continue
            if section_key and color:
                blocks.append({'section': section_key, 'category_id': category_id, 'color': color})
    return {
        'svg_url': url,
        'source': source,
        'blocks': blocks,
        'categories': seat_categories_with_colors(venue),
    }
