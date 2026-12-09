"""Create a place detail CMS page (a city or a country) from its catalog row and storefront pack.

Shared by `seed_city_pages` and `seed_country_pages`. A page is keyed to its catalog row
(`extra.catalog_id`), so renaming the row keeps its page. Copy edited in the admin
(`cms_preserved`) is never replaced; a pack only fills in or refreshes imported copy.
"""
from __future__ import annotations

from dataclasses import dataclass

from django.core.management.base import CommandError

from cms.models import PageSection, SectionItem, SitePage
from cms.preserve import is_cms_preserved

# Sections the storefront template renders from elsewhere (or not at all).
_SKIPPED_SOURCE_KEYS = {'hero', 'reviews', 'source-reviews', 'why-us'}
# Imported pages without a page-specific SEO title carry this generic one.
_GENERIC_SEO_TITLES = {'country details', 'city details'}


@dataclass(frozen=True)
class PlaceKind:
    kind: str  # SitePage.extra.entity_kind: "city" / "country"
    directory_label: str  # breadcrumb: "Cities" / "Countries"
    directory_href: str  # "/cities" / "/countries"
    names_key: str  # extra key for alternate catalog names: "catalog_city_names"
    noun: str  # "city" / "country", in the empty-events copy
    fixtures_limit: int  # events listed on the page; enough for the busiest place, so the list
    # matches the directory card's count


CITY = PlaceKind('city', 'Cities', '/cities', 'catalog_city_names', 'city', 100)
COUNTRY = PlaceKind('country', 'Countries', '/countries', 'catalog_country_names', 'country', 500)


def place_name(row) -> str:
    """Catalog names read "London Events"; pages use the place name."""
    return row.name.removesuffix(' Events').strip()


def seed_place_page(place: PlaceKind, row, pack: dict | None, *, stderr=None) -> SitePage:
    name = place_name(row)
    href = f'{place.directory_href}/{row.slug}'
    page = SitePage.objects.filter(extra__entity_kind=place.kind, extra__catalog_id=str(row.pk)).first()
    if page is None:
        slug = f'{place.kind}-{row.slug}'
        if SitePage.objects.filter(slug=slug).exists():
            raise CommandError('CMS slug conflict: ' + slug)
        page = SitePage.objects.create(
            slug=slug, title=name, page_type=SitePage.TYPE_ENTITY_DETAIL, is_published=True,
            extra={
                'entity_kind': place.kind, 'catalog_id': str(row.pk), f'{place.kind}_slug': row.slug,
                'title': name, 'storefront_href': href, 'fixtures_limit': place.fixtures_limit,
                'breadcrumbs': [{'label': place.directory_label, 'href': place.directory_href}, {'label': name, 'href': href}],
            },
        )
    if pack and pack.get(place.names_key) and place.names_key not in (page.extra or {}):
        page.extra = {**page.extra, place.names_key: pack[place.names_key]}
        page.save(update_fields=['extra', 'updated_at'])
    if pack and not is_cms_preserved(page.extra):
        seo_title = str(pack.get('seo_title') or '').strip()
        if seo_title.lower() in _GENERIC_SEO_TITLES:
            seo_title = ''
        page.seo_title = seo_title or f'{name} Events & Tickets'
        page.seo_description = pack.get('seo_description', '') or (
            f'Plan a trip around {name}. Browse football, sport, concerts and festivals with verified '
            'tickets and a 150% money-back guarantee.'
        )
        page.save(update_fields=['seo_title', 'seo_description', 'updated_at'])

    PageSection.objects.get_or_create(page=page, key='hero', defaults={
        'heading': pack.get('hero_heading', name) if pack else name,
        'background_image_url': row.image, 'sort_order': 0, 'extra': {'source': 'cms'},
    })
    PageSection.objects.get_or_create(page=page, key='upcoming-fixtures', defaults={
        'heading': 'Upcoming Events in ' + name, 'sort_order': 10,
        'extra': {
            'source': 'catalog', 'empty_heading': 'No upcoming events',
            'empty_body': f'No events are listed in this {place.noun} yet. Please check back soon or request tickets.',
            'request_ticket_label': 'Request tickets',
        },
    })
    if not pack:
        if stderr is not None:
            stderr.write(f'{row.slug}: no source copy; catalogue-only page created.')
        return page

    for index, spec in enumerate(pack['source_sections']):
        if spec['key'] in _SKIPPED_SOURCE_KEYS:
            continue
        key = 'faqs' if spec['key'] == 'faqs' else f'{place.kind}-{spec["key"]}'[:100]
        section = page.sections.filter(key=key).first()
        if section and is_cms_preserved(section.extra):
            continue
        defaults = {
            'heading': spec['heading'], 'body': spec['body'], 'sort_order': 100 + index * 10,
            'extra': {**(section.extra if section else {}), 'source': 'cms', 'layout': 'rich_text', 'blocks': spec['blocks']},
        }
        if spec.get('image_url') and not (section and section.background_image_url):
            defaults['background_image_url'] = spec['image_url']
        section, _ = PageSection.objects.update_or_create(page=page, key=key, defaults=defaults)
        if key == 'faqs':
            for order, (question, answer) in enumerate(pack.get('faqs', [])):
                item = section.items.filter(title=question).first()
                if item and is_cms_preserved(item.extra):
                    continue
                SectionItem.objects.update_or_create(section=section, title=question, defaults={'body': answer, 'sort_order': order * 10})

    for key, image in pack.get('section_images', {}).items():
        section = page.sections.filter(key=key).first()
        if section and not section.background_image_url and not is_cms_preserved(section.extra):
            section.background_image_url = image['url']
            section.extra = {**(section.extra or {}), **image.get('extra', {})}
            section.save(update_fields=['background_image_url', 'extra', 'updated_at'])
    return page
