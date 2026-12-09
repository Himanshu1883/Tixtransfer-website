"""Create and resolve sports category pages (/<slug>, e.g. /basketball-tickets).

A new category page starts as a copy of the /sports-tickets hub's editorial sections (reviews,
pricing, ticket types, delivery, how to buy, tips, FAQs, why us …) with the sport's name in the
headings, plus its own hero and catalog sections. Editors then change anything in the CMS, and
``seed_sports_category_pages --import-storefront`` replaces the copy with the live site's.
Existing sections are never overwritten here.
"""

from __future__ import annotations

from typing import Any

from django.db import transaction
from cms.public_cache import batch_public_cache_invalidation
from django.db.models import Q

from api.models import Category
from cms.hub_slugs import disambiguate_entity_slug
from cms.models import PageSection, SectionItem, SitePage
from cms.pages.catalogs.sports_category import is_sports_category_page
from cms.pages.kinds import ENTITY_SPORTS_CATEGORY

SPORTS_HUB_SLUG = 'sports-tickets'
SPORTS_ROOT_NAME = 'Sports'

# Sports children that have their own page elsewhere (football has the /football-tickets hub).
EXCLUDED_CATEGORY_SLUGS = frozenset({'football'})

# Storefront slug → the category slugs it covers, where the default `<slug>-tickets` doesn't fit.
# F1 is f1-tickets: "formula-1" must not appear in storefront URLs (see cms.slugs).
PAGE_SLUG_CATEGORY_ALIASES: dict[str, list[str]] = {
    'f1-tickets': ['f1', 'formula-1'],
}

# The category page's sections in order: OWN_SECTION_KEYS are built per category, the rest are
# copied from the hub section of the same key.
CATEGORY_SECTION_ORDER: list[str] = [
    'hero',
    'upcoming-fixtures',
    'popular-competitions',
    'stats',
    'major-tournaments',
    'reviews',
    'no-membership',
    'ticket-prices',
    'ticket-types',
    'delivery-entry',
    'how-to-buy',
    'buying-tips',
    'international-fans',
    'trust-banner',
    'faqs',
    'related-pages',
    'why-us',
]

# Built per category rather than copied from the hub.
OWN_SECTION_KEYS = frozenset({'hero', 'upcoming-fixtures', 'popular-competitions', 'stats', 'major-tournaments'})


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------


def sports_root() -> Category | None:
    return Category.objects.filter(parent__isnull=True, name__iexact=SPORTS_ROOT_NAME).first()


def sports_categories() -> list[Category]:
    """Direct children of Sports that get a category page."""
    root = sports_root()
    if root is None:
        return []
    return [
        category
        for category in root.children.order_by('name')
        if (category.slug or '').strip() and category.slug not in EXCLUDED_CATEGORY_SLUGS
    ]


def page_slug_for_category(category: Category) -> str:
    for page_slug, category_slugs in PAGE_SLUG_CATEGORY_ALIASES.items():
        if category.slug in category_slugs:
            return page_slug
    return f'{category.slug}-tickets'


def categories_for_page_slug(page_slug: str) -> list[Category]:
    """The Sports categories a storefront slug covers (`basketball-tickets` → Basketball)."""
    slug = (page_slug or '').strip().lower()
    stem = slug[: -len('-tickets')] if slug.endswith('-tickets') else slug
    category_slugs = PAGE_SLUG_CATEGORY_ALIASES.get(f'{stem}-tickets') or [stem]
    if any(category_slug in EXCLUDED_CATEGORY_SLUGS for category_slug in category_slugs):
        return []
    root = sports_root()
    if root is None:
        return []
    by_slug = {category.slug: category for category in root.children.filter(slug__in=category_slugs)}
    return [by_slug[category_slug] for category_slug in category_slugs if category_slug in by_slug]


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------


def _breadcrumbs(name: str, page_slug: str) -> list[dict[str, str]]:
    return [
        {'label': 'Home', 'href': '/'},
        {'label': 'Sports', 'href': f'/{SPORTS_HUB_SLUG}'},
        {'label': name, 'href': f'/{page_slug}'},
    ]


def _sport_words(text: str, name: str) -> str:
    """Hub heading → category heading: "Sports Ticket Types" → "Basketball Ticket Types"."""
    text = (text or '').replace('Football Fans', 'Fans')
    return text.replace('Sports', name).replace('sports', name.lower())


def reclaim_category_slug(page_slug: str) -> None:
    """Move a non-category page (e.g. an artist page for a performer named "Basketball") off the
    slug a category page needs. Reversible: the old slug is kept in ``extra.slug_reclaimed_from``."""
    conflict = SitePage.objects.filter(slug=page_slug).first()
    if conflict is None or is_sports_category_page(conflict):
        return
    extra = dict(conflict.extra or {})
    catalog_id = str(extra.get('catalog_id') or extra.get('entity_id') or conflict.pk)
    new_slug = disambiguate_entity_slug(page_slug, catalog_id)
    while SitePage.objects.filter(slug=new_slug).exclude(pk=conflict.pk).exists():
        new_slug = f'{new_slug[:72]}-{conflict.pk}'[:80]
    extra['slug_reclaimed_from'] = page_slug
    breadcrumbs = extra.get('breadcrumbs')
    if isinstance(breadcrumbs, list):
        extra['breadcrumbs'] = [
            {**crumb, 'href': f'/{new_slug}'} if isinstance(crumb, dict) and crumb.get('href') == f'/{page_slug}' else crumb
            for crumb in breadcrumbs
        ]
    conflict.slug = new_slug
    conflict.extra = extra
    conflict.save(update_fields=['slug', 'extra', 'updated_at'])


def _copy_hub_section(page: SitePage, hub_section: PageSection, sort_order: int, name: str) -> PageSection:
    extra = {key: value for key, value in (hub_section.extra or {}).items() if key not in ('cms_preserved', 'stats')}
    extra['copied_from'] = SPORTS_HUB_SLUG
    section = PageSection.objects.create(
        page=page,
        key=hub_section.key,
        heading=_sport_words(hub_section.heading, name),
        subheading=_sport_words(hub_section.subheading, name),
        body=hub_section.body,
        cta_label=hub_section.cta_label,
        cta_href=hub_section.cta_href,
        background_image_url=hub_section.background_image_url,
        is_visible=hub_section.is_visible,
        sort_order=sort_order,
        extra=extra,
    )
    SectionItem.objects.bulk_create(
        [
            SectionItem(
                section=section,
                title=item.title,
                subtitle=item.subtitle,
                body=item.body,
                slug=item.slug,
                href=item.href,
                image_url=item.image_url,
                bg_image=item.bg_image,
                badge=item.badge,
                is_visible=item.is_visible,
                sort_order=item.sort_order,
                extra={key: value for key, value in (item.extra or {}).items() if key != 'cms_preserved'},
            )
            for item in hub_section.items.order_by('sort_order', 'pk')
        ]
    )
    return section


def _own_section(
    page: SitePage,
    key: str,
    sort_order: int,
    name: str,
    image_url: str,
    hub_sections: dict[str, PageSection],
) -> PageSection:
    hub_events = hub_sections.get('upcoming-fixtures')
    sidecard = {
        **dict(((hub_events.extra or {}) if hub_events else {}).get('sidecard') or {}),
        'heading': f'{name} Tickets',
        'subheading': '',
        'background_image_url': image_url,
    }
    defaults: dict[str, dict[str, Any]] = {
        'hero': {
            'heading': f'{name} Tickets',
            'background_image_url': image_url,
            'extra': {'heading_tag': 'h1'},
        },
        'upcoming-fixtures': {
            'heading': f'{name} events',
            'subheading': 'Upcoming events',
            # 24 = the most the section editor's "Max catalog items" field accepts.
            'extra': {'source': 'catalog', 'layout': 'events_with_sidecard', 'limit': 24, 'sidecard': sidecard},
        },
        'popular-competitions': {
            'heading': 'Popular Competitions',
            'subheading': 'The Biggest Stages',
            'extra': {'source': 'catalog', 'tabs': [name], 'limit': 12},
        },
        'stats': {'extra': {'source': 'catalog', 'layout': 'stat_row'}},
        'major-tournaments': {
            'heading': f'{name} events & fixtures',
            'subheading': f'Browse {name}',
            'body': f'Jump straight into verified listings for the biggest {name.lower()} events on the calendar.',
            'extra': {'source': 'catalog'},
        },
    }[key]
    return PageSection.objects.create(page=page, key=key, sort_order=sort_order, **defaults)


def add_missing_category_sections(page: SitePage) -> int:
    """Create the sections the page doesn't have yet; returns how many were added."""
    name = str((page.extra or {}).get('title') or page.title).strip()
    image_url = str((page.extra or {}).get('image_url') or '')
    existing = set(page.sections.values_list('key', flat=True))
    hub = SitePage.objects.filter(slug=SPORTS_HUB_SLUG, page_type=SitePage.TYPE_CATEGORY_HUB).first()
    hub_sections = {section.key: section for section in hub.sections.all()} if hub else {}
    if not image_url and 'hero' in hub_sections:
        image_url = hub_sections['hero'].background_image_url
    added = 0
    for index, key in enumerate(CATEGORY_SECTION_ORDER, start=1):
        if key in existing:
            continue
        sort_order = index * 10
        if key in OWN_SECTION_KEYS:
            _own_section(page, key, sort_order, name, image_url, hub_sections)
        elif key in hub_sections:
            _copy_hub_section(page, hub_sections[key], sort_order, name)
        else:
            continue
        added += 1
    return added


# Batch outside atomic so committed section signals publish one revision.
@batch_public_cache_invalidation()
@transaction.atomic
def ensure_sports_category_page(
    page_slug: str,
    name: str,
    *,
    category_ids: list[int] | None = None,
    image_url: str = '',
) -> SitePage:
    """Get or create the category page; never overwrites existing content."""
    page = SitePage.objects.filter(slug=page_slug).first()
    if page is not None and not is_sports_category_page(page):
        reclaim_category_slug(page_slug)
        page = None
    if page is None:
        page = SitePage.objects.create(
            slug=page_slug,
            title=f'{name} Tickets',
            page_type=SitePage.TYPE_ENTITY_DETAIL,
            is_published=True,
            seo_title=f'{name} Tickets - Compare & Buy | 1BoxOffice',
            seo_description=(
                f'Compare {name.lower()} ticket listings from verified sellers. '
                '150% money-back guarantee, trusted since 2006.'
            ),
            extra={
                'entity_kind': ENTITY_SPORTS_CATEGORY,
                'title': name,
                'category_ids': list(category_ids or []),
                'image_url': image_url,
                'breadcrumbs': _breadcrumbs(name, page_slug),
                # Canonical URL / sitemap path (cms.seo_routes.page_path).
                'storefront_href': f'/{page_slug}',
            },
        )
    add_missing_category_sections(page)
    return page


def ensure_page_for_category(category: Category) -> SitePage:
    page_slug = page_slug_for_category(category)
    covered = categories_for_page_slug(page_slug) or [category]
    name = 'F1' if page_slug == 'f1-tickets' else category.name
    return ensure_sports_category_page(
        page_slug,
        name,
        category_ids=[row.pk for row in covered],
        image_url=(category.bg_image or '').strip(),
    )


def _published_category_page(slug: str) -> SitePage | None:
    return (
        SitePage.objects.filter(
            slug=slug,
            page_type=SitePage.TYPE_ENTITY_DETAIL,
            is_published=True,
            extra__entity_kind=ENTITY_SPORTS_CATEGORY,
        )
        .prefetch_related('sections__items')
        .first()
    )


def get_or_create_published_sports_category_page(slug: str) -> SitePage | None:
    """Published category page by storefront slug, created on first request for a Sports category.
    ``None`` → 404 (unknown slug, unpublished, or football / LA 2028)."""
    trimmed = (slug or '').strip().lower()
    if not trimmed:
        return None
    candidates = [trimmed] if trimmed.endswith('-tickets') else [f'{trimmed}-tickets', trimmed]
    for candidate in candidates:
        page = _published_category_page(candidate)
        if page is not None:
            return page
    # An unpublished category page stays a 404; don't recreate it.
    if SitePage.objects.filter(slug__in=candidates, extra__entity_kind=ENTITY_SPORTS_CATEGORY).exists():
        return None
    categories = categories_for_page_slug(candidates[0])
    if not categories:
        return None
    page = ensure_page_for_category(categories[0])
    return _published_category_page(page.slug)


def published_sports_category_pages() -> list[SitePage]:
    return list(
        SitePage.objects.filter(
            page_type=SitePage.TYPE_ENTITY_DETAIL,
            is_published=True,
            extra__entity_kind=ENTITY_SPORTS_CATEGORY,
        ).order_by('title')
    )


def is_sports_category_slug(slug: str) -> bool:
    return SitePage.objects.filter(slug=slug).filter(Q(extra__entity_kind=ENTITY_SPORTS_CATEGORY)).exists()
