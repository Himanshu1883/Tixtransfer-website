"""Production copy and link lists for /countries directory feature sections."""

from __future__ import annotations

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_COUNTRIES
from cms.preserve import is_cms_preserved
from cms.countries_directory_images import countries_directory_public_url as _countries_img
from cms.content.core import _card, _section
from cms.content.force import seed_force_enabled

COUNTRY_FEATURE_SECTION_KEYS = (
    'browse-europe',
    'browse-middle-east',
)

LEGACY_COUNTRY_FEATURE_KEYS = (
    'european-football',
    'world-cup-beyond',
)


def _country_link(title: str, slug: str, sort_order: int) -> dict:
    return {'title': title, 'body': '', 'href': f'/countries/{slug}', 'sort_order': sort_order}


BROWSE_EUROPE_ITEMS = [
    _country_link(
        'United Kingdom tickets for the Premier League, live music and major finals',
        'united-kingdom',
        10,
    ),
    _country_link(
        'Ireland tickets for football, rugby and concerts in Dublin and beyond',
        'ireland',
        20,
    ),
    _country_link(
        'Spain tickets for La Liga and the biggest fixtures in Madrid, Barcelona and Seville',
        'spain',
        30,
    ),
    _country_link(
        'Germany tickets for the Bundesliga and its full stadiums',
        'germany',
        40,
    ),
    _country_link(
        'Italy tickets for Serie A and historic grounds across the country',
        'italy',
        50,
    ),
    _country_link(
        'France tickets for Ligue 1, rugby and grand-slam tennis',
        'france',
        60,
    ),
    _country_link(
        'Turkey tickets for the Super Lig and the fierce Istanbul derbies',
        'turkey',
        70,
    ),
    _country_link(
        'Poland tickets for domestic fixtures and internationals in Warsaw',
        'poland',
        80,
    ),
]

BROWSE_MIDDLE_EAST_ITEMS = [
    _country_link(
        'United Arab Emirates tickets for the Abu Dhabi Grand Prix, cricket, live comedy and '
        'concerts across Dubai and Abu Dhabi',
        'united-arab-emirates',
        10,
    ),
    _country_link(
        'Qatar tickets for football, motorsport and events at the 2022 World Cup grounds in Doha',
        'qatar',
        20,
    ),
]

COUNTRIES_FEATURE_SECTIONS: list[dict] = [
    {
        'key': 'browse-europe',
        'sort_order': 50,
        'heading': 'Browse Europe',
        'subheading': 'Europe',
        'body': (
            'Europe holds the deepest club football calendar in the world, alongside rugby, tennis '
            'and a packed live-music schedule. These country pages let you start from your destination:'
        ),
        'background_image_url': _countries_img('sections/browse-europe.jpg'),
        'extra': {
            'source': 'cms',
            'heading_tag': 'h2',
            'subheading_tag': 'h3',
            'background_image': _countries_img('sections/browse-europe.jpg'),
            'bg_image': _countries_img('sections/browse-europe.jpg'),
        },
        'items': BROWSE_EUROPE_ITEMS,
    },
    {
        'key': 'browse-middle-east',
        'sort_order': 51,
        'heading': 'Browse the Middle East',
        'subheading': 'Middle East & Gulf',
        'body': (
            'The Gulf has become a fixture on the global live-events map, from Formula 1 to world-title '
            'boxing and stadium concerts. For fans in the region, these pages sit closest to home:'
        ),
        'background_image_url': _countries_img('sections/browse-middle-east.jpg'),
        'extra': {
            'source': 'cms',
            'heading_tag': 'h2',
            'subheading_tag': 'h3',
            'background_image': _countries_img('sections/browse-middle-east.jpg'),
            'bg_image': _countries_img('sections/browse-middle-east.jpg'),
        },
        'items': BROWSE_MIDDLE_EAST_ITEMS,
    },
]


def _replace_section_items(section: PageSection, items: list[dict]) -> None:
    SectionItem.objects.filter(section=section).delete()
    for row in items:
        sort_order = int(row.get('sort_order') or 0) or 10
        slug = str(row.get('slug') or '').strip() or None
        href = str(row.get('href') or '')
        image_url = str(row.get('image_url') or '')
        bg_image = str(row.get('bg_image') or image_url)
        extra = dict(row.get('extra') or {})
        if not bg_image and href and sort_order <= 30:
            slug_from_href = href.rstrip('/').split('/')[-1]
            bg_image = _countries_img(f'thumbnails/{section.key}/{slug_from_href}.jpg')
            image_url = image_url or bg_image
            extra.setdefault('bg_image', bg_image)
            extra.setdefault('image_url', image_url)
        _card(
            section,
            str(row.get('title') or ''),
            sort_order,
            body=str(row.get('body') or ''),
            href=href,
            slug=slug,
            image_url=image_url or bg_image,
            bg_image=bg_image,
            extra=extra,
        )


def _hide_legacy_sections(page: SitePage) -> None:
    for key in LEGACY_COUNTRY_FEATURE_KEYS + ('how-to-browse',):
        section = PageSection.objects.filter(page=page, key=key).first()
        if section is None:
            continue
        if section.is_visible:
            section.is_visible = False
            section.save(update_fields=['is_visible', 'updated_at'])


def seed_countries_feature_sections(page: SitePage | None = None) -> SitePage:
    """Upsert browse-europe / browse-middle-east and hide legacy country prose blocks."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_COUNTRIES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_COUNTRIES!r}')

    _hide_legacy_sections(page)

    for spec in COUNTRIES_FEATURE_SECTIONS:
        key = spec['key']
        existing = PageSection.objects.filter(page=page, key=key).first()
        preserved = is_cms_preserved((existing.extra if existing else None) or {})

        section = _section(
            page,
            key,
            int(spec['sort_order']),
            heading=str(spec.get('heading') or ''),
            subheading=str(spec.get('subheading') or ''),
            body=str(spec.get('body') or ''),
            extra=dict(spec.get('extra') or {'source': 'cms'}),
        )

        if section and not section.is_visible:
            section.is_visible = True
            section.save(update_fields=['is_visible', 'updated_at'])

        if preserved and not seed_force_enabled():
            continue

        merged = dict(section.extra or {})
        merged.update(spec.get('extra') or {})
        merged['source'] = 'cms'
        section.extra = merged
        section.heading = str(spec.get('heading') or '')
        section.subheading = str(spec.get('subheading') or '')
        section.body = str(spec.get('body') or '')
        section.sort_order = int(spec['sort_order'])
        section.save(
            update_fields=['heading', 'subheading', 'body', 'extra', 'sort_order', 'updated_at']
        )

        items: list[dict] = list(spec.get('items') or [])
        if items and (seed_force_enabled() or not preserved):
            _replace_section_items(section, items)

    return page
