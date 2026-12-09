"""Resolve and import venue / city / country directory card images onto catalog models."""

from __future__ import annotations

import mimetypes
import re
import time

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils.text import slugify

from api.models import City, Country, Venue
from cms.event_bg_scraper import (
    _SESSION,
    _commons_stadium_photo,
    _download_image,
    _is_poor_bg_url,
    _matches_image_context,
    _normalize_match_text,
    _wikipedia_direct_page_thumbnail,
    _wikipedia_opensearch_titles,
    _wikipedia_photo_for_venue,
    is_poor_event_bg_url,
    writable_staging_dir,
)
from cms.media_assets import asset_public_url, import_site_image_file, library_media_for_site_path

_POOR_PLACE_CARD_TITLE_RE = re.compile(
    r'flag\b|coat of arms|emblem\b|locator map|location map|'
    r'administrative|division\b|district map|svg\b|logo\b|crest\b|'
    r'coat-of-arms|heraldic|seal\b|passport|currency|banknote',
    re.I,
)
_GOOD_PLACE_CARD_TITLE_RE = re.compile(
    r'skyline|cityscape|panorama|aerial|downtown|landmark|capital|'
    r'square|bridge|harbour|harbor|coast|cathedral|mosque|'
    r'stadium|arena|ground|landscape|countryside|tourism|unesco|'
    r'night view|city view|urban',
    re.I,
)

_EVENTS_SUFFIX_RE = re.compile(r'\s+events\s*$', re.I)
_GOOD_VENUE_TITLE_RE = re.compile(
    r'stadium|arena|ground|court|centre court|center court|coliseum|estadio|stade|stadion|'
    r'circuit|grand prix|formula|dome|pavilion|convention|amphitheatre|amphitheater|'
    r'bullring|plaza de toros|hydro|murrayfield|weser|iduna|wimbledon|roland garros|'
    r'velodrome|aquatics|open air|akron|montilivi|cartuja|tardini|alvalade|opap|mitic|'
    r'wankdorf|volkspark|veltins|utilita|ziggo|wembley|anfield|bernabeu|camp nou',
    re.I,
)
_SKIP_VENUE_NAME_RE = re.compile(
    r'^(tba|artboard|testvenue)$|test-new|test king|^test\b',
    re.I,
)

# Normalized venue name → preferred Wikipedia / search label
_VENUE_ALIASES: dict[str, str] = {}


def _clean_venue_name(name: str) -> str:
    text = (name or '').strip()
    text = re.sub(r'\d+$', '', text).strip()
    text = re.sub(r'\s+', ' ', text)
    return text


def _alias_key(label: str) -> str:
    return _normalize_match_text(_clean_venue_name(label))


def _register_venue_aliases() -> None:
    if _VENUE_ALIASES:
        return
    pairs = (
        ('BVB Stadion', 'Signal Iduna Park'),
        ('Deutsche Bank Park1', 'Deutsche Bank Park'),
        ('The Weserstadion', 'Weserstadion'),
        ('Jose de Alvalade Stadium', 'Estádio José Alvalade'),
        ('Rajko Mitic Stadium', 'Rajko Mitić Stadium'),
        ('Scottish Gas Murrayfield Stadium', 'Murrayfield Stadium'),
        ('OVO Hydro Arena', 'OVO Hydro'),
        ('OPAP Arena', 'Agia Sophia Stadium'),
        ('Melbourne Grand Prix Circuit', 'Albert Park Circuit'),
        ('Jeddah Corniche Circuit', 'Jeddah Corniche Circuit'),
        ('Caesars Palace Circuit', 'Las Vegas Strip Circuit'),
        ('Autodromo Enzo e Dino Ferrari', 'Autodromo Enzo e Dino Ferrari'),
        ('Estadio Benito Stripe', 'Stadio Benito Stirpe'),
        ('Estadio Coliseum Alfonso Pérez', 'Coliseum Alfonso Pérez'),
        ('Estadio de Montilivi', 'Estadi Montilivi'),
        ('Estadio Akron (Guadalajara)', 'Estadio Akron'),
        ('Estadio Ciudad de Valencia', 'Estadio Ciudad de Valencia'),
        ('Estadio La Cartuja', 'Estadio de la Cartuja'),
        ('Long Beach Arena', 'Long Beach Arena'),
        ('Long Beach Aquatics Center', 'Long Beach Aquatics Center'),
        ('LA Convention Center Hall 1', 'Los Angeles Convention Center'),
        ('LA Convention Center Hall 2', 'Los Angeles Convention Center'),
        ('LA Convention Center Hall 3', 'Los Angeles Convention Center'),
        ('DTLA Arena', 'Crypto.com Arena'),
        ('Dickies Arena', 'Dickies Arena'),
        ('Moody Center ATX', 'Moody Center'),
        ('SGL Arena', 'Stadthalle Graz'),
        ('Prince Faisal Bin Fahd Stadium', 'Prince Faisal bin Fahd Stadium'),
        ('Nou Estadi Encamp', 'Estadi Nacional d Andorra'),
        ('Stade Abbé Deschamps', 'Stade de l Abbé-Deschamps'),
        ('Stadtpark Open Air', 'Stadtpark Hamburg'),
        ('Teatro Del Silenzio', 'Teatro del Silenzio'),
        ('Teatro Manuel Doblado', 'Teatro Manuel Doblado'),
        ('The 17s Stadium', 'Paycor Stadium'),
        ('Valley Complex 3', 'Dignity Health Sports Park'),
        ('Valley Complex 4', 'Dignity Health Sports Park'),
        ('Carson Courts 3-11', 'Dignity Health Sports Park'),
        ('Wimbledon Centre Court', 'Centre Court (Wimbledon)'),
        (
            'Centre Court - All England Lawn Tennis and Croquet Club',
            'Centre Court (Wimbledon)',
        ),
        ('Prince Faisal Bin Fahd Stadium', 'Prince Faisal bin Fahad Stadium (Riyadh)'),
        (
            'Plaza de Toros La Monumental del Tule',
            'Plaza de Toros Monumental de Tijuana',
        ),
    )
    for raw, target in pairs:
        _VENUE_ALIASES[_alias_key(raw)] = target


_register_venue_aliases()


def _strip_events_suffix(label: str) -> str:
    return _EVENTS_SUFFIX_RE.sub('', (label or '').strip()).strip()


def _is_skippable_venue_name(name: str) -> bool:
    text = (name or '').strip()
    if not text or text.upper() == 'TBA':
        return True
    return bool(_SKIP_VENUE_NAME_RE.search(text))


def _venue_parent_search_name(name: str) -> str | None:
    low = (name or '').lower()
    if 'roland garros' in low:
        return 'Stade Roland Garros'
    if 'wimbledon' in low or 'all england' in low:
        return 'Centre Court (Wimbledon)'
    return None


def _title_ok_for_venue_card(title: str, *context_parts: str) -> bool:
    text = (title or '').strip()
    if not text:
        return False
    if _POOR_PLACE_CARD_TITLE_RE.search(text):
        return False
    blob = _normalize_match_text(text)
    for part in context_parts:
        if not part:
            continue
        part_norm = _normalize_match_text(_clean_venue_name(part))
        if part_norm and len(part_norm) >= 5 and part_norm in blob:
            return True
        for token in re.findall(r'[a-z0-9]{5,}', part_norm):
            if token in blob:
                return True
    return bool(_GOOD_VENUE_TITLE_RE.search(text))


def _wikipedia_venue_thumbnail_relaxed(query: str, *, context_parts: tuple[str, ...], limit: int = 10) -> str | None:
    query = (query or '').strip()
    if len(query) < 3:
        return None
    try:
        response = _SESSION.get(
            'https://en.wikipedia.org/w/api.php',
            params={
                'action': 'query',
                'generator': 'search',
                'gsrsearch': query,
                'gsrlimit': max(1, min(limit, 10)),
                'prop': 'pageimages|info',
                'inprop': 'url',
                'piprop': 'thumbnail',
                'pithumbsize': 1600,
                'format': 'json',
            },
            timeout=25,
        )
        response.raise_for_status()
        payload = response.json()
    except Exception:
        return None
    pages = (payload.get('query') or {}).get('pages') or {}
    ctx = ' '.join(context_parts)
    candidates: list[tuple[int, str]] = []
    for page in sorted(pages.values(), key=lambda p: int(p.get('index', 0))):
        title = (page.get('title') or '').strip()
        if not _title_ok_for_venue_card(title, *context_parts):
            continue
        thumb = (page.get('thumbnail') or {}).get('source')
        if not thumb or _is_poor_bg_url(thumb):
            continue
        if ctx and not _matches_image_context(title, thumb, ctx):
            continue
        score = 0
        if _normalize_match_text(query) in _normalize_match_text(title):
            score += 2
        if 'stadium' in title.lower() or 'arena' in title.lower() or 'circuit' in title.lower():
            score += 2
        candidates.append((score, thumb))
    if not candidates:
        return None
    candidates.sort(key=lambda row: row[0], reverse=True)
    return candidates[0][1]


def _commons_venue_photo(query: str, *, context_parts: tuple[str, ...]) -> str | None:
    query = (query or '').strip()
    if len(query) < 3:
        return None
    try:
        response = _SESSION.get(
            'https://commons.wikimedia.org/w/api.php',
            params={
                'action': 'query',
                'generator': 'search',
                'gsrsearch': query,
                'gsrnamespace': 6,
                'gsrlimit': 12,
                'prop': 'imageinfo',
                'iiprop': 'url',
                'iiurlwidth': 1600,
                'format': 'json',
            },
            timeout=25,
        )
        response.raise_for_status()
        payload = response.json()
    except Exception:
        return None
    pages = (payload.get('query') or {}).get('pages') or {}
    ctx = ' '.join(context_parts)
    candidates: list[tuple[int, str]] = []
    for page in sorted(pages.values(), key=lambda p: int(p.get('index', 0) or 0)):
        title = (page.get('title') or '').replace('File:', '', 1).strip()
        if not _title_ok_for_venue_card(title, *context_parts):
            continue
        info = (page.get('imageinfo') or [{}])[0]
        url = (info.get('thumburl') or info.get('url') or '').strip()
        if not url or _is_poor_bg_url(url):
            continue
        if ctx and not _matches_image_context(title, url, ctx):
            continue
        score = 1
        tl = title.lower()
        if any(word in tl for word in ('stadium', 'arena', 'circuit', 'court', 'centre')):
            score += 2
        candidates.append((score, url))
    if not candidates:
        return None
    candidates.sort(key=lambda row: row[0], reverse=True)
    return candidates[0][1]


def _venue_search_labels(venue: Venue) -> list[str]:
    raw = (venue.name or '').strip()
    clean = _clean_venue_name(raw)
    labels: list[str] = []
    parent = _venue_parent_search_name(raw)
    if parent:
        labels.append(parent)
    alias = _VENUE_ALIASES.get(_alias_key(raw))
    if alias:
        labels.append(alias)
    base_paren = re.sub(r'\s*\([^)]*\)\s*', ' ', raw).strip()
    for candidate in (clean, raw, base_paren):
        if candidate and candidate not in labels:
            labels.append(candidate)
    return labels


def _venue_context_parts(venue: Venue) -> tuple[str, ...]:
    parts = [p for p in _venue_search_labels(venue) if p]
    if venue.city_name:
        parts.append(venue.city_name.strip())
    if venue.country_name:
        parts.append(venue.country_name.strip())
    return tuple(dict.fromkeys(parts))


def _title_ok_for_place_card(title: str, place_name: str) -> bool:
    text = (title or '').strip()
    if not text:
        return False
    if _POOR_PLACE_CARD_TITLE_RE.search(text):
        return False
    name = _normalize_match_text(_strip_events_suffix(place_name))
    blob = _normalize_match_text(text)
    if name and len(name) >= 3 and name in blob:
        return True
    return bool(_GOOD_PLACE_CARD_TITLE_RE.search(text))


def _wikipedia_place_thumbnail(query: str, *, place_name: str, limit: int = 8) -> str | None:
    query = (query or '').strip()
    place_name = _strip_events_suffix(place_name)
    if len(query) < 3:
        return None
    try:
        response = _SESSION.get(
            'https://en.wikipedia.org/w/api.php',
            params={
                'action': 'query',
                'generator': 'search',
                'gsrsearch': query,
                'gsrlimit': max(1, min(limit, 10)),
                'prop': 'pageimages|info',
                'inprop': 'url',
                'piprop': 'thumbnail',
                'pithumbsize': 1600,
                'format': 'json',
            },
            timeout=25,
        )
        response.raise_for_status()
        payload = response.json()
    except Exception:
        return None
    pages = (payload.get('query') or {}).get('pages') or {}
    candidates: list[tuple[int, str]] = []
    for page in sorted(pages.values(), key=lambda p: int(p.get('index', 0))):
        title = (page.get('title') or '').strip()
        if not _title_ok_for_place_card(title, place_name):
            continue
        thumb = (page.get('thumbnail') or {}).get('source')
        if not thumb or _is_poor_bg_url(thumb):
            continue
        if not _matches_image_context(title, thumb, place_name):
            continue
        score = 0
        tl = title.lower()
        if _normalize_match_text(place_name) in _normalize_match_text(title):
            score += 3
        if any(word in tl for word in ('skyline', 'cityscape', 'panorama', 'landmark', 'aerial')):
            score += 2
        if thumb.lower().endswith('.jpg') or '.jpg' in thumb.lower():
            score += 1
        candidates.append((score, thumb))
    if not candidates:
        return None
    candidates.sort(key=lambda row: row[0], reverse=True)
    return candidates[0][1]


def _wikipedia_photo_for_place(place_name: str, *, kind: str) -> str | None:
    name = _strip_events_suffix(place_name)
    if len(name) < 2:
        return None
    direct_titles: list[str] = []
    for query in (name, f'{name} city' if kind == 'city' else name):
        direct_titles.extend(_wikipedia_opensearch_titles(query))
    direct_titles.append(name)
    seen: set[str] = set()
    ordered: list[str] = []
    for title in direct_titles:
        key = title.lower()
        if key in seen:
            continue
        seen.add(key)
        ordered.append(title)
    url = _wikipedia_direct_page_thumbnail(*ordered, stadium_name='', city_name=name)
    if url:
        return url

    queries: tuple[str, ...]
    if kind == 'country':
        queries = (
            f'{name} landscape',
            f'{name} tourism',
            f'{name} landmark',
            name,
        )
    else:
        queries = (
            f'{name} skyline',
            f'{name} cityscape',
            f'{name} downtown',
            f'{name} city',
            name,
        )
    for query in queries:
        url = _wikipedia_place_thumbnail(query, place_name=name)
        if url:
            return url
    return None


def is_poor_place_card_url(url: str) -> bool:
    return is_poor_event_bg_url(url)


def _should_skip_existing(
    existing: str,
    library_path: str,
    *,
    force: bool,
    locked: bool = False,
) -> bool:
    if force or locked:
        return False
    existing = (existing or '').strip()
    if not existing or is_poor_place_card_url(existing):
        return False
    if library_media_for_site_path(library_path):
        return True
    return False


def resolve_venue_card_source_url(venue: Venue) -> str | None:
    name = (venue.name or '').strip()
    if _is_skippable_venue_name(name):
        return None
    city = (venue.city_name or '').strip()
    country = (venue.country_name or '').strip()
    context = _venue_context_parts(venue)
    labels = _venue_search_labels(venue)

    for label in labels:
        url = _wikipedia_photo_for_venue(label, city_name=city)
        if url:
            return url
        url = _commons_stadium_photo(label, city_name=city)
        if url:
            return url

    queries: list[str] = []
    for label in labels:
        queries.extend(
            [
                label,
                f'{label} stadium',
                f'{label} arena',
                f'{label} tennis court',
                f'{label} circuit',
                f'{label} {city}'.strip(),
                f'{label} {country}'.strip(),
            ]
        )
    seen_q: set[str] = set()
    for query in queries:
        key = query.lower()
        if not query or key in seen_q:
            continue
        seen_q.add(key)
        url = _wikipedia_venue_thumbnail_relaxed(query, context_parts=context)
        if url:
            return url
        url = _commons_venue_photo(query, context_parts=context)
        if url:
            return url
        url = _wikipedia_place_thumbnail(query, place_name=labels[0] if labels else name)
        if url:
            return url

    for label in labels:
        titles = _wikipedia_opensearch_titles(label)
        titles.append(label)
        url = _wikipedia_direct_page_thumbnail(*titles, stadium_name=label, city_name=city)
        if url:
            return url

    photo = (venue.image or '').strip()
    if photo and not is_poor_place_card_url(photo):
        return photo
    return None


def resolve_city_card_source_url(city: City) -> str | None:
    existing = (city.image or '').strip()
    if existing and not is_poor_place_card_url(existing):
        return existing
    return _wikipedia_photo_for_place(city.name, kind='city')


def resolve_country_card_source_url(country: Country) -> str | None:
    existing = (country.image or '').strip()
    if existing and not is_poor_place_card_url(existing):
        return existing
    return _wikipedia_photo_for_place(country.name, kind='country')


def venue_card_library_path(venue_id: str, ext: str = '.jpg') -> str:
    safe = re.sub(r'[^a-zA-Z0-9_-]+', '-', (venue_id or '').strip())[:200]
    ext = ext if ext.startswith('.') else f'.{ext}'
    return f'venues/cards/{safe or "venue"}{ext}'


def city_card_library_path(slug: str, ext: str = '.jpg') -> str:
    safe = re.sub(r'[^a-zA-Z0-9_-]+', '-', (slug or '').strip())[:200]
    ext = ext if ext.startswith('.') else f'.{ext}'
    return f'cities/cards/{safe or "city"}{ext}'


def country_card_library_path(slug: str, ext: str = '.jpg') -> str:
    safe = re.sub(r'[^a-zA-Z0-9_-]+', '-', (slug or '').strip())[:200]
    ext = ext if ext.startswith('.') else f'.{ext}'
    return f'countries/cards/{safe or "country"}{ext}'


def _import_catalog_image(
    *,
    library_path: str,
    source_url: str,
    alt_text: str,
    force: bool,
    update_model,
) -> str | None:
    source_url = (source_url or '').strip()
    if not source_url:
        return None

    lib_asset = library_media_for_site_path(library_path)
    if lib_asset and not force:
        url = asset_public_url(lib_asset, None)
        if url:
            update_model(url)
            return url

    downloaded = _download_image(source_url)
    if not downloaded:
        return None
    content, content_type = downloaded
    ext = mimetypes.guess_extension(content_type) or '.jpg'
    if ext == '.jpe':
        ext = '.jpg'
    base = library_path.rsplit('.', 1)[0]
    library_path = f'{base}{ext}'

    tmp = writable_staging_dir('tmp-place-cards') / f'{slugify(alt_text)[:80] or "place"}{ext}'
    tmp.write_bytes(content)
    try:
        asset, _created = import_site_image_file(
            tmp,
            library_path,
            force=True,
            alt_text=alt_text[:255],
        )
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass

    public_url = asset_public_url(asset, None)
    if not public_url:
        uploaded = SimpleUploadedFile(
            name=tmp.name,
            content=content,
            content_type=content_type,
        )
        from cms.media_assets import persist_cms_media

        asset = persist_cms_media(
            uploaded,
            seo_filename=slugify(alt_text)[:120],
            alt_text=alt_text[:255],
        )
        asset.library_path = library_path
        asset.save(update_fields=['library_path', 'updated_at'])
        public_url = asset_public_url(asset, None)

    if public_url:
        update_model(public_url)
    return public_url


def import_venue_card_to_cms(venue: Venue, source_url: str, *, force: bool = False) -> str | None:
    library_path = venue_card_library_path(venue.venue_id)
    if _should_skip_existing(venue.bg_image or '', library_path, force=force):
        return (venue.bg_image or '').strip()

    def _save(url: str) -> None:
        Venue.objects.filter(pk=venue.pk).update(bg_image=url)
        venue.bg_image = url

    label = (venue.name or venue.venue_id)[:255]
    return _import_catalog_image(
        library_path=library_path,
        source_url=source_url,
        alt_text=f'{label} stadium card',
        force=force,
        update_model=_save,
    )


def import_city_card_to_cms(city: City, source_url: str, *, force: bool = False) -> str | None:
    library_path = city_card_library_path(city.slug)
    if _should_skip_existing(
        city.image or '',
        library_path,
        force=force,
        locked=bool(city.image_locked),
    ):
        return (city.image or '').strip()

    def _save(url: str) -> None:
        City.objects.filter(pk=city.pk).update(image=url)
        city.image = url

    label = _strip_events_suffix(city.name)[:255]
    return _import_catalog_image(
        library_path=library_path,
        source_url=source_url,
        alt_text=f'{label} city card',
        force=force,
        update_model=_save,
    )


def import_country_card_to_cms(country: Country, source_url: str, *, force: bool = False) -> str | None:
    library_path = country_card_library_path(country.slug)
    if _should_skip_existing(
        country.image or '',
        library_path,
        force=force,
        locked=bool(country.image_locked),
    ):
        return (country.image or '').strip()

    def _save(url: str) -> None:
        Country.objects.filter(pk=country.pk).update(image=url)
        country.image = url

    label = _strip_events_suffix(country.name)[:255]
    return _import_catalog_image(
        library_path=library_path,
        source_url=source_url,
        alt_text=f'{label} country card',
        force=force,
        update_model=_save,
    )


def scrape_pause_seconds() -> float:
    """Light throttle for Wikipedia / Commons."""
    return 0.15


def pause_between_scrapes() -> None:
    time.sleep(scrape_pause_seconds())
