"""Default card photos for football and music events that have no image."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile

from cms.models import EventDefaultImage

logger = logging.getLogger(__name__)

CACHE_KEY = 'event-default-image-urls'
BUNDLED_DIR = Path(__file__).resolve().parent / 'seed_assets' / 'default_event_images'

DEFAULTS = {
    'football': {
        'label': 'Football',
        'alt': 'Football event',
        'filename': 'football.jpg',
        'help': 'Used when a football event has no photo.',
    },
    'music': {
        'label': 'Music and concerts',
        'alt': 'Music and concert event',
        'filename': 'music.jpg',
        'help': 'Used when a music or concert event has no photo.',
    },
}

_MUSIC = re.compile(r'\b(music|concerts?|shows?|festivals?|gigs?)\b', re.I)
_FOOTBALL = re.compile(r'\b(football|soccer)\b', re.I)


def event_image_kind(event) -> str:
    """Return ``football``, ``music``, or ``''`` from the event's category text."""
    parent = (getattr(event, 'parent_category_name', '') or '').strip()
    kind = _kind_in(parent)
    if kind:
        return kind
    category = getattr(event, 'category', None)
    names = [
        getattr(event, 'category_name', ''),
        getattr(event, 'subcategory_name', ''),
        getattr(event, 'event_type', ''),
        getattr(event, 'tournament_name', ''),
        getattr(category, 'name', '') if category is not None else '',
    ]
    parent_row = getattr(category, 'parent', None) if category is not None else None
    if parent_row is not None:
        names.append(getattr(parent_row, 'name', ''))
    return _kind_in(' '.join(part or '' for part in names))


def is_card_photo(url: str) -> bool:
    """A usable event photo. Seat-map SVGs are not card images."""
    value = (url or '').strip()
    if not value:
        return False
    path = value.lower().split('?', 1)[0].split('#', 1)[0]
    return not path.endswith('.svg')


def event_own_image(event) -> str:
    """Photo saved on the event. Empty when none is set."""
    for name in ('bg_image', 'team_image_a', 'team_image_b'):
        value = (getattr(event, name, '') or '').strip()
        if is_card_photo(value):
            return value
    return ''


def event_fallback_image(event) -> str:
    """Stored default for this event's kind. Does not upload."""
    kind = event_image_kind(event)
    if not kind:
        return ''
    return stored_default_urls().get(kind, '')


def event_display_image(event, urls: dict[str, str] | None = None) -> str:
    """Own image when one is set, otherwise the football or music default."""
    own = event_own_image(event)
    if own:
        return own
    kind = event_image_kind(event)
    if not kind:
        return ''
    lookup = urls if urls is not None else stored_default_urls()
    return lookup.get(kind, '')


def stored_default_urls() -> dict[str, str]:
    from cms.public_cache import _request_memo
    memo = _request_memo.get()
    if memo is not None and CACHE_KEY in memo:
        return dict(memo[CACHE_KEY])
    cached = cache.get(CACHE_KEY)
    if not isinstance(cached, dict):
        rows = dict(EventDefaultImage.objects.values_list('key', 'image_url'))
        cached = {key: (rows.get(key) or '').strip() for key in DEFAULTS}
        cache.set(CACHE_KEY, cached, 300)
    if memo is not None:
        memo[CACHE_KEY] = cached
    return dict(cached)


def _forget_request_urls():
    from cms.public_cache import _request_memo
    memo = _request_memo.get()
    if memo is not None:
        memo.pop(CACHE_KEY, None)


def ensure_default_images(request=None) -> list[EventDefaultImage]:
    """Upload the bundled photos once, then return the two saved rows."""
    rows = []
    for key, spec in DEFAULTS.items():
        row, _created = EventDefaultImage.objects.get_or_create(
            key=key, defaults={'label': spec['label']},
        )
        if not (row.image_url or '').strip():
            row.image_url = _upload_bundled(key, request)
            row.label = spec['label']
            row.save(update_fields=['image_url', 'label', 'updated_at'])
        rows.append(row)
    _remember([row for row in rows])
    return rows


def replace_default_image(key: str, upload, request=None) -> EventDefaultImage:
    from cms.media_assets import save_cms_media
    from cms.public_cache import bump_public_cache

    spec = DEFAULTS[key]
    url = save_cms_media(
        upload,
        user=getattr(request, 'user', None),
        request=request,
        seo_filename=f'default-{key}-event',
        alt_text=spec['alt'],
    )
    row, _created = EventDefaultImage.objects.update_or_create(
        key=key, defaults={'label': spec['label'], 'image_url': url},
    )
    cache.delete(CACHE_KEY)
    _forget_request_urls()
    bump_public_cache()
    return row


def assign_display_images(events) -> None:
    """Set ``display_image`` on each event. Seeds the bucket when a default is still empty."""
    urls = stored_default_urls()
    if any(not urls.get(key) for key in DEFAULTS):
        try:
            ensure_default_images()
            urls = stored_default_urls()
        except Exception:
            logger.exception('Could not store default event images')
    for event in events:
        event.display_image = event_display_image(event, urls)


def _kind_in(text: str) -> str:
    if _MUSIC.search(text or ''):
        return 'music'
    if _FOOTBALL.search(text or ''):
        return 'football'
    return ''


def _remember(rows: list[EventDefaultImage]) -> None:
    urls = {key: '' for key in DEFAULTS}
    for row in rows:
        if row.key in urls:
            urls[row.key] = (row.image_url or '').strip()
    cache.set(CACHE_KEY, urls, 300)
    _forget_request_urls()


def _upload_bundled(key: str, request=None) -> str:
    from cms.media_assets import save_cms_media

    spec = DEFAULTS[key]
    path = BUNDLED_DIR / spec['filename']
    upload = SimpleUploadedFile(spec['filename'], path.read_bytes(), content_type='image/jpeg')
    return save_cms_media(
        upload,
        request=request,
        seo_filename=f'default-{key}-event',
        alt_text=spec['alt'],
    )
