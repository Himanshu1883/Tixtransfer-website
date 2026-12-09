"""Canonical concert category links; artist/event paths are intentionally untouched."""
from urllib.parse import urlsplit, urlunsplit
from functools import lru_cache


@lru_cache(maxsize=4096)
def canonical_music_href(href):
    value = (href or '').strip()
    parsed = urlsplit(value)
    if parsed.netloc and parsed.hostname not in {'localhost', '127.0.0.1', '1boxoffice.com', 'www.1boxoffice.com', 'sandbox.1boxoffice.com', '1boxoffice.vercel.app'}:
        return href
    path = parsed.path.rstrip('/')
    locale = ''
    for candidate in ('en', 'ar'):
        if path.startswith('/' + candidate + '/'):
            locale = '/' + candidate
            path = path[len(locale):]
            break
    roots = ('/music-and-show-tickets', '/music-show-tickets', '/music-tickets', '/categories/music')
    aliases = {'/concert', '/concert-tickets-new', '/categories/concert', '/categories/concert-tickets'}
    aliases.update(root + '/' + slug for root in roots for slug in ('concert', 'concert-tickets', 'music-concert'))
    category_hash = path in roots and parsed.fragment in ('concert', 'concert-tickets')
    if path not in aliases and not category_hash:
        return href
    return urlunsplit(('', '', locale + '/concert-tickets', parsed.query, '' if category_hash else parsed.fragment))


def canonical_music_links(value):
    if isinstance(value, dict):
        return {key: canonical_music_links(item) for key, item in value.items()}
    if isinstance(value, list):
        return [canonical_music_links(item) for item in value]
    if isinstance(value, str) and value.startswith(('/', 'http://', 'https://')):
        return canonical_music_href(value)
    return value


def performer_ticket_slug(slug):
    stem = (slug or '').strip('/').removesuffix('-tickets')
    return stem + '-tickets' if stem else ''


def normalize_music_catalog_cards(payload):
    """Expose supplier music tournaments as performers without changing storage IDs."""
    from api.models import Tournament
    from cms.pages.music_category_pages import categories
    from cms.catalog.event_counts import apply_card_event_count
    from cms.pages.entity_storefront_href import resolve_tournament_storefront_href

    ids = set()

    def collect(value):
        if isinstance(value, dict):
            extra = value.get('extra') or {}
            if extra.get('entity_type') == 'tournament' and extra.get('entity_id'):
                ids.add(str(extra['entity_id']))
            for child in value.values():
                collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)

    collect(payload)
    if not ids:
        return payload
    rows = list(Tournament.objects.filter(tournament_id__in=ids, category__in=categories()))
    if not rows:
        return payload
    hrefs = {row.tournament_id: resolve_tournament_storefront_href(row) for row in rows}

    def patch(value):
        if isinstance(value, list):
            return [patch(child) for child in value]
        if not isinstance(value, dict):
            return value
        result = {key: patch(child) for key, child in value.items()}
        extra = result.get('extra') or {}
        cid = str(extra.get('entity_id') or '')
        if extra.get('entity_type') == 'tournament' and cid in hrefs:
            result['extra'] = {**extra, 'entity_type': 'performer'}
            result['href'] = hrefs[cid]
            result['slug'] = hrefs[cid].strip('/').split('/')[-1]
            result['icon'] = 'mic'
            result = apply_card_event_count(result, extra.get('event_count', result.get('event_count', 0)), unit='event')
        return result

    return patch(payload)
