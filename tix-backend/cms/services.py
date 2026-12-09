from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from cms.catalog.popular_teams_sync import section_shares_homepage_teams

from cms.pages.catalogs.homepage import (
    build_homepage_catalog_section_items,
    finalize_homepage_catalog_items,
    section_uses_catalog,
)
from cms.pages.catalogs.category_hub import (
    attach_music_categories_accordion,
    attach_tournaments_accordion,
    section_uses_music_categories_accordion,
    section_uses_tournaments_accordion,
)
from cms.pages.catalogs.more_tickets import section_uses_more_tickets_catalog
from cms.pages.catalogs.entity_detail import entity_upcoming_events
from cms.pages.catalogs.entity import (
    build_entity_page_catalog_section_items,
    section_uses_directory_catalog,
    section_uses_entity_detail_catalog,
)
from cms.pages.catalogs.football import (
    build_category_hub_catalog_section_items,
    section_uses_football_catalog,
)
from cms.pages.catalogs.music import section_uses_music_catalog
from cms.pages.catalogs.sports import section_uses_sports_catalog
from cms.section_tabs import attach_section_items_by_tab
from cms.i18n import apply_catalog_node_translations, localize_page_payload, localize_section
from cms.locale import DEFAULT_LOCALE
from cms.public_cache import with_cms_request_memo
from cms.models import NavItem, NavMenu, PageSection, SectionItem, SitePage
from cms.catalog.navigation import (
    build_catalog_mega_children,
    effective_nav_extra,
    public_nav_href,
)

DEFAULT_SEARCH_ENDPOINT = '/api/search/'
DEFAULT_SEARCH_PLACEHOLDER = 'Search team, artist, event or city…'


def _ordered_section_items(section: PageSection, include_hidden: bool) -> list[SectionItem]:
    """Use prefetched section.items when present to avoid extra ORDER BY queries."""
    if section.pk is None:
        return []
    items = list(section.items.all())
    if not include_hidden:
        items = [row for row in items if row.is_visible]
    items.sort(key=lambda row: (row.sort_order, row.pk))
    return items


def serialize_site_search_config(
    hero_extra: dict | None = None,
    *,
    page_extra: dict | None = None,
) -> dict:
    """Global search bar wiring for homepage, topbar, and other layouts."""
    from api.services.search import MIN_QUERY_LENGTH

    merged: dict = {}
    if page_extra:
        merged.update(page_extra)
    if hero_extra:
        merged.update(hero_extra)
    endpoint = (merged.get('search_endpoint') or DEFAULT_SEARCH_ENDPOINT).strip()
    placeholder = (merged.get('search_placeholder') or DEFAULT_SEARCH_PLACEHOLDER).strip()
    return {
        'endpoint': endpoint,
        'placeholder': placeholder,
        'min_query_length': MIN_QUERY_LENGTH,
        'query_param': 'q',
    }


def _normalize_payload_storefront_hrefs(value):
    """Remove legacy football-hub prefixes from any href in a CMS payload."""
    from cms.pages.entity_storefront_href import normalize_storefront_href

    if isinstance(value, list):
        return [_normalize_payload_storefront_hrefs(child) for child in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, child in value.items():
        if key in ('href', 'storefront_href') and isinstance(child, str):
            result[key] = normalize_storefront_href(child)
        else:
            result[key] = _normalize_payload_storefront_hrefs(child)
    extra = result.get('extra') or {}
    if extra.get('entity_type') == 'performer' or extra.get('nav_role') == 'music_performer':
        from cms.catalog.navigation import music_performer_href
        from urllib.parse import urlsplit
        href = music_performer_href(result.get('href', ''), slug=result.get('slug', ''))
        if href and href != '/':
            result['href'] = href
            result['slug'] = urlsplit(href).path.rstrip('/').rsplit('/',1)[-1]
    return result


def _visible(qs, include_hidden: bool):
    return qs if include_hidden else qs.filter(is_visible=True)


def _mega_catalog_children(
    item: NavItem,
    include_hidden: bool = False,
    *,
    lite: bool = False,
) -> list[dict] | None:
    extra = effective_nav_extra(item)
    mega = extra.get('mega')
    if not mega or mega == 'column_mega':
        return None
    return build_catalog_mega_children(item, extra, include_hidden=include_hidden, lite=lite)


def serialize_nav_item(
    item: NavItem,
    children_map: dict[int, list[NavItem]],
    include_hidden: bool,
    *,
    locale: str = DEFAULT_LOCALE,
    admin_preview: bool = False,
) -> dict:
    extra = effective_nav_extra(item)
    # Footer links share slugs with header roots, but do not render header
    # mega menus. Preserve explicitly saved CMS children instead.
    catalog_children = None if item.menu_id and item.menu.page.page_type == SitePage.TYPE_FOOTER else _mega_catalog_children(
        item,
        include_hidden=include_hidden,
        # Editable trees must include every public node; only visual previews are reduced.
        lite=admin_preview and not include_hidden,
    )
    if catalog_children is not None:
        kids_payload = apply_catalog_node_translations(catalog_children, locale)
    else:
        kids = children_map.get(item.pk, [])
        if not include_hidden:
            kids = [child for child in kids if child.is_visible]
        kids_payload = [
            serialize_nav_item(
                child,
                children_map,
                include_hidden,
                locale=locale,
                admin_preview=admin_preview,
            )
            for child in kids
        ]
    node = {
        'id': item.pk,
        'label': item.label,
        'slug': item.slug,
        'href': public_nav_href(item, admin_preview=admin_preview),
        'description': item.description,
        'icon': item.icon,
        'badge': item.badge,
        'image_url': item.image_url,
        'open_in_new_tab': item.open_in_new_tab,
        'is_visible': item.is_visible,
        'sort_order': item.sort_order,
        'extra': extra,
        'children': kids_payload,
    }
    return node


def serialize_menu(
    menu: NavMenu,
    include_hidden: bool = False,
    *,
    locale: str = DEFAULT_LOCALE,
    admin_preview: bool = False,
) -> dict:
    items = sorted(
        (item for item in menu.items.all() if include_hidden or item.is_visible),
        key=lambda item: (item.sort_order, item.pk),
    )
    children_map: dict[int, list[NavItem]] = {}
    roots: list[NavItem] = []
    for item in items:
        if item.parent_id:
            children_map.setdefault(item.parent_id, []).append(item)
        else:
            roots.append(item)
    for kids in children_map.values():
        kids.sort(key=lambda row: (row.sort_order, row.pk))
    payload = {
        'id': menu.pk,
        'key': menu.key,
        'label': menu.label,
        'slug': menu.slug,
        'is_visible': menu.is_visible,
        'sort_order': menu.sort_order,
        'extra': menu.extra or {},
        'items': [
            serialize_nav_item(
                item,
                children_map,
                include_hidden,
                locale=locale,
                admin_preview=admin_preview,
            )
            for item in roots
        ],
    }

    from cms.catalog.catalog_entity_bg import enrich_catalog_backgrounds

    return _normalize_payload_storefront_hrefs(enrich_catalog_backgrounds(payload))


def _category_hub_section_uses_live_catalog(section: PageSection, page: SitePage) -> bool:
    return (
        section_uses_football_catalog(section, page)
        or section_uses_sports_catalog(section, page)
        or section_uses_music_catalog(section, page)
        or section_uses_more_tickets_catalog(section, page)
    )


def public_section_extra(section, page=None):
    """Public extras omit saved, inactive homepage hero alternatives."""
    extra = dict(section.extra or {})
    if page is not None and page.page_type == SitePage.TYPE_HOMEPAGE and section.key == 'hero':
        extra.pop('active_hero', None)
        variants = extra.pop('homepage_heroes', [])
        active = extra.pop('active_homepage_hero', None)
        if isinstance(variants, list) and active:
            chosen = next((h for h in variants if isinstance(h, dict) and h.get('id') == active and h.get('image_url')), None)
            if chosen:
                extra['active_hero'] = {key: chosen.get(key, '') for key in ('image_url', 'alt', 'href', 'heading', 'subheading', 'badges')}
    return extra


def serialize_section(
    section: PageSection,
    include_hidden: bool = False,
    *,
    locale: str = DEFAULT_LOCALE,
    page: SitePage | None = None,
    admin_preview: bool = False,
) -> dict:
    section_extra = public_section_extra(section, page)
    if section_extra.get('body_html'):
        from cms.rich_text import sanitize_rich_text

        section_extra['body_html'] = sanitize_rich_text(section_extra['body_html'])
    if isinstance(section_extra.get('blocks'), list):
        from cms.rich_text import sanitize_rich_text

        section_extra['blocks'] = [
            {**block, 'html': sanitize_rich_text(block['html'])}
            if isinstance(block, dict) and block.get('type') != 'table' and block.get('html') else block
            for block in section_extra['blocks']
        ]
    bg_url = (section.background_image_url or '').strip()
    if bg_url:
        if not section_extra.get('background_image'):
            section_extra['background_image'] = bg_url
        if not section_extra.get('bg_image'):
            section_extra['bg_image'] = bg_url
    catalog_items = None
    skip_hub_catalog_preview = False
    skip_homepage_catalog_preview = False
    if (
        admin_preview
        and page is not None
        and page.page_type == SitePage.TYPE_CATEGORY_HUB
        and (section.extra or {}).get('source') != 'cms'
    ):
        skip_hub_catalog_preview = (
            section_uses_tournaments_accordion(section, page)
            or section_uses_music_categories_accordion(section, page)
            or _category_hub_section_uses_live_catalog(section, page)
        )
    if page is not None and page.page_type == SitePage.TYPE_CATEGORY_HUB and not skip_hub_catalog_preview:
        catalog_items = build_category_hub_catalog_section_items(
            section.key,
            page,
            section,
            admin_preview=admin_preview,
        )
    elif page is not None and page.page_type in (SitePage.TYPE_DIRECTORY, SitePage.TYPE_ENTITY_DETAIL):
        from cms.pages.catalogs.tournament_entity import tournament_entity_catalog_admin_enabled

        skip_entity_catalog_preview = (
            admin_preview
            and page.page_type == SitePage.TYPE_ENTITY_DETAIL
            and not tournament_entity_catalog_admin_enabled(section, page)
        )
        if skip_entity_catalog_preview:
            catalog_items = []
        else:
            catalog_items = build_entity_page_catalog_section_items(section.key, page, section)
    if catalog_items is None and (
        page is None
        or page.page_type
        not in (SitePage.TYPE_CATEGORY_HUB, SitePage.TYPE_DIRECTORY, SitePage.TYPE_ENTITY_DETAIL)
    ):
        if not skip_homepage_catalog_preview:
            catalog_items = build_homepage_catalog_section_items(
                section.key,
                section_extra,
                admin_preview=admin_preview,
            )
    if skip_hub_catalog_preview or skip_homepage_catalog_preview:
        items_payload = []
    elif page is not None and page.page_type == SitePage.TYPE_CATEGORY_HUB and catalog_items is not None:
        merge_section = section
        if section.key == 'popular-competitions':
            from cms.catalog.popular_competitions_sync import homepage_popular_competitions_section

            canonical = homepage_popular_competitions_section()
            if canonical is not None:
                merge_section = canonical
        elif section_shares_homepage_teams(section):
            from cms.catalog.popular_teams_sync import homepage_teams_section

            canonical = homepage_teams_section()
            if canonical is not None:
                merge_section = canonical
        items_payload = finalize_homepage_catalog_items(
            catalog_items,
            merge_section,
            include_hidden=include_hidden,
        )
        if section.key == 'popular-competitions' and merge_section.pk != section.pk:
            from cms.catalog.popular_competitions_sync import filter_popular_competitions_items_for_section

            items_payload = filter_popular_competitions_items_for_section(items_payload, section_extra)
    elif catalog_items is not None:
        if not section_extra.get('source'):
            section_extra['source'] = 'catalog'
        merge_section = section
        from cms.pages.catalogs.sports_category import is_sports_category_page

        # A sports category page curates its own competitions (the category's tournaments plus
        # any manual cards), so it doesn't share the homepage section's cards.
        if section.key == 'popular-competitions' and not is_sports_category_page(page):
            from cms.catalog.popular_competitions_sync import (
                filter_popular_competitions_items_for_section,
                homepage_popular_competitions_section,
            )

            canonical = homepage_popular_competitions_section()
            if canonical is not None:
                merge_section = canonical
        elif section_shares_homepage_teams(section):
            from cms.catalog.popular_teams_sync import homepage_teams_section

            canonical = homepage_teams_section()
            if canonical is not None:
                merge_section = canonical
        items_payload = finalize_homepage_catalog_items(
            catalog_items,
            merge_section,
            include_hidden=include_hidden,
        )
        if section.key == 'popular-competitions' and merge_section.pk != section.pk:
            from cms.catalog.popular_competitions_sync import filter_popular_competitions_items_for_section

            items_payload = filter_popular_competitions_items_for_section(items_payload, section_extra)
    else:
        from cms.pages.entity_storefront_href import normalize_storefront_href

        items_payload = []
        for item in _ordered_section_items(section, include_hidden):
            item_extra = dict(item.extra or {})
            bg_image = (getattr(item, 'bg_image', None) or '').strip()
            if bg_image and not item_extra.get('bg_image'):
                item_extra['bg_image'] = bg_image
            if bg_image and not item_extra.get('background_image'):
                item_extra['background_image'] = bg_image
            items_payload.append(
                {
                    'id': item.pk,
                    'title': item.title,
                    'subtitle': item.subtitle,
                    'body': item.body,
                    'slug': item.slug,
                    'href': normalize_storefront_href(item.href),
                    'image_url': item.image_url,
                    'bg_image': bg_image,
                    'badge': item.badge,
                    'is_visible': item.is_visible,
                    'sort_order': item.sort_order,
                    'extra': item_extra,
                }
            )
    if page is not None and page.page_type == SitePage.TYPE_HOMEPAGE and (
        (section.extra or {}).get('template_key') or section.key
    ) == 'guides':
        from cms.blog_posts import homepage_blog_items
        items_payload = homepage_blog_items(locale=locale)
    if page is not None and (page.extra or {}).get('entity_kind') == 'tournament' and (
        (section.extra or {}).get('template_key') or section.key
    ) == 'related-competitions' and section_extra.get('source') != 'cms':
        # Catalog mode excludes stale seeded cards; manual mode retains admin items.
        items_payload = catalog_items or []
    payload = {
        'id': section.pk,
        'key': section.key,
        'heading': section.heading,
        'heading_tag': '',  # Resolved from the final section metadata below.
        'subheading': section.subheading,
        'subheading_tag': '',
        'body': section.body,
        'cta_label': section.cta_label,
        'cta_href': section.cta_href,
        'background_image_url': section.background_image_url,
        'is_visible': section.is_visible,
        'sort_order': section.sort_order,
        'extra': section_extra,
        'items': items_payload,
    }
    if page is not None:
        from cms.pages.kinds import ENTITY_TEAM, ENTITY_TOURNAMENT
        from cms.pages.catalogs.team_entity import apply_team_entity_section_content
        from cms.pages.catalogs.tournament_entity import apply_tournament_entity_section_content

        if (page.extra or {}).get('entity_kind') == ENTITY_TEAM:
            payload = apply_team_entity_section_content(payload, section, page, admin_preview=admin_preview)
            if ((section.extra or {}).get('template_key') or section.key) == 'hero':
                from cms.pages.catalogs.tournament_banner import build_tournament_banner
                payload['extra'] = {**(payload.get('extra') or {}), 'banner': build_tournament_banner(page, section, locale=locale)}
        elif (page.extra or {}).get('entity_kind') == ENTITY_TOURNAMENT:
            payload = apply_tournament_entity_section_content(payload, section, page, admin_preview=admin_preview)
            from cms.pages.catalogs.tournament_entity import tournament_section_template_key

            if tournament_section_template_key(section) == 'hero':
                from cms.pages.catalogs.tournament_banner import build_tournament_banner
                from cms.pages.catalogs.tournament_entity import build_tournament_fixture_sidebar

                payload['extra'] = {
                    **(payload.get('extra') or {}),
                    'banner': build_tournament_banner(page, section, locale=locale),
                    'fixture_sidebar': build_tournament_fixture_sidebar(page, section.extra or {}),
                }
        elif not admin_preview:
            from cms.pages.catalogs.sports_category import apply_sports_category_section_content

            payload = apply_sports_category_section_content(payload, section, page)
    if page is not None and page.page_type in (SitePage.TYPE_CATEGORY_HUB, SitePage.TYPE_DIRECTORY):
        if section_uses_music_categories_accordion(section, page):
            if skip_hub_catalog_preview:
                payload = dict(payload)
                payload['items'] = []
                payload['children'] = []
            else:
                payload = attach_music_categories_accordion(
                    payload,
                    page,
                    section,
                    lite=admin_preview,
                )
        elif section_uses_tournaments_accordion(section, page):
            if skip_hub_catalog_preview:
                payload = dict(payload)
                payload['items'] = []
                payload['children'] = []
            else:
                payload = attach_tournaments_accordion(
                    payload,
                    page,
                    section,
                    lite=admin_preview,
                )
    if (
        page is not None
        and page.page_type == SitePage.TYPE_CATEGORY_HUB
        and section.key == 'why-us'
        and not admin_preview
    ):
        nav_slug = (page.extra or {}).get('catalog_nav_slug')
        if nav_slug == 'sports-tickets':
            from cms.pages.catalogs.category_hub import resolve_category_hub_catalog_extra
            from cms.pages.catalogs.sports import build_sports_stats_items

            merged = resolve_category_hub_catalog_extra(page, section)
            stats_items = build_sports_stats_items(dict(section.extra or {}), merged)
            why_extra = dict(payload.get('extra') or {})
            why_extra['stats'] = stats_items
            why_extra.setdefault('layout', 'benefits_with_stats')
            payload['extra'] = why_extra
        elif nav_slug == 'more-tickets':
            from cms.pages.catalogs.category_hub import resolve_category_hub_catalog_extra
            from cms.pages.catalogs.more_tickets import build_more_why_us_stats_items

            merged = resolve_category_hub_catalog_extra(page, section)
            stats_items = build_more_why_us_stats_items(dict(section.extra or {}), merged)
            why_extra = dict(payload.get('extra') or {})
            why_extra['stats'] = stats_items
            why_extra.setdefault('layout', 'benefits_with_stats')
            payload['extra'] = why_extra
    from cms.catalog.card_fields import normalize_section_card_payload
    from cms.catalog.event_cards import enrich_section_event_cards
    from cms.catalog.section_backgrounds import finalize_section_background
    from cms.catalog.team_cards import enrich_section_team_cards
    from cms.catalog.tournament_cards import enrich_section_tournament_cards

    from cms.seo import section_metadata
    payload['seo'] = section_metadata(payload)
    payload['heading_tag'] = payload['seo']['heading_tag']
    payload['subheading_tag'] = payload['seo']['subheading_tag']
    from cms.catalog.icons import catalog_icon
    for item in payload.get('items', []):
        extra = item.get('extra') or {}
        kind = extra.get('entity_type') or extra.get('entity_kind')
        if kind:
            item['icon'] = extra.get('icon') or item.get('icon') or catalog_icon(kind, item.get('title', ''))
    payload = attach_section_items_by_tab(payload)
    enrich_cards = not admin_preview
    if admin_preview and page is not None:
        from cms.pages.catalogs.tournament_entity import tournament_entity_catalog_admin_enabled

        enrich_cards = enrich_cards or tournament_entity_catalog_admin_enabled(section, page)
    if enrich_cards:
        payload = enrich_section_event_cards(payload)
        payload = enrich_section_tournament_cards(payload)
        payload = enrich_section_team_cards(payload)
    if page is not None:
        payload = finalize_section_background(payload, section, page)
    elif not (payload.get('bg_image') or '').strip():
        from cms.catalog.card_fields import apply_payload_background_fields

        payload = apply_payload_background_fields(payload)
    from cms.catalog.catalog_entity_bg import enrich_catalog_backgrounds
    if page is not None:
        from cms.dynamic_pricing import apply_pricing, has_saved_table
        payload = apply_pricing(payload, page, saved_table=has_saved_table(payload))

    return _normalize_payload_storefront_hrefs(
        enrich_catalog_backgrounds(normalize_section_card_payload(payload))
    )


# Entity pages the storefront renders with its music/city template (MusicCmsCategory). That
# template takes every card and filter label from `extra.labels`, and a missing key renders blank
# (e.g. a ticket button with no "Request Ticket" text), so these pages get the standard labels
# underneath whatever the CMS stores.
UI_LABEL_ENTITY_KINDS = frozenset({'artist', 'music_show_category', 'city', 'country'})


@lru_cache(maxsize=1)
def default_ui_labels() -> dict[str, str]:
    path = Path(__file__).resolve().parent / 'content' / 'music_ui_labels.json'
    return json.loads(path.read_text(encoding='utf-8'))


def _with_default_ui_labels(page: SitePage, extra: dict) -> dict:
    if page.page_type != SitePage.TYPE_ENTITY_DETAIL or extra.get('entity_kind') not in UI_LABEL_ENTITY_KINDS:
        return extra
    stored = extra.get('labels') if isinstance(extra.get('labels'), dict) else {}
    defaults = dict(default_ui_labels())
    if extra.get('entity_kind') in ('city', 'country'):
        defaults.update(events_count='{count} events listed', events_count_filtered='{count} of {total} events listed')
    return {**extra, 'labels': {**defaults, **stored}}


@with_cms_request_memo
def serialize_page(
    page: SitePage,
    include_hidden: bool = False,
    *,
    locale: str = DEFAULT_LOCALE,
    admin_preview: bool = False,
    review_locale: bool = False,
    preview_section_keys: frozenset[str] | None = None,
) -> dict:
    payload = {
        'id': page.pk,
        'slug': page.slug,
        'title': page.title,
        'page_type': page.page_type,
        'is_published': page.is_published,
        'seo': {
            'title': page.seo_title or page.title,
            'description': page.seo_description,
            'image_url': page.seo_image_url,
        },
        'extra': _with_default_ui_labels(page, page.extra or {}),
    }
    from cms.storefront_design import page_design
    payload['extra']['storefront_design'] = page_design(page)
    if page.page_type in (SitePage.TYPE_TOPBAR, SitePage.TYPE_FOOTER):
        menus = sorted(
            (menu for menu in page.menus.all() if include_hidden or menu.is_visible),
            key=lambda menu: (menu.sort_order, menu.pk),
        )
        payload['menus'] = [
            serialize_menu(menu, include_hidden, locale=locale, admin_preview=admin_preview)
            for menu in menus
        ]
        from cms.catalog.navigation import _menu_only
        if page.page_type == SitePage.TYPE_TOPBAR and not _menu_only.get():
            from cms.catalog.catalog_entity_bg import enrich_nav_catalog_tree

            for menu in payload.get('menus', []):
                items = menu.get('items')
                if isinstance(items, list) and items:
                    menu['items'] = enrich_nav_catalog_tree(items)
    if page.page_type == SitePage.TYPE_TOPBAR:
        payload['search'] = serialize_site_search_config(page_extra=page.extra or {})
        # Publish appearance only; never expose private page content through navigation.
        from cms.storefront_design import page_design
        designs = {}
        for themed in SitePage.objects.filter(is_published=True).only('slug', 'extra', 'page_type'):
            extra = themed.extra or {}
            design = page_design(themed)
            if isinstance(design, dict) and design:
                path = str(extra.get('storefront_href') or '/' + themed.slug)
                designs[path] = design
                if themed.slug == 'more-tickets':
                    designs['/more'] = design
        payload['extra']['storefront_designs'] = designs

    section_page_types = (
        SitePage.TYPE_CONTENT,
        SitePage.TYPE_HOMEPAGE,
        SitePage.TYPE_FOOTER,
        SitePage.TYPE_AUTH,
        SitePage.TYPE_REQUEST_TICKET,
        SitePage.TYPE_CATEGORY_HUB,
        SitePage.TYPE_DIRECTORY,
        SitePage.TYPE_ENTITY_DETAIL,
    )
    section_list: list[PageSection] = []
    directory_cache_token = None
    tournament_defer_token = None
    if page.page_type in section_page_types or (admin_preview and page.page_type == SitePage.TYPE_SECTION_LIBRARY):
        from cms.public_cache import defer_directory_grid, directory_entities_context

        if page.page_type == SitePage.TYPE_DIRECTORY:
            tournament_defer_token = defer_directory_grid().set(True)
            directory_cache_token = directory_entities_context().set({})
        tournament_schema = (
            page.page_type == SitePage.TYPE_ENTITY_DETAIL
            and (page.extra or {}).get('entity_kind') == 'tournament'
        )
        if tournament_schema:
            # Keep tournament keys consistent while honoring saved positions and visibility.
            from cms.pages.catalogs.tournament_entity import (
                TOURNAMENT_CATALOG_SECTION_KEYS,
                TOURNAMENT_ENTITY_SECTION_KEYS,
            )

            existing = {
                (section.extra or {}).get('template_key') or section.key: section
                for section in page.sections.all().prefetch_related('items')
            }
            section_list = []
            missing_section_keys = set()
            for index, key in enumerate(TOURNAMENT_ENTITY_SECTION_KEYS):
                section = existing.get(key)
                if section is None:
                    if (page.extra or {}).get('storefront_template') == 'tournament-v1':
                        continue
                    missing_section_keys.add(key)
                    section = PageSection(
                        id=0,
                        page=page,
                        key=key,
                        sort_order=(index + 1) * 10,
                        is_visible=key in ('popular-competitions', 'related-competitions', 'reviews', 'why-us'),
                        extra={
                            'template_key': key,
                            'source': 'catalog' if key in TOURNAMENT_CATALOG_SECTION_KEYS else 'cms',
                        },
                    )
                    section._prefetched_objects_cache = {'items': []}
                section_list.append(section)
            section_list.extend(section for key, section in existing.items() if key not in TOURNAMENT_ENTITY_SECTION_KEYS)
            section_list.sort(key=lambda section: (section.sort_order, section.pk or 0))
        else:
            sections = _visible(page.sections.all(), include_hidden).prefetch_related('items')
            section_list = list(sections.order_by('sort_order', 'id'))
        if page.page_type == SitePage.TYPE_ENTITY_DETAIL and (page.extra or {}).get('entity_kind') == 'tournament':
            section_list = [section for section in section_list if str((section.extra or {}).get('template_key') or section.key) != 'reviews']
        if page.page_type == SitePage.TYPE_ENTITY_DETAIL and (page.extra or {}).get('entity_kind') == 'team':
            section_list = [section for section in section_list if section.key != 'source-reviews' and (section.extra or {}).get('template_key') != 'source-reviews']
        # These competition grids are no longer part of tournament storefront pages.
        if tournament_schema and not admin_preview:
            section_list = [
                section for section in section_list
                if str((section.extra or {}).get('template_key') or section.key) not in {'related-competitions', 'popular-competitions'}
            ]
        if not include_hidden:
            section_list = [section for section in section_list if section.is_visible]
        if page.page_type == SitePage.TYPE_HOMEPAGE:
            from cms.homepage_layout import ordered_sections
            section_list = ordered_sections(page, section_list)
            payload['extra']['storefront_section_order'] = [section.key for section in section_list]
        # Focused admin editors must not build unrelated catalogue previews.
        # Public serialization always retains the complete page.
        if admin_preview and page.page_type == SitePage.TYPE_HOMEPAGE and preview_section_keys is not None:
            section_list = [section for section in section_list if section.key in preview_section_keys]
        payload['sections'] = [
            serialize_section(
                section,
                include_hidden,
                locale=locale,
                page=page,
                admin_preview=admin_preview,
            )
            for section in section_list
        ]
        if page.page_type == SitePage.TYPE_ENTITY_DETAIL and (page.extra or {}).get('entity_kind') == 'tournament':
            for section_payload in payload['sections']:
                if section_payload['key'] in missing_section_keys:
                    section_payload['id'] = None
    if page.page_type == SitePage.TYPE_DIRECTORY:
        payload['entities'] = []
        hero = next(
            (
                section
                for section in section_list
                if section.key == 'hero' and (include_hidden or section.is_visible)
            ),
            None,
        )
        hero_extra = (hero.extra or {}) if hero else {}
        payload['search'] = serialize_site_search_config(
            hero_extra=hero_extra,
            page_extra=page.extra or {},
        )
        breadcrumbs = (page.extra or {}).get('breadcrumbs')
        if isinstance(breadcrumbs, list):
            payload['breadcrumbs'] = breadcrumbs
        if directory_cache_token is not None:
            directory_entities_context().reset(directory_cache_token)
            directory_cache_token = None
        if tournament_defer_token is not None:
            from cms.public_cache import defer_directory_grid

            defer_directory_grid().reset(tournament_defer_token)
            tournament_defer_token = None
    if page.page_type == SitePage.TYPE_ENTITY_DETAIL:
        from cms.pages.event_serialize import serialize_event_for_cms
        from cms.pages.kinds import ENTITY_EVENT, ENTITY_TOURNAMENT
        from cms.pages.event_slug import resolve_event
        from cms.pages.tournament_serialize import serialize_tournament_for_cms
        from cms.pages.tournament_slug import resolve_tournament

        extra = page.extra or {}
        entity_kind = extra.get('entity_kind') or ''
        try:
            events_limit = int(extra.get('fixtures_limit') or 24)
        except (TypeError, ValueError):
            events_limit = 24
        from cms.catalog.event_cards import enrich_event_card_list

        fixture_keys = {'upcoming-fixtures', 'upcoming-events'}
        deleted_keys = set(extra.get('deleted_section_keys') or [])
        fixture_sections = page.sections.filter(key__in=fixture_keys)
        hidden_events = not include_hidden and (
            (fixture_sections.exists() and not fixture_sections.filter(is_visible=True).exists())
            or (bool(deleted_keys & fixture_keys) and not fixture_sections.exists())
        )
        events = [] if hidden_events else entity_upcoming_events(page, limit=events_limit)
        payload['events'] = enrich_event_card_list(events)
        entity_row = {
            'kind': entity_kind,
            'catalog_id': extra.get('catalog_id') or extra.get('entity_id') or '',
            'title': extra.get('title') or page.title,
            'slug': page.slug,
            'image_url': extra.get('image_url') or '',
            'subtitle': extra.get('subtitle') or '',
            'event_count': len(events),
            'bg_image': '',
        }
        from cms.catalog.catalog_entity_bg import resolve_entity_bg_image
        entity_row['bg_image'] = resolve_entity_bg_image(entity_kind, str(entity_row['catalog_id']), label=str(entity_row['title']))
        payload['entity'] = entity_row
        if entity_kind == ENTITY_EVENT:
            event = resolve_event(str(extra.get('catalog_id') or extra.get('event_id') or page.slug))
            if event is not None:
                payload['event'] = serialize_event_for_cms(
                    event,
                    locale=locale,
                    slug=extra.get('storefront_slug') or page.slug,
                )
                payload['entity']['event_id'] = event.event_id
                from cms.catalog.event_cards import event_bg_image

                payload['entity']['bg_image'] = event_bg_image(event)
            else:
                href = extra.get('storefront_href') or f'/{page.slug}'
                payload['event'] = {
                    'event_id': str(extra.get('catalog_id') or extra.get('event_id') or ''),
                    'match_name': extra.get('title') or page.title,
                    'href': href,
                    'slug': extra.get('storefront_slug') or page.slug,
                    'tournament_name': extra.get('tournament_name') or extra.get('subtitle') or '',
                    'team_name_a': extra.get('team_name_a') or '',
                    'team_name_b': extra.get('team_name_b') or '',
                    'match_date': extra.get('match_date') or '',
                    'match_time': extra.get('match_time') or '',
                    'stadium_name': extra.get('stadium_name') or '',
                    'city_name': extra.get('city_name') or '',
                    'price_with_symbol': '',
                }
        elif entity_kind == ENTITY_TOURNAMENT:
            tournament = resolve_tournament(str(extra.get('catalog_id') or extra.get('entity_id') or page.slug))
            if tournament is not None:
                payload['tournament'] = serialize_tournament_for_cms(
                    tournament,
                    locale=locale,
                    slug=extra.get('storefront_slug') or page.slug,
                )
                payload['entity']['tournament_id'] = tournament.tournament_id
                from cms.catalog.tournament_cards import tournament_bg_image

                payload['entity']['bg_image'] = tournament_bg_image(tournament)
        from cms.pages.kinds import ENTITY_TEAM as _ENTITY_TEAM, ENTITY_TOURNAMENT as _ENTITY_TOURNAMENT
        from cms.pages.catalogs.team_entity import build_team_breadcrumbs
        from cms.pages.catalogs.tournament_entity import build_tournament_breadcrumbs

        if entity_kind == _ENTITY_TEAM:
            payload['breadcrumbs'] = build_team_breadcrumbs(page)
            from cms.catalog.team_cards import team_bg_image

            team_id = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
            team_name = str(extra.get('title') or page.title or '').strip()
            if team_id or team_name:
                payload['entity']['bg_image'] = team_bg_image(team_id, team_name)
        elif entity_kind == _ENTITY_TOURNAMENT:
            payload['breadcrumbs'] = build_tournament_breadcrumbs(page)
        elif entity_kind == ENTITY_EVENT and payload.get('event'):
            from cms.pages.catalogs.event_fixture import (
                apply_shared_reviews,
                build_event_breadcrumbs,
                fixture_teams,
                page_event,
            )

            fixture_event = page_event(page)
            if fixture_event is not None:
                payload['breadcrumbs'] = build_event_breadcrumbs(fixture_event)
                payload['fixture_teams'] = fixture_teams(fixture_event)
                apply_shared_reviews(payload, page, fixture_event)
                if locale == "en":
                    from cms.pages.catalogs.event_fixture import align_fixture_introduction
                    align_fixture_introduction(payload, fixture_event)
        else:
            breadcrumbs = extra.get('breadcrumbs')
            if isinstance(breadcrumbs, list):
                payload['breadcrumbs'] = breadcrumbs
        # An admin's own trail (Dashboard > Breadcrumbs) replaces the automatic one for this page.
        from cms.pages.manual_breadcrumbs import manual_breadcrumbs
        manual = manual_breadcrumbs(page, locale)
        if manual:
            payload['breadcrumbs'] = manual
        hero = (
            page.sections.filter(key='hero', is_visible=True).first()
            if not include_hidden
            else page.sections.filter(key='hero').first()
        )
        hero_extra = (hero.extra or {}) if hero else {}
        payload['search'] = serialize_site_search_config(
            hero_extra=hero_extra,
            page_extra=page.extra or {},
        )
    if page.page_type == SitePage.TYPE_CATEGORY_HUB:
        hero = (
            page.sections.filter(key='hero', is_visible=True).first()
            if not include_hidden
            else page.sections.filter(key='hero').first()
        )
        hero_extra = (hero.extra or {}) if hero else {}
        payload['search'] = serialize_site_search_config(
            hero_extra=hero_extra,
            page_extra=page.extra or {},
        )
        breadcrumbs = (page.extra or {}).get('breadcrumbs')
        if isinstance(breadcrumbs, list):
            payload['breadcrumbs'] = breadcrumbs
    if page.page_type == SitePage.TYPE_HOMEPAGE:
        if not admin_preview:
            payload['auth_modals'] = serialize_auth_modals(include_hidden=include_hidden, locale=locale)
        hero = (
            page.sections.filter(key='hero', is_visible=True).first()
            if not include_hidden
            else page.sections.filter(key='hero').first()
        )
        hero_extra = (hero.extra or {}) if hero else {}
        payload['search'] = serialize_site_search_config(
            hero_extra=hero_extra,
            page_extra=page.extra or {},
        )
    if not admin_preview:
        payload = localize_page_payload(payload, locale, review_locale=review_locale)
    if (page.extra or {}).get('entity_kind') == 'artist':
        from cms.pages.performer_pages import artist_breadcrumbs
        payload['breadcrumbs'] = artist_breadcrumbs(page, payload.get('breadcrumbs', []), locale)
    from cms.hero_presentation import attach_hero_presentation
    payload = attach_hero_presentation(page, payload, locale)
    from cms.editions import page_edition, edition_payload
    edition = page_edition(page)
    if edition: payload['edition'] = edition_payload(edition, locale)
    if (page.extra or {}).get('trust'):
        from cms.trust_content import page_trust
        payload['trust'] = page_trust(page, locale)
    from cms.team_editorial_layout import attach_team_editorial_layout
    payload = attach_team_editorial_layout(payload)
    payload = _normalize_payload_storefront_hrefs(payload)
    if not admin_preview:
        from cms.storefront_links import resolve_fixture_links
        payload = resolve_fixture_links(payload)
    from cms.seo_routes import PUBLIC_TYPES
    if page.page_type in PUBLIC_TYPES:
        from cms.seo import attach_page_seo

        payload = attach_page_seo(page, payload)
    from cms.content_dates import page_inventory_date, content_date
    inventory_date = page_inventory_date(page)
    if inventory_date:
        modified = max(filter(None, [inventory_date, content_date('cms.sitepage', page.pk)]))
        payload['prices_updated_at'] = inventory_date.isoformat()
        payload['date_modified'] = modified.isoformat()
    if page.page_type in ('topbar', 'footer', 'content'):
        from cms.seo import page_config
        identity = page_config(page)
        payload.setdefault('extra', {})['company_identity'] = {key: identity.get(key) for key in ('legal_name', 'company_number', 'company_address', 'company_phone', 'company_email', 'company_hours') if identity.get(key)}
    return payload


def serialize_auth_modals(include_hidden: bool = False, *, locale: str = DEFAULT_LOCALE) -> dict[str, dict]:
    page = get_page_by_type(SitePage.TYPE_AUTH)
    if page is None:
        return {}
    if not include_hidden and not page.is_published:
        return {}
    sections = _visible(page.sections.all(), include_hidden).prefetch_related('items').order_by(
        'sort_order', 'id'
    )
    return {
        section.key: serialize_section(section, include_hidden, locale=locale, page=page)
        for section in sections
    }


def get_published_page(slug: str) -> SitePage | None:
    from cms.pages.teams_directory import resolve_directory_page_slug

    resolved = resolve_directory_page_slug(slug)
    return (
        SitePage.objects.filter(slug=resolved, is_published=True)
        .prefetch_related('menus__items', 'sections__items')
        .first()
    )


def _category_hub_queryset(slug: str):
    return SitePage.objects.filter(
        slug=slug,
        page_type=SitePage.TYPE_CATEGORY_HUB,
        is_published=True,
    ).prefetch_related('menus__items', 'sections__items')


def _seed_category_hub_if_missing(slug: str) -> None:
    from cms.content.more_tickets import seed_more_tickets_page
    from cms.content.music_show_tickets import seed_music_show_tickets_page
    from cms.content.sports_tickets import seed_sports_tickets_page

    seeders = {
        'sports-tickets': seed_sports_tickets_page,
        'music-show-tickets': seed_music_show_tickets_page,
        'more-tickets': seed_more_tickets_page,
    }
    seed = seeders.get(slug)
    if seed is not None:
        seed()


def get_or_ensure_published_category_hub(slug: str) -> SitePage | None:
    """Return a published category hub; reclaim reserved slugs and seed known hubs if missing."""
    from cms.hub_slugs import CATEGORY_HUB_SLUGS, reclaim_slug_for_hub

    if slug in CATEGORY_HUB_SLUGS:
        reclaim_slug_for_hub(slug)

    page = _category_hub_queryset(slug).first()
    if page is not None:
        return page

    if slug in CATEGORY_HUB_SLUGS:
        _seed_category_hub_if_missing(slug)
        return _category_hub_queryset(slug).first()
    return None


def primary_navigation_items(page_payload: dict) -> list[dict]:
    for menu in page_payload.get('menus', []):
        if menu.get('key') == 'primary':
            return menu.get('items', [])
    return []


def get_page_by_type(page_type: str) -> SitePage | None:
    from cms.core_pages import SINGLETON_PAGE_TYPES, canonical_singleton_page

    if page_type in SINGLETON_PAGE_TYPES:
        page = canonical_singleton_page(page_type)
        if page is None:
            return None
        return (
            SitePage.objects.filter(pk=page.pk)
            .prefetch_related('menus__items', 'sections__items')
            .first()
        )
    return (
        SitePage.objects.filter(page_type=page_type)
        .prefetch_related('menus__items', 'sections__items')
        .first()
    )
