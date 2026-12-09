"""Shared homepage visual order for the editor and storefront."""
DEFAULT_ORDER = ('hero', 'trust-strip', 'featured-events', 'popular-competitions', 'teams',
                 'trending-teams', 'reviews', 'brand-story', 'stats', 'hospitality',
                 'sell-tickets', 'how-to-buy', 'why-us', 'guides', 'seo-content', 'marketplace', 'faq', 'big-events', 'categories', 'newsletter')


def ordered_sections(page, sections):
    rows = list(sections)
    configured = (page.extra or {}).get('storefront_section_order')
    keys = configured if isinstance(configured, list) else DEFAULT_ORDER
    positions = {key: index for index, key in enumerate(keys) if isinstance(key, str)}
    return sorted(rows, key=lambda row: (positions.get(row.key, len(positions)), row.sort_order, row.pk))
