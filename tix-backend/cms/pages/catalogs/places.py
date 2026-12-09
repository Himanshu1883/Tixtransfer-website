"""Catalog rows for venue, city, and country directory pages."""

from __future__ import annotations

from functools import lru_cache
from cms.event_lifecycle import upcoming_events as lifecycle_upcoming_events

from typing import Any

from django.db.models import Count, Q
from django.utils import timezone
from django.utils.text import slugify

from api.models import City, Country, Event, Venue
from cms.event_bg_scraper import is_poor_event_bg_url
from cms.models import PageSection, SitePage
from cms.public_cache import get_cached_catalog_index, set_cached_catalog_index
from cms.pages.kinds import (
    DIRECTORY_CITIES,
    ENTITY_CITY,
    ENTITY_COUNTRY,
    ENTITY_VENUE,
)


def _place_slug(name: str, fallback: str) -> str:
    return slugify(name)[:120] or slugify(fallback)[:120] or fallback


def _venue_catalog_images(venue: Venue) -> tuple[str, str]:
    """Card photo in ``bg_image``; never expose SeatsBrokers seat maps as the grid thumbnail."""
    bg = (venue.bg_image or '').strip()
    if bg and is_poor_event_bg_url(bg):
        bg = ''
    logo = (venue.image or '').strip()
    if logo and is_poor_event_bg_url(logo):
        logo = ''
    return logo, bg


def _venue_hero_photos() -> dict[str, str]:
    """Venue slug -> the hero photo of its CMS venue page (a real stadium photo)."""
    sections = PageSection.objects.filter(
        key='hero',
        page__page_type=SitePage.TYPE_ENTITY_DETAIL,
        page__extra__entity_kind='venue',
        page__extra__venue_view='detail',
    ).exclude(background_image_url='').values_list('page__extra__venue_slug', 'background_image_url')
    return {slug: url for slug, url in sections if slug and not is_poor_event_bg_url(url)}


def _venue_card_photo(venue: Venue, hero_photos: dict[str, str], slug: str) -> str:
    """The card's ``image_url``: ``Venue.image`` when it's a real photo, else the venue page's hero
    photo. ``bg_image`` (admin or place card scraper) is sent separately and wins on the card. Never
    the seating-map SVG: cropped, it reads as a random stadium (or another venue's placeholder)."""
    logo, _ = _venue_catalog_images(venue)
    return logo or hero_photos.get(slug, '')


def build_venues_index() -> list[dict[str, Any]]:
    from cms.venue_pages import venue_ticket_href
    cached = get_cached_catalog_index('venues:bg:alphabetical-v4')
    if cached is not None:
        return cached
    venues = (
        Venue.objects.exclude(name='')
        .annotate(event_count=Count('events'))
        .order_by('-event_count', 'name')
    )
    hero_photos = _venue_hero_photos()
    # SeatsBrokers often has two records per stadium (one from events, with city and fixtures; one
    # from the venues API, without), sometimes spelled differently ("RheinEnergie Stadion" /
    # "Rhein Energie Stadion"). One card per name ignoring spaces and hyphens: the record with most
    # events leads (its page is the card's link) and the others fill in what it lacks.
    by_slug: dict[str, dict[str, Any]] = {}
    for venue in venues:
        slug = _place_slug(venue.name, venue.venue_id)
        photo = _venue_card_photo(venue, hero_photos, slug)
        _, bg_image = _venue_catalog_images(venue)
        row = by_slug.get(slug.replace('-', ''))
        if row is not None:
            row['event_count'] += venue.event_count or 0
            if not row['city_name'] and not row['country_name'] and (venue.city_name or venue.country_name):
                row['city_name'] = venue.city_name or ''
                row['country_name'] = venue.country_name or ''
            row['image_url'] = row['image_url'] or photo
            row['bg_image'] = row['bg_image'] or bg_image
            continue
        by_slug[slug.replace('-', '')] = {
            'kind': ENTITY_VENUE,
            'id': venue.venue_id,
            'title': venue.name,
            'slug': slug,
            'href': venue_ticket_href(slug),
            'api_href': f'/api/venues/{venue.venue_id}/',
            'image_url': photo,
            'bg_image': bg_image,
            'body': '',
            'badge': '',
            'event_count': venue.event_count or 0,
            'city_name': venue.city_name or '',
            'country_name': venue.country_name or '',
            'cms_page_slug': None,
        }
    rows = list(by_slug.values())
    for row in rows:
        row['subtitle'] = ', '.join(part for part in (row['city_name'], row['country_name']) if part)
    rows.sort(key=lambda row: ((row.get('title') or '').strip().casefold(), str(row['id'])))
    set_cached_catalog_index('venues:bg:alphabetical-v4', rows)
    return rows


def _city_catalog_names(city: City, page_extra: dict[str, Any] | None) -> set[str]:
    """Lower-cased ``Event.city_name`` values that belong to ``city`` — the same names its detail
    page matches: the name without the " Events" suffix (catalog names read "London Events"), the
    stored name, and the page's ``catalog_city_names`` (alternate spellings such as München)."""
    names = {city.name.removesuffix(' Events').strip(), city.name.strip()}
    title = str((page_extra or {}).get('title') or '').strip()
    if title:
        names.add(title)
    names.update(
        name.strip() for name in (page_extra or {}).get('catalog_city_names') or [] if isinstance(name, str)
    )
    return {name.lower() for name in names if name}


def _listed_event_counts(field: str) -> dict[str, int]:
    """Lower-cased ``field`` value -> upcoming events, over the same events a city page lists
    (future or undated)."""
    now = timezone.now()
    rows = (
        lifecycle_upcoming_events(now=now)
        .exclude(**{field: ''})
        .values(field)
        .annotate(total=Count('pk'))
    )
    counts: dict[str, int] = {}
    for row in rows:
        key = str(row.get(field) or '').strip().lower()
        if key:
            counts[key] = counts.get(key, 0) + int(row['total'] or 0)
    return counts


def build_cities_index() -> list[dict[str, Any]]:
    cached = get_cached_catalog_index('cities:az-v3')
    if cached is not None:
        return cached
    city_event_counts = _listed_event_counts('city_name')
    page_extra_by_city = {
        str((extra or {}).get('catalog_id') or ''): extra
        for extra in SitePage.objects.filter(extra__entity_kind='city').values_list('extra', flat=True)
    }
    rows: list[dict[str, Any]] = []
    for city in City.objects.filter(is_published=True).order_by('name'):
        names = _city_catalog_names(city, page_extra_by_city.get(str(city.pk)))
        rows.append(
            {
                'kind': ENTITY_CITY,
                'id': city.slug,
                'title': city.name,
                'slug': city.slug,
                'href': city_public_href(city),
                'api_href': f'/api/cms/cities/{city.slug}/',
                'image_url': city.image or '',
                'subtitle': city.subtitle or '',
                'body': city.body or '',
                'badge': '',
                'event_count': sum(city_event_counts.get(name, 0) for name in names),
                'city_name': city.name,
                'country_name': '',
                'cms_page_slug': None,
            }
        )
    rows.sort(key=lambda row: (row.get('title') or '').casefold())
    set_cached_catalog_index('cities:az-v3', rows)
    return rows


def build_countries_index() -> list[dict[str, Any]]:
    cached = get_cached_catalog_index('countries-v2')
    if cached is not None:
        return cached
    country_event_counts = _listed_event_counts('country_name')
    rows: list[dict[str, Any]] = []
    for country in Country.objects.filter(is_published=True).order_by('sort_order', 'name'):
        rows.append(
            {
                'kind': ENTITY_COUNTRY,
                'id': country.slug,
                'title': country.name,
                'slug': country.slug,
                'href': f'/countries/{country.slug}',
                'api_href': f'/api/cms/countries/?search={country.slug}',
                'image_url': country.image or '',
                'subtitle': '',
                'body': country.body or '',
                'badge': '',
                # Catalog names read "Spain Events"; events carry the bare country name.
                'event_count': sum(
                    country_event_counts.get(name, 0)
                    for name in {country.name.strip().lower(), country.name.removesuffix(' Events').strip().lower()}
                ),
                'city_name': '',
                'country_name': country.name,
                'cms_page_slug': None,
            }
        )
    set_cached_catalog_index('countries-v2', rows)
    return rows


def build_place_directory_section_items(
    section_key: str,
    page: SitePage,
    section: PageSection,
) -> list[dict[str, Any]] | None:
    """Catalog blocks that are not the shared entity grid (city upcoming events)."""
    if page.slug != DIRECTORY_CITIES or section_key != 'upcoming-events':
        return None
    extra = section.extra or {}
    if extra.get('source') == 'cms':
        return None
    from cms.pages.catalogs.homepage import _event_to_section_item, _section_limit, _upcoming_events

    limit = _section_limit(extra, 30)
    events = list(_upcoming_events()[:limit])
    return [
        _event_to_section_item(event, '', (index + 1) * 10)
        for index, event in enumerate(events)
    ]


@lru_cache(maxsize=1)
def city_source_routes() -> dict[str, str]:
    """Country/city paths observed in the production cities directory."""
    import json
    from pathlib import Path
    return json.loads((Path(__file__).resolve().parents[2] / 'seed_data/city_source_routes.json').read_text())


def city_country_slug(city_name: str) -> str:
    """SEO task 01: the published country a city belongs to, for its live URL /<country>/<city>.

    Cities carry no country of their own, so it comes from the venues and events in that city (the
    most common country name), matched to a published Country by name or slug. '' when unknown."""
    from collections import Counter
    from django.core.cache import cache

    base = (city_name or '').removesuffix(' Events').strip()
    source = city_source_routes().get('milano' if slugify(base) == 'milan' else slugify(base))
    if source:
        return source
    if not base:
        return ''
    key = f'cms:city-country:v1:{slugify(base)}'
    cached = cache.get(key)
    if cached is not None:
        return cached
    counts: Counter[str] = Counter()
    for name in Venue.objects.filter(city_name__iexact=base).values_list('country_name', flat=True):
        if name and name.strip():
            counts[name.strip().lower()] += 1
    for name in Event.objects.filter(city_name__iexact=base).values_list('country_name', flat=True)[:500]:
        if name and name.strip():
            counts[name.strip().lower()] += 1
    countries = {}
    for country in Country.objects.filter(is_published=True).only('name', 'slug'):
        bare = country.name.removesuffix(' Events').strip().lower()
        for alias in (bare, country.name.strip().lower(), slugify(bare), country.slug.lower()):
            countries.setdefault(alias, country.slug)
    found = ''
    for name, _ in counts.most_common():
        found = countries.get(name) or countries.get(slugify(name)) or ''
        if found:
            break
    cache.set(key, found, 3600)
    return found


def city_public_href(city: City) -> str:
    """/<country>/<city> when the country is known, else the old /cities/<city>."""
    country = city_country_slug(city.name)
    slug = 'milano' if city.slug == 'milan' else city.slug
    return f'/{country}/{slug}' if country else f'/cities/{slug}'
