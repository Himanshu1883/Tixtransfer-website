"""Editorial Popular Competitions cards (matches 1boxoffice.vercel.app layout)."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from django.utils.text import slugify

from cms.section_tabs import section_tab_labels

TAB_TRENDING = 'Trending'
TAB_SPORTS = 'Sports'
TAB_CONCERTS = 'Concerts'

# Images are under site_images/competitions/, served at /images/competitions/<file>
_IMG = '/images/competitions/{name}'


def _card(
    *,
    title: str,
    detail: str,
    image: str,
    href: str,
    tab: str,
    sort_order: int,
    featured: bool = False,
    slug: str | None = None,
) -> dict[str, Any]:
    from django.utils.text import slugify

    item_slug = slug or slugify(f'{tab}-{title}')[:80]
    return {
        'id': item_slug,
        'title': title,
        'subtitle': '',
        'body': detail,
        'slug': item_slug,
        'href': href,
        'image_url': '',
        'bg_image': image,
        'badge': 'Featured' if featured else '',
        'is_visible': True,
        'sort_order': sort_order,
        'extra': {
            'source': 'cms',
            'entity_type': 'competition',
            'entity_id': item_slug,
            'tab': tab,
            'detail': detail,
            'featured': featured,
            'bg_image': image,
        },
    }


def _trending_cards() -> list[dict[str, Any]]:
    rows = [
        ('Premier League', '210 upcoming matches', 'premier-league.jpg', '/premier-league-tickets', True),
        ('La Liga', '380 upcoming matches', 'la-liga.jpg', '/la-liga-tickets', False),
        ('Champions League', '96 upcoming matches', 'champions-league.jpg', '/champions-league-tickets', False),
        ('Formula 1', '24 race weekends', 'formula-1.jpg', '/f1-tickets', False),
        ('Concerts & shows', 'Live around the world', 'concerts-shows.jpg', '/concert-tickets', False),
        ('Tennis', 'Grand Slams & ATP tours', 'tennis.jpg', '/sports-tickets/tennis-tickets', False),
        ('NFL', '156 upcoming games', 'nfl.jpg', '/sports-tickets/nfl-tickets', False),
        ('Bundesliga', '144 upcoming matches', 'bundesliga.jpg', '/bundesliga-tickets', False),
    ]
    items: list[dict[str, Any]] = []
    for index, (title, detail, image, href, featured) in enumerate(rows):
        items.append(
            _card(
                title=title,
                detail=detail,
                image=_IMG.format(name=image),
                href=href,
                tab=TAB_TRENDING,
                sort_order=(index + 1) * 10,
                featured=featured,
            )
        )
    return items


def _sports_cards() -> list[dict[str, Any]]:
    rows = [
        ('Premier League', '210 upcoming matches', 'premier-league.jpg', '/premier-league-tickets', True),
        ('La Liga', '380 upcoming matches', 'la-liga.jpg', '/la-liga-tickets', False),
        ('Champions League', '96 upcoming matches', 'champions-league.jpg', '/champions-league-tickets', False),
        ('Serie A', '175 upcoming matches', 'serie-a.jpg', '/serie-a-tickets', False),
        ('Europa League', '96 upcoming matches', 'europa-league.jpg', '/europa-league-tickets', False),
        ('Conference League', '72 upcoming matches', 'conference-league.jpg', '/conference-league-tickets', False),
        ('UEFA Euro', '51 finals matches', 'uefa-euro.jpg', '/uefa-euro-tickets', False),
        ('Nations League', '54 nations', 'uefa-nations-league.jpg', '/uefa-nations-league-tickets', False),
        ('Bundesliga', '144 upcoming matches', 'bundesliga.jpg', '/bundesliga-tickets', False),
        ('Formula 1', '24 race weekends', 'formula-1.jpg', '/f1-tickets', False),
        ('Tennis', 'Grand Slams & ATP tours', 'tennis.jpg', '/sports-tickets/tennis-tickets', False),
        ('NFL', '156 upcoming games', 'nfl.jpg', '/sports-tickets/nfl-tickets', False),
    ]
    items: list[dict[str, Any]] = []
    for index, (title, detail, image, href, featured) in enumerate(rows):
        items.append(
            _card(
                title=title,
                detail=detail,
                image=_IMG.format(name=image),
                href=href,
                tab=TAB_SPORTS,
                sort_order=(index + 1) * 10,
                featured=featured,
            )
        )
    return items


def _concerts_cards() -> list[dict[str, Any]]:
    rows = [
        ('Concerts & shows', 'Live around the world', 'concerts-shows.jpg', '/concert-tickets', True),
        ('Stadium tours', '26 upcoming events', 'stadium-tours.jpg', '/concert-tickets', False),
        ('Music festivals', '89 festivals on sale', 'music-festivals.jpg', '/music-show-tickets/festivals', False),
        ('Comedy & theatre', 'West End · Broadway · stand-up', 'comedy-theatre.jpg', '/music-show-tickets/stand-up-comedy', False),
        ('Pop & rock', 'Arena shows worldwide', 'pop-rock.jpg', '/concert-tickets', False),
        ('Live theatre', 'Booking through 2027', 'live-theatre.jpg', '/music-show-tickets/ballet-and-dance', False),
        ('Award shows', 'Ceremonies & VIP hospitality', 'award-shows.jpg', '/music-show-tickets/award-show', False),
        ('Festivals', 'Weekend passes on sale', 'music-festivals.jpg', '/music-show-tickets/festivals', False),
    ]
    items: list[dict[str, Any]] = []
    for index, (title, detail, image, href, featured) in enumerate(rows):
        items.append(
            _card(
                title=title,
                detail=detail,
                image=_IMG.format(name=image),
                href=href,
                tab=TAB_CONCERTS,
                sort_order=(index + 1) * 10,
                featured=featured,
            )
        )
    return items


_BY_TAB = {
    TAB_TRENDING: _trending_cards,
    TAB_SPORTS: _sports_cards,
    TAB_CONCERTS: _concerts_cards,
}


def build_curated_popular_competitions_items(section_extra: dict[str, Any]) -> list[dict[str, Any]]:
    tabs = section_tab_labels(section_extra) or [TAB_TRENDING, TAB_SPORTS, TAB_CONCERTS]
    items: list[dict[str, Any]] = []
    for tab in tabs:
        builder = _BY_TAB.get(tab)
        if builder:
            items.extend(builder())
    return items


def build_shared_popular_competitions_catalog(section_extra: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Same curated seed as homepage; optional section_extra only filters tabs downstream."""
    from cms.catalog.popular_competitions_sync import build_canonical_popular_competitions_catalog

    items = build_canonical_popular_competitions_catalog()
    if section_extra:
        from cms.catalog.popular_competitions_sync import filter_popular_competitions_items_for_section

        return filter_popular_competitions_items_for_section(items, section_extra)
    return items


@lru_cache(maxsize=1)
def _competition_bg_index() -> dict[str, str]:
    """Title / slug → default ``/images/competitions/…`` background from curated cards."""
    index: dict[str, str] = {}
    for builder in _BY_TAB.values():
        for card in builder():
            bg = str(card.get('bg_image') or (card.get('extra') or {}).get('bg_image') or '').strip()
            title = str(card.get('title') or '').strip()
            if not bg or not title:
                continue
            index[title.lower()] = bg
            index[slugify(title)] = bg
    return index


def competition_bg_image_for_name(name: str) -> str:
    """Fallback card background when catalog ``Tournament.bg_image`` is unset."""
    needle = (name or '').strip()
    if not needle:
        return ''
    idx = _competition_bg_index()
    return idx.get(needle.lower()) or idx.get(slugify(needle)) or ''
