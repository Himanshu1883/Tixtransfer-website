"""Resolve and import event card background images from the public web."""

from __future__ import annotations

import mimetypes
import re
import tempfile
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Iterable
from urllib.parse import unquote, urlparse

import requests
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils.text import slugify

from api.models import Event
from cms.media_assets import asset_public_url, import_site_image_file, library_media_for_site_path
from cms.site_image_catalog import images_root, manifest_maps

_SESSION = requests.Session()
_SESSION.headers.update(
    {
        'User-Agent': '1boxoffice-cms/1.0 (+https://1boxoffice.vercel.app/)',
        'Accept': 'image/*,*/*;q=0.8',
    }
)

_CREST_HOST = re.compile(r'crests\.football-data\.org', re.I)
_POOR_PATH_MARKERS = (
    '/stadium/maps/',
    '/maps/user-uploads/',
    'seatmap',
    'seating-chart',
    'seating_chart',
    'seating-map',
    '-svg-',
    'stadium-svg',
    'lineup',
    'formation',
    'tactical',
    'diagram',
    'rugby',
    'woodcut',
    'filigree',
    'umbro',
)

# Wikimedia page / file titles that are never suitable card backgrounds.
_POOR_TITLE_RE = re.compile(
    r'rugby|american football|diagram|lineup|line-up|tactical|formation|'
    r'woodcut|filigree|jersey|kit\b|logo\b|crest|coat of arms|umbro|'
    r'screenshot|manuscript|illustration|painting\b|map\b|seat map|'
    r'playing field layout|squad\b|roster\b|logo\b|crest|badge|emblem|'
    r'gymnasium|station\b|metrocar|1911\b|1948',
    re.I,
)
_GOOD_TITLE_RE = re.compile(
    r'stadium|arena|ground|football|soccer|pitch|match|cup|league|'
    r'\bfc\b|f\.c\.|fans|crowd|goal|derby|champions',
    re.I,
)


def _url_path_lower(url: str) -> str:
    return unquote(urlparse((url or '').strip()).path or '').lower()


def is_poor_event_bg_url(url: str) -> bool:
    """True for crests, seating SVG maps, and other unsuitable card backgrounds."""
    text = (url or '').strip().lower()
    if not text:
        return True
    if _CREST_HOST.search(text):
        return True
    path = _url_path_lower(text)
    if path.endswith('.svg') or path.endswith('.gif'):
        return True
    if any(marker in text for marker in _POOR_PATH_MARKERS):
        return True
    for marker in (
        'logo_',
        '/logo',
        'crest',
        'badge',
        'emblem',
        'gymnasium',
        'metrocar',
        'football-data.org',
        'bundesarchiv',
        '/1948',
        'bangladesh',
        'wmark',
        'watermark',
    ):
        if marker in text:
            return True
    if '/teams/' in text and path.endswith('.png'):
        return True
    if path.endswith('.png') and any(x in text for x in ('logo', 'crest', 'badge', 'emblem')):
        return True
    return False


def _is_poor_bg_url(url: str) -> bool:
    return is_poor_event_bg_url(url)


_CONTEXT_STOP = frozenset(
    {
        'stade',
        'stadium',
        'stadion',
        'arena',
        'park',
        'road',
        'the',
        'des',
        'du',
        'de',
        'le',
        'la',
        'les',
        'estadio',
        'ground',
        'football',
        'club',
        'fc',
        'sc',
        'sco',
        'ac',
        'aj',
        'cf',
        'vs',
        'parc',
    }
)


def _normalize_match_text(text: str) -> str:
    folded = unicodedata.normalize('NFD', (text or '').strip())
    return ''.join(ch for ch in folded if unicodedata.category(ch) != 'Mn').lower()


def _significant_context_tokens(*parts: str) -> set[str]:
    tokens: set[str] = set()
    for part in parts:
        for raw in re.findall(r'[a-zA-Z0-9]+', _normalize_match_text(part)):
            if len(raw) < 3 or raw in _CONTEXT_STOP:
                continue
            tokens.add(raw)
    return tokens


def _token_in_blob(token: str, blob: str) -> bool:
    if len(token) >= 5:
        return token in blob
    return bool(re.search(rf'(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])', blob))


def _matches_image_context(title: str, url: str, *context_parts: str) -> bool:
    tokens = _significant_context_tokens(*context_parts)
    if not tokens:
        return True
    hay = _normalize_match_text(f'{title} {url}')
    return any(_token_in_blob(token, hay) for token in tokens)


def _thumb_matches_venue_or_city(title: str, url: str, stadium_name: str, city_name: str) -> bool:
    """When we know the venue, the file name must relate to the stadium or host city."""
    stadium = (stadium_name or '').strip()
    city = (city_name or '').strip()
    if not stadium and not city:
        return True
    return _matches_image_context(title, url, stadium, city)


def _acceptable_match_action_thumb(
    title: str,
    url: str,
    *,
    home_team: str,
    away_team: str,
    stadium_name: str,
    city_name: str,
) -> bool:
    if _thumb_matches_venue_or_city(title, url, stadium_name, city_name):
        return True
    blob = _normalize_match_text(f'{title} {url}')
    if not _matches_image_context('', url, home_team, away_team):
        return False
    action_markers = ('stadium', 'stade', 'arena', 'ground', 'match', ' vs ', '_v_', '-v-')
    return any(marker in blob for marker in action_markers)


def _wikipedia_opensearch_titles(query: str, *, limit: int = 5) -> list[str]:
    query = (query or '').strip()
    if len(query) < 3:
        return []
    try:
        response = _SESSION.get(
            'https://en.wikipedia.org/w/api.php',
            params={
                'action': 'opensearch',
                'search': query,
                'limit': max(1, min(limit, 10)),
                'format': 'json',
            },
            timeout=25,
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError, IndexError, TypeError):
        return []
    if not isinstance(payload, list) or len(payload) < 2:
        return []
    titles = payload[1]
    return [str(title).strip() for title in titles if str(title).strip()]


def _wikipedia_direct_page_thumbnail(
    *page_titles: str,
    stadium_name: str = '',
    city_name: str = '',
) -> str | None:
    titles = [t.strip() for t in page_titles if (t or '').strip()]
    if not titles:
        return None
    try:
        response = _SESSION.get(
            'https://en.wikipedia.org/w/api.php',
            params={
                'action': 'query',
                'titles': '|'.join(titles),
                'prop': 'pageimages',
                'piprop': 'thumbnail',
                'pithumbsize': 1600,
                'format': 'json',
            },
            timeout=25,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException:
        return None
    pages = (payload.get('query') or {}).get('pages') or {}
    for page in pages.values():
        if int(page.get('ns', 0)) < 0:
            continue
        title = (page.get('title') or '').strip()
        thumb = (page.get('thumbnail') or {}).get('source')
        if not thumb or _is_poor_bg_url(thumb):
            continue
        if not _thumb_matches_venue_or_city(title, thumb, stadium_name, city_name):
            if not _matches_image_context(title, thumb, stadium_name, city_name):
                continue
        return thumb
    return None


def _title_ok_for_football_card(title: str, *, context: str = '') -> bool:
    """Reject decorative/historical/wiki junk; prefer stadium/match photos."""
    text = (title or '').strip()
    if not text:
        return False
    if _POOR_TITLE_RE.search(text):
        return False
    if _GOOD_TITLE_RE.search(text):
        return True
    ctx = (context or '').strip().lower()
    if ctx and ctx in text.lower():
        return True
    return False


@lru_cache(maxsize=1)
def _team_action_source_urls() -> dict[str, str]:
    """Map slugified team name → remote action/stadium photo URL (from site_images manifest)."""
    manifest_path = images_root() / 'manifest.json'
    if not manifest_path.is_file():
        return {}
    import json

    data = json.loads(manifest_path.read_text(encoding='utf-8'))
    out: dict[str, str] = {}
    for entry in data.get('entries', []):
        dest = (entry.get('dest') or '').replace('\\', '/')
        source = (entry.get('source') or '').strip()
        if not dest or not source or _is_poor_bg_url(source):
            continue
        if dest.startswith('teams/action-') and dest.endswith('.jpg'):
            slug = dest[len('teams/action-') : -len('.jpg')]
            out[slug] = source
        label = (entry.get('label') or '').strip()
        if ' on-pitch' in label.lower() and source:
            team = label.split(' on-pitch')[0].split(' on-')[0].strip()
            if team:
                out[slugify(team)[:120]] = source
    return out


def _slug_candidates(name: str) -> Iterable[str]:
    base = slugify((name or '').strip())[:120]
    if not base:
        return ()
    yield base
    # Common football suffixes in feed names
    for suffix in ('-fc', '-cf', '-united', '-city'):
        if base.endswith(suffix):
            yield base[: -len(suffix)]


def _manifest_url_for_team(name: str) -> str | None:
    actions = _team_action_source_urls()
    for slug in _slug_candidates(name):
        hit = actions.get(slug)
        if hit:
            return hit
    return None


def _wikipedia_thumbnail(
    query: str,
    *,
    limit: int = 8,
    title_context: str = '',
    match_context: str = '',
    stadium_name: str = '',
    city_name: str = '',
    away_team: str = '',
    venue_only: bool = False,
) -> str | None:
    query = (query or '').strip()
    if len(query) < 3:
        return None
    stadium = (stadium_name or '').strip()
    city = (city_name or '').strip()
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
    except requests.RequestException:
        return None
    pages = (payload.get('query') or {}).get('pages') or {}
    candidates: list[tuple[int, str]] = []
    for page in sorted(pages.values(), key=lambda p: int(p.get('index', 0))):
        title = (page.get('title') or '').strip()
        if not _title_ok_for_football_card(title, context=title_context or query):
            continue
        thumb = (page.get('thumbnail') or {}).get('source')
        if not thumb or _is_poor_bg_url(thumb):
            continue
        ctx = match_context or title_context or query
        if not _matches_image_context(title, thumb, ctx):
            continue
        if venue_only or stadium:
            if not _thumb_matches_venue_or_city(title, thumb, stadium, city):
                continue
        elif title_context:
            if not _acceptable_match_action_thumb(
                title,
                thumb,
                home_team=title_context,
                away_team=away_team,
                stadium_name=stadium,
                city_name=city,
            ):
                continue
        score = 0
        tl = title.lower()
        if 'stadium' in tl or 'arena' in tl or 'ground' in tl:
            score += 3
        if title_context and title_context.lower() in tl:
            score += 2
        if thumb.lower().endswith('.jpg') or '.jpg' in thumb.lower():
            score += 1
        candidates.append((score, thumb))
    if not candidates:
        return None
    candidates.sort(key=lambda row: row[0], reverse=True)
    return candidates[0][1]


def _wikipedia_photo_for_team(
    team_name: str,
    *,
    city_name: str = '',
    stadium_name: str = '',
    away_team: str = '',
) -> str | None:
    name = (team_name or '').strip()
    if len(name) < 2:
        return None
    queries = (
        f'{name} F.C. stadium',
        f'{name} football club stadium',
        f'{name} football team stadium',
        f'{name} home stadium',
    )
    match_ctx = f'{name} {away_team} {city_name} {stadium_name}'.strip()
    for query in queries:
        url = _wikipedia_thumbnail(
            query,
            title_context=name,
            match_context=match_ctx,
            stadium_name=stadium_name,
            city_name=city_name,
            away_team=away_team,
        )
        if url:
            return url
    return None


def _wikipedia_photo_for_venue(stadium_name: str, *, city_name: str = '') -> str | None:
    name = (stadium_name or '').strip()
    if len(name) < 3:
        return None
    city = (city_name or '').strip()
    direct_titles: list[str] = []
    for query in (name, f'{name} {city}'.strip()):
        direct_titles.extend(_wikipedia_opensearch_titles(query))
    direct_titles.append(name)
    if city:
        direct_titles.append(f'{name} ({city})')
    seen_titles: set[str] = set()
    ordered_titles: list[str] = []
    for title in direct_titles:
        key = title.lower()
        if key in seen_titles:
            continue
        seen_titles.add(key)
        ordered_titles.append(title)
    url = _wikipedia_direct_page_thumbnail(*ordered_titles, stadium_name=name, city_name=city)
    if url:
        return url
    match_ctx = f'{name} {city}'.strip()
    for query in (f'{name} football stadium', f'{name} stadium', name):
        url = _wikipedia_thumbnail(
            query,
            title_context=name,
            match_context=match_ctx,
            stadium_name=name,
            city_name=city,
            venue_only=True,
        )
        if url:
            return url
    return None


def _commons_file_search(
    query: str,
    *,
    limit: int = 8,
    title_context: str = '',
    match_context: str = '',
    stadium_name: str = '',
    city_name: str = '',
) -> str | None:
    """Wikimedia Commons file search — stadium / club photos only."""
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
                'gsrlimit': max(1, min(limit, 12)),
                'prop': 'imageinfo',
                'iiprop': 'url',
                'iiurlwidth': 1600,
                'format': 'json',
            },
            timeout=25,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException:
        return None
    pages = (payload.get('query') or {}).get('pages') or {}
    ctx = match_context or title_context or query
    stadium = (stadium_name or '').strip()
    candidates: list[tuple[int, str]] = []
    for page in sorted(pages.values(), key=lambda p: int(p.get('index', 0) or 0)):
        title = (page.get('title') or '').replace('File:', '', 1).strip()
        if not _title_ok_for_football_card(title, context=title_context or query):
            continue
        info = (page.get('imageinfo') or [{}])[0]
        url = (info.get('thumburl') or info.get('url') or '').strip()
        if not url or _is_poor_bg_url(url):
            continue
        if not _matches_image_context(title, url, ctx):
            continue
        if stadium and not _thumb_matches_venue_or_city(title, url, stadium, city_name):
            continue
        score = 1
        tl = title.lower()
        if 'stadium' in tl or 'arena' in tl:
            score += 2
        if '.jpg' in url.lower():
            score += 1
        candidates.append((score, url))
    if not candidates:
        return None
    candidates.sort(key=lambda row: row[0], reverse=True)
    return candidates[0][1]


def _commons_stadium_photo(stadium_name: str, team_name: str = '', *, city_name: str = '') -> str | None:
    stadium = (stadium_name or '').strip()
    if len(stadium) < 3:
        return None
    team = (team_name or '').strip()
    queries = (
        f'{stadium} football stadium',
        f'{stadium} stadium',
        f'{team} stadium football' if team else '',
    )
    for query in queries:
        if not query:
            continue
        url = _commons_file_search(
            query,
            title_context=stadium,
            match_context=f'{stadium} {team} {city_name}'.strip(),
            stadium_name=stadium,
            city_name=city_name,
        )
        if url:
            return url
    return None


def resolve_event_bg_source_url(event: Event) -> str | None:
    """
    Pick a remote image URL for this event's card background (no download).
    Order: venue/stadium → team action manifest → Wikipedia team/venue → Commons stadium → feed stadium photo.
    """
    home = (event.team_name_a or '').strip()
    away = (event.team_name_b or '').strip()
    stadium_name = (event.stadium_name or '').strip()
    city_name = (getattr(event, 'city_name', None) or '').strip()

    if stadium_name:
        url = _wikipedia_photo_for_venue(stadium_name, city_name=city_name)
        if url:
            return url
        url = _commons_stadium_photo(stadium_name, home, city_name=city_name)
        if url:
            return url

    for name in (home, away):
        if not name:
            continue
        url = _manifest_url_for_team(name)
        if url:
            return url

    ambiguous_city = bool(city_name) and len(_significant_context_tokens(city_name)) <= 1 and len((city_name or '')) <= 5
    if not ambiguous_city:
        for name in (home, away):
            if not name:
                continue
            url = _wikipedia_photo_for_team(
                name,
                city_name=city_name,
                stadium_name=stadium_name,
                away_team=away if name == home else home,
            )
            if url:
                return url

    stadium = (event.stadium_image or '').strip()
    if stadium and not _is_poor_bg_url(stadium):
        return stadium

    for field in ('team_image_a', 'team_image_b', 'team_image'):
        raw = (getattr(event, field, None) or '').strip()
        if raw and not _is_poor_bg_url(raw):
            return raw

    performer = getattr(event, 'performer_a', None) or getattr(event, 'performer_b', None)
    if performer is not None:
        perf_name = (getattr(performer, 'name', None) or getattr(performer, 'performer_name', None) or '').strip()
        if perf_name:
            for query in (f'{perf_name} live concert', perf_name):
                url = _wikipedia_thumbnail(query)
                if url:
                    return url

    if event.tournament_name:
        url = _wikipedia_thumbnail(f'{event.tournament_name} football')
        if url:
            return url
    return None


def _download_image(url: str) -> tuple[bytes, str] | None:
    if _is_poor_bg_url(url):
        return None
    try:
        response = _SESSION.get(url, timeout=60, allow_redirects=True)
        response.raise_for_status()
    except requests.RequestException:
        return None
    content = response.content
    if len(content) < 512:
        return None
    content_type = (response.headers.get('content-type') or '').split(';')[0].strip().lower()
    if not content_type.startswith('image/'):
        guessed = mimetypes.guess_type(url)[0]
        content_type = guessed or 'image/jpeg'
    if content_type == 'image/svg+xml' or _url_path_lower(url).endswith('.svg'):
        return None
    return content, content_type


def writable_staging_dir(name: str) -> Path:
    """Temp folder inside the API repo (or system temp). Never /var/www/html/site_images."""
    candidates = [
        Path(settings.BASE_DIR).resolve() / name,
        Path(tempfile.gettempdir()) / f'1box-cms-{name}',
    ]
    for path in candidates:
        try:
            path.mkdir(parents=True, exist_ok=True)
            probe = path / '.write-test'
            probe.write_text('ok', encoding='utf-8')
            probe.unlink(missing_ok=True)
            return path
        except OSError:
            continue
    raise OSError(f'No writable staging directory for {name}')


def event_bg_library_path(event_id: str) -> str:
    safe = re.sub(r'[^a-zA-Z0-9_-]+', '-', (event_id or '').strip())[:200]
    return f'events/bg/{safe or "event"}.jpg'


def import_event_bg_to_cms(
    event: Event,
    source_url: str,
    *,
    force: bool = False,
) -> str | None:
    """Download, upload to CMS media (S3), set ``event.bg_image``; return public URL."""
    source_url = (source_url or '').strip()
    if not source_url:
        return None

    library_path = event_bg_library_path(event.event_id)
    if not force and (event.bg_image or '').strip():
        return (event.bg_image or '').strip()

    existing = library_media_for_site_path(library_path)
    if existing and not force:
        url = asset_public_url(existing, None)
        if url and not (event.bg_image or '').strip():
            Event.objects.filter(pk=event.pk).update(bg_image=url)
        return url or None

    downloaded = _download_image(source_url)
    if not downloaded:
        return None
    content, content_type = downloaded
    ext = mimetypes.guess_extension(content_type) or '.jpg'
    if ext == '.jpe':
        ext = '.jpg'
    library_path = event_bg_library_path(event.event_id)
    if not library_path.endswith(ext):
        library_path = library_path.rsplit('.', 1)[0] + ext

    tmp = writable_staging_dir('tmp-event-bg') / f'{event.event_id}{ext}'
    tmp.write_bytes(content)
    try:
        asset, _created = import_site_image_file(
            tmp,
            library_path,
            force=True,
            alt_text=(event.match_name or event.event_id)[:255],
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
            seo_filename=slugify(event.match_name or event.event_id)[:120],
            alt_text=(event.match_name or '')[:255],
        )
        asset.library_path = library_path
        asset.save(update_fields=['library_path', 'updated_at'])
        public_url = asset_public_url(asset, None)

    if public_url:
        Event.objects.filter(pk=event.pk).update(bg_image=public_url)
        event.bg_image = public_url
    return public_url
