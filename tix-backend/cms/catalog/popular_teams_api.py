"""Public API payload for homepage / hub ``teams`` section (popular teams)."""

from __future__ import annotations

from typing import Any

from cms.catalog.curation import catalog_hidden_keys
from cms.catalog.popular_teams_sync import HOMEPAGE_SLUG, homepage_teams_section
from cms.models import SitePage
from cms.pages.catalogs.homepage import PUBLIC_EVENT_SCAN_CAP, TEAMS_LIMIT
from cms.services import serialize_section


def popular_teams_filter_summary(section_extra: dict[str, Any] | None) -> dict[str, Any]:
    """Human-readable catalog rules for admin / debugging (matches ``build_teams_section_items``)."""
    extra = dict(section_extra or {})
    try:
        limit = int(extra.get('limit') or TEAMS_LIMIT)
    except (TypeError, ValueError):
        limit = TEAMS_LIMIT
    limit = max(1, min(limit, 24))
    hidden = sorted(catalog_hidden_keys(extra))
    return {
        'limit': limit,
        'event_scan_cap': PUBLIC_EVENT_SCAN_CAP,
        'category_rule': 'Football / soccer upcoming fixtures only',
        'ordering': 'Teams ranked by how often they appear on those fixtures',
        'catalog_hidden': hidden,
        'catalog_hidden_count': len(hidden),
        'section_source': str(extra.get('source') or 'catalog'),
    }


def _finalize_team_api_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from cms.catalog.card_fields import normalize_cms_card_item
    from cms.catalog.team_cards import enrich_team_card_list

    enriched = enrich_team_card_list(list(items))
    return [normalize_cms_card_item(row) for row in enriched]


def build_popular_teams_payload(*, locale: str = 'en', include_hidden: bool = False) -> dict[str, Any]:
    """
    Same cards as homepage ``teams`` (catalog merged with CMS overrides),
    exposed as a standalone resource for storefronts and micro-frontends.
    """
    section = homepage_teams_section()
    page = SitePage.objects.filter(slug=HOMEPAGE_SLUG, page_type=SitePage.TYPE_HOMEPAGE).first()
    if section is None or page is None:
        from cms.pages.catalogs.homepage import build_teams_section_items

        section_extra = dict(section.extra or {}) if section else {}
        items = _finalize_team_api_items(build_teams_section_items(section_extra))
        return {
            'items': items,
            'section': None,
        }

    serialized = serialize_section(
        section,
        include_hidden=include_hidden,
        locale=locale,
        page=page,
    )
    extra = serialized.get('extra') or {}
    items = _finalize_team_api_items(serialized.get('items') or [])
    return {
        'items': items,
        'section': {
            'id': section.pk,
            'key': section.key,
            'heading': serialized.get('heading') or section.heading,
            'subheading': serialized.get('subheading') or section.subheading,
            'body': serialized.get('body') or section.body,
            'bg_image': serialized.get('bg_image') or '',
            'background_image_url': serialized.get('background_image_url') or '',
            'extra': extra,
        },
    }
