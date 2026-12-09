"""Production copy and link lists for /venues directory feature sections."""

from __future__ import annotations

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.kinds import DIRECTORY_VENUES
from cms.preserve import is_cms_preserved
from cms.content.core import _card, _section
from cms.content.force import seed_force_enabled
from cms.venues_directory_images import venues_directory_public_url as _venues_img

VENUE_FEATURE_SECTION_KEYS = (
    'premier-league-grounds',
    'european-grounds',
    'world-cup-stadiums',
    'arenas',
)

PL_SECTION_IMAGE = _venues_img('sections/premier-league-grounds.jpg')
EU_SECTION_IMAGE = _venues_img('sections/european-grounds.jpg')
WORLD_CUP_SECTION_IMAGE = _venues_img('sections/world-cup-stadiums.jpg')
ARENAS_SECTION_IMAGE = _venues_img('sections/arenas.jpg')

VENUE_FEATURE_THUMBNAILS: dict[str, dict[str, str]] = {
    'premier-league-grounds': {
        'anfield': _venues_img('thumbnails/premier-league-grounds/anfield.jpg'),
        'emirates-stadium': _venues_img('thumbnails/premier-league-grounds/emirates-stadium.jpg'),
        'etihad-stadium': _venues_img('thumbnails/premier-league-grounds/etihad-stadium.jpg'),
    },
    'european-grounds': {
        'allianz-arena': _venues_img('thumbnails/european-grounds/allianz-arena.jpg'),
        'allianz-stadium': _venues_img('thumbnails/european-grounds/allianz-stadium.jpg'),
        'deutsche-bank-park': _venues_img('thumbnails/european-grounds/deutsche-bank-park.jpg'),
    },
    'world-cup-stadiums': {
        'estadio-azteca': _venues_img('thumbnails/world-cup-stadiums/estadio-azteca.jpg'),
        'at-t-stadium': _venues_img('thumbnails/world-cup-stadiums/at-t-stadium.jpg'),
        'arrowhead-stadium': _venues_img('thumbnails/world-cup-stadiums/arrowhead-stadium.jpg'),
    },
}


def _venue_link(title: str, href: str, sort_order: int, *, image: str = '') -> dict:
    row: dict = {'title': title, 'body': '', 'href': href, 'sort_order': sort_order}
    if image:
        row['image_url'] = image
        row['bg_image'] = image
        row['extra'] = {'bg_image': image, 'image_url': image}
    return row


def _venue_link_rows(
    rows: list[tuple[str, str, int]],
    *,
    section_key: str = '',
) -> list[dict]:
    thumbs = VENUE_FEATURE_THUMBNAILS.get(section_key, {})
    return [
        _venue_link(title, f'/venues/{slug}', order, image=thumbs.get(slug, ''))
        for title, slug, order in rows
    ]


PREMIER_LEAGUE_GROUNDS_ITEMS = _venue_link_rows(
    [
        ('Anfield tickets for Liverpool home fixtures on Merseyside', 'anfield', 10),
        ('Emirates Stadium tickets for Arsenal in north London', 'emirates-stadium', 20),
        ('Etihad Stadium tickets for Manchester City fixtures', 'etihad-stadium', 30),
        ('Elland Road tickets for Leeds United in West Yorkshire', 'elland-road', 40),
        ('City Ground tickets for Nottingham Forest on the banks of the Trent', 'city-ground', 50),
        ('Craven Cottage tickets for Fulham beside the Thames', 'craven-cottage', 60),
        ('Amex Stadium tickets for Brighton and Hove Albion', 'amex-stadium', 70),
        ('Cardiff City Stadium tickets for fixtures in the Welsh capital', 'cardiff-city-stadium', 80),
    ],
    section_key='premier-league-grounds',
)

EUROPEAN_GROUNDS_ITEMS = _venue_link_rows(
    [
        ('Allianz Arena tickets for Bayern Munich in Bavaria', 'allianz-arena', 10),
        ('Allianz Stadium tickets for Juventus in Turin', 'allianz-stadium', 20),
        ('Deutsche Bank Park tickets for Eintracht Frankfurt', 'deutsche-bank-park', 30),
        (
            'Stadio Diego Armando Maradona tickets for Napoli in southern Italy',
            'stadio-diego-armando-maradona',
            40,
        ),
        ('Estadio Mestalla tickets for Valencia on the Spanish coast', 'estadio-mestalla', 50),
        ('Estadio La Cartuja tickets for major fixtures and finals in Seville', 'estadio-la-cartuja', 60),
    ],
    section_key='european-grounds',
)

WORLD_CUP_STADIUMS_ITEMS = _venue_link_rows(
    [
        ('Estadio Azteca tickets for opening matches in Mexico City', 'estadio-azteca', 10),
        ('AT&T Stadium tickets for knockout fixtures near Dallas', 'at-t-stadium', 20),
        ('Arrowhead Stadium tickets for matches in Kansas City', 'arrowhead-stadium', 30),
        ('Gillette Stadium tickets for fixtures near Boston', 'gillette-stadium', 40),
        ('BC Place tickets for matches in Vancouver', 'bc-place', 50),
        ('BMO Field tickets for fixtures in Toronto', 'bmo-field', 60),
    ],
    section_key='world-cup-stadiums',
)

VENUES_FEATURE_SECTIONS: list[dict] = [
    {
        'key': 'premier-league-grounds',
        'sort_order': 30,
        'heading': 'Premier League and English Grounds',
        'subheading': 'England',
        'body': (
            'The English game fills more weekends than any other, and its grounds carry the steepest '
            'resale demand when a marquee visitor is in town. These stadium pages let you buy by ground:'
        ),
        'background_image_url': PL_SECTION_IMAGE,
        'extra': {
            'source': 'cms',
            'heading_tag': 'h2',
            'subheading_tag': 'h3',
            'background_image': PL_SECTION_IMAGE,
            'bg_image': PL_SECTION_IMAGE,
        },
        'items': PREMIER_LEAGUE_GROUNDS_ITEMS,
    },
    {
        'key': 'european-grounds',
        'sort_order': 40,
        'heading': 'Top European Grounds',
        'subheading': 'Europe',
        'body': (
            'Continental football brings its own cathedrals, and many of them sell hard for the big '
            'domestic nights and European ties. These pages cover some of the most sought-after grounds '
            'across Germany, Italy and Spain:'
        ),
        'background_image_url': EU_SECTION_IMAGE,
        'extra': {
            'source': 'cms',
            'heading_tag': 'h2',
            'subheading_tag': 'h3',
            'background_image': EU_SECTION_IMAGE,
            'bg_image': EU_SECTION_IMAGE,
        },
        'items': EUROPEAN_GROUNDS_ITEMS,
    },
    {
        'key': 'world-cup-stadiums',
        'sort_order': 50,
        'heading': 'World Cup 2026 Stadiums',
        'subheading': '',
        'body': (
            'The expanded 48-team World Cup 2026 spreads across the United States, Mexico and Canada, '
            'and each host ground has its own page for the matches it stages. The knockout ties at these '
            'venues are the hardest tickets of the whole tournament:'
        ),
        'background_image_url': WORLD_CUP_SECTION_IMAGE,
        'extra': {
            'source': 'cms',
            'heading_tag': 'h2',
            'subheading_tag': 'h3',
            'background_image': WORLD_CUP_SECTION_IMAGE,
            'bg_image': WORLD_CUP_SECTION_IMAGE,
        },
        'items': WORLD_CUP_STADIUMS_ITEMS,
    },
    {
        'key': 'arenas',
        'sort_order': 60,
        'heading': 'Arenas and Multi-Purpose Venues',
        'subheading': '',
        'body': (
            'Not every venue is a football ground. Indoor arenas host concerts, comedy, combat sport '
            'and family shows across the year, and a single building often stages very different events '
            'week to week. In the region, the Coca-Cola Arena tickets page in Dubai is a good example, '
            'running music, live comedy and sport under one roof. For the full spread of live '
            'entertainment, the music and show tickets calendar sits alongside the venue directory.'
        ),
        'background_image_url': ARENAS_SECTION_IMAGE,
        'extra': {
            'source': 'cms',
            'heading_tag': 'h2',
            'subheading_tag': 'h3',
            'background_image': ARENAS_SECTION_IMAGE,
            'bg_image': ARENAS_SECTION_IMAGE,
            'body_links': [
                {'label': 'Coca-Cola Arena tickets', 'href': '/venues/coca-cola-arena'},
                {'label': 'music and show tickets', 'href': '/music-show-tickets'},
            ],
        },
        'items': [],
    },
]


def _replace_section_items(section: PageSection, items: list[dict]) -> None:
    SectionItem.objects.filter(section=section).delete()
    for row in items:
        sort_order = int(row.get('sort_order') or 0) or 10
        slug = str(row.get('slug') or '').strip() or None
        image_url = str(row.get('image_url') or '')
        bg_image = str(row.get('bg_image') or image_url)
        extra = dict(row.get('extra') or {})
        if bg_image:
            extra.setdefault('bg_image', bg_image)
            extra.setdefault('image_url', image_url or bg_image)
        _card(
            section,
            str(row.get('title') or ''),
            sort_order,
            body=str(row.get('body') or ''),
            href=str(row.get('href') or ''),
            slug=slug,
            image_url=image_url or bg_image,
            bg_image=bg_image,
            extra=extra,
        )


def seed_venues_feature_sections(page: SitePage | None = None) -> SitePage:
    """Upsert the four venue directory feature sections and their link-list items."""
    if page is None:
        page = SitePage.objects.filter(slug=DIRECTORY_VENUES).first()
    if page is None:
        raise SitePage.DoesNotExist(f'No CMS page with slug={DIRECTORY_VENUES!r}')

    for spec in VENUES_FEATURE_SECTIONS:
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

        items: list[dict] = list(spec.get('items') or [])
        if not items:
            if seed_force_enabled() or (not preserved and not section.items.exists()):
                SectionItem.objects.filter(section=section).delete()
            continue

        if seed_force_enabled():
            _replace_section_items(section, items)
        elif not preserved and not section.items.exists():
            _replace_section_items(section, items)

    return page
