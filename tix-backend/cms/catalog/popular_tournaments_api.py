"""Public API payload for curated popular tournaments / competitions."""

from __future__ import annotations

from typing import Any

from cms.catalog.popular_competitions import TAB_CONCERTS, TAB_SPORTS, TAB_TRENDING
from cms.catalog.popular_competitions_sync import HOMEPAGE_SLUG, homepage_popular_competitions_section
from cms.models import SitePage
from cms.section_tabs import section_tab_labels
from cms.services import serialize_section


def _finalize_competition_api_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from cms.catalog.card_fields import normalize_cms_card_item
    from cms.catalog.event_counts import enrich_cards_with_event_counts
    from cms.catalog.tournament_cards import enrich_tournament_card_list

    enriched = enrich_tournament_card_list(list(items))
    enriched = enrich_cards_with_event_counts(enriched, default_unit='match')
    return [normalize_cms_card_item(row) for row in enriched]


def build_popular_tournaments_payload(*, locale: str = 'en', include_hidden: bool = False) -> dict[str, Any]:
    """
    Same cards as homepage ``popular-competitions`` (merged with CMS overrides),
    exposed as a standalone resource for storefronts and micro-frontends.
    """
    section = homepage_popular_competitions_section()
    page = SitePage.objects.filter(slug=HOMEPAGE_SLUG, page_type=SitePage.TYPE_HOMEPAGE).first()
    if section is None or page is None:
        from cms.catalog.popular_competitions import build_curated_popular_competitions_items

        items = _finalize_competition_api_items(build_curated_popular_competitions_items({}))
        return {
            'tabs': [TAB_TRENDING, TAB_SPORTS, TAB_CONCERTS],
            'items': items,
            'items_by_tab': {},
            'section': None,
        }

    section_extra = dict(section.extra or {})
    tabs = section_tab_labels(section_extra) or [TAB_TRENDING, TAB_SPORTS, TAB_CONCERTS]
    serialized = serialize_section(
        section,
        include_hidden=include_hidden,
        locale=locale,
        page=page,
    )
    extra = serialized.get('extra') or {}
    items = _finalize_competition_api_items(serialized.get('items') or [])
    grouped = extra.get('items_by_tab') if isinstance(extra.get('items_by_tab'), dict) else {}
    if grouped:
        grouped = {tab: _finalize_competition_api_items(list(rows or [])) for tab, rows in grouped.items()}
    return {
        'tabs': tabs,
        'items': items,
        'items_by_tab': grouped,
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
