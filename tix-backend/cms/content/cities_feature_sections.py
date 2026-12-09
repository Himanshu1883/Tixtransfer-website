"""Production copy and link lists for /cities directory feature sections."""

from __future__ import annotations

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_CITIES
from cms.preserve import is_cms_preserved
from cms.cities_directory_images import cities_directory_public_url as _cities_img
from cms.content.core import _card, _section
from cms.content.force import seed_force_enabled

CITY_FEATURE_SECTION_KEYS = (
    'middle-east-gulf',
    'united-kingdom-cities',
    'germany-cities',
    'france-spain-italy-cities',
    'europe-capitals',
)

LEGACY_CITY_FEATURE_KEYS = (
    'uk-weekends',
    'continental-breaks',
)


def _city_link(title: str, slug: str, sort_order: int) -> dict:
    return {'title': title, 'body': '', 'href': f'/cities/{slug}', 'sort_order': sort_order}


MIDDLE_EAST_GULF_ITEMS = [
    _city_link(
        'Abu Dhabi events for Formula 1, arena shows and combat nights on Yas Island',
        'abu-dhabi',
        10,
    ),
    _city_link('Dubai events for concerts, sport and live entertainment', 'dubai', 20),
    _city_link('Doha events for football, tennis and headline shows', 'doha', 30),
]

UNITED_KINGDOM_CITIES_ITEMS = [
    _city_link('London events for football, arena tours and West End shows', 'london', 10),
    _city_link('Manchester events for football and the largest indoor arena in the country', 'manchester', 20),
    _city_link('Liverpool events for football and live music', 'liverpool', 30),
]

GERMANY_CITIES_ITEMS = [
    _city_link('Berlin events for football, concerts and shows', 'berlin', 10),
    _city_link('Munich events for football and arena tours', 'munich', 20),
    _city_link('Dortmund events for Bundesliga matchdays', 'dortmund', 30),
    _city_link('Frankfurt events for football and live music', 'frankfurt', 40),
    _city_link('Hamburg events for concerts and sport', 'hamburg', 50),
    _city_link('Cologne events for football and shows', 'cologne', 60),
    _city_link('Stuttgart events for football and live music', 'stuttgart', 70),
    _city_link('Leipzig events for Bundesliga football', 'leipzig', 80),
    _city_link('Gelsenkirchen events for football at the Veltins-Arena', 'gelsenkirchen', 90),
    _city_link('Wolfsburg events for Bundesliga matchdays', 'wolfsburg', 100),
]

FRANCE_SPAIN_ITALY_CITIES_ITEMS = [
    _city_link('Paris events for football, tennis and arena tours', 'paris', 10),
    _city_link('Lyon events for football and live music', 'lyon', 20),
    _city_link('Barcelona events for football and concerts', 'barcelona', 30),
    _city_link('Madrid events for football and headline shows', 'madrid', 40),
    _city_link('Milan events for football and fashion-season shows', 'milan', 50),
    _city_link('Rome events for football and live music', 'rome', 60),
]

EUROPE_CAPITALS_ITEMS = [
    _city_link('Dublin events for football, rugby and arena shows', 'dublin', 10),
    _city_link('Istanbul events for football and major concerts', 'istanbul', 20),
    _city_link('Warsaw events for football and live music', 'warsaw', 30),
]

CITIES_FEATURE_SECTIONS: list[dict] = [
    {
        'key': 'middle-east-gulf',
        'sort_order': 50,
        'heading': 'Browse Tickets by City',
        'subheading': 'Middle East & Gulf',
        'body': (
            'Across the Middle East and the Gulf, these cities host football, motorsport, combat sport '
            'and major concerts through the year:'
        ),
        'background_image_url': _cities_img('sections/middle-east-gulf.jpg'),
        'extra': {
            'source': 'cms',
            'heading_tag': 'h2',
            'subheading_tag': 'h3',
            'background_image': _cities_img('sections/middle-east-gulf.jpg'),
            'bg_image': _cities_img('sections/middle-east-gulf.jpg'),
        },
        'items': MIDDLE_EAST_GULF_ITEMS,
    },
    {
        'key': 'united-kingdom-cities',
        'sort_order': 51,
        'heading': 'United Kingdom',
        'subheading': 'Browse by city',
        'body': (
            'In the United Kingdom, the biggest arenas and grounds sit within easy reach of each other:'
        ),
        'background_image_url': _cities_img('sections/united-kingdom-cities.jpg'),
        'extra': {
            'source': 'cms',
            'heading_tag': 'h2',
            'subheading_tag': 'h3',
            'background_image': _cities_img('sections/united-kingdom-cities.jpg'),
            'bg_image': _cities_img('sections/united-kingdom-cities.jpg'),
        },
        'items': UNITED_KINGDOM_CITIES_ITEMS,
    },
    {
        'key': 'germany-cities',
        'sort_order': 52,
        'heading': 'Germany',
        'subheading': 'Browse by city',
        'body': (
            'Germany runs one of the busiest calendars in Europe, led by Bundesliga football and major tours:'
        ),
        'background_image_url': _cities_img('sections/germany-cities.jpg'),
        'extra': {
            'source': 'cms',
            'heading_tag': 'h2',
            'subheading_tag': 'h3',
            'background_image': _cities_img('sections/germany-cities.jpg'),
            'bg_image': _cities_img('sections/germany-cities.jpg'),
        },
        'items': GERMANY_CITIES_ITEMS,
    },
    {
        'key': 'france-spain-italy-cities',
        'sort_order': 53,
        'heading': 'France, Spain & Italy',
        'subheading': 'Browse by city',
        'body': (
            "France, Spain and Italy add some of the sport's grandest stages and biggest concert nights:"
        ),
        'background_image_url': _cities_img('sections/france-spain-italy-cities.jpg'),
        'extra': {
            'source': 'cms',
            'heading_tag': 'h2',
            'subheading_tag': 'h3',
            'background_image': _cities_img('sections/france-spain-italy-cities.jpg'),
            'bg_image': _cities_img('sections/france-spain-italy-cities.jpg'),
        },
        'items': FRANCE_SPAIN_ITALY_CITIES_ITEMS,
    },
    {
        'key': 'europe-capitals',
        'sort_order': 54,
        'heading': 'Elsewhere in Europe',
        'subheading': 'Browse by city',
        'body': 'Elsewhere in Europe, three more capitals round out the directory:',
        'background_image_url': _cities_img('sections/europe-capitals.jpg'),
        'extra': {
            'source': 'cms',
            'heading_tag': 'h2',
            'subheading_tag': 'h3',
            'background_image': _cities_img('sections/europe-capitals.jpg'),
            'bg_image': _cities_img('sections/europe-capitals.jpg'),
        },
        'items': EUROPE_CAPITALS_ITEMS,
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
            bg_image = _cities_img(f'thumbnails/{section.key}/{slug_from_href}.jpg')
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
    for key in LEGACY_CITY_FEATURE_KEYS:
        section = PageSection.objects.filter(page=page, key=key).first()
        if section is None:
            continue
        if section.is_visible:
            section.is_visible = False
            section.save(update_fields=['is_visible', 'updated_at'])


def seed_cities_feature_sections(page: SitePage | None = None) -> SitePage:
    """Upsert the five city directory feature sections and hide legacy uk-weekends / continental-breaks."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_CITIES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_CITIES!r}')

    _hide_legacy_sections(page)

    for spec in CITIES_FEATURE_SECTIONS:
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
            background_image_url=str(spec.get('background_image_url') or ''),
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
        bg = str(spec.get('background_image_url') or '')
        if bg:
            section.background_image_url = bg
        section.save(
            update_fields=[
                'heading',
                'subheading',
                'body',
                'extra',
                'sort_order',
                'background_image_url',
                'updated_at',
            ]
        )

        items: list[dict] = list(spec.get('items') or [])
        if not items:
            if seed_force_enabled() or (not preserved and not section.items.exists()):
                SectionItem.objects.filter(section=section).delete()
            continue

        if items and (seed_force_enabled() or not preserved):
            _replace_section_items(section, items)

    return page
