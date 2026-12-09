"""Public CMS API response cache (version-bumped invalidation)."""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable

from django.conf import settings
from django.core.cache import cache

from cms.locale import DEFAULT_LOCALE
from cms.models import SitePage

VERSION_KEY = 'cms:public:version:v1'
CONTENT_VERSION_KEY = 'cms:content:version:v1'
logger = logging.getLogger(__name__)
CATALOG_INDEX_PREFIX = 'cms:public:catalog:v'
PAGE_PAYLOAD_VERSION = 'cms-v40-public-catalog-titles'  # Short, versioned keys stay within Memcached's 250-byte limit.

# Per-request memo for directory entity grids (avoids building twice per response).
_directory_entities_ctx: ContextVar[dict[str, list[dict[str, Any]]] | None] = ContextVar(
    'cms_directory_entities',
    default=None,
)

_defer_directory_grid: ContextVar[bool] = ContextVar(
    'cms_defer_directory_grid',
    default=False,
)


def public_cache_ttl() -> int:
    return int(getattr(settings, 'CMS_PUBLIC_API_CACHE_TTL', 120))


def catalog_index_ttl() -> int:
    return int(getattr(settings, 'CMS_CATALOG_INDEX_CACHE_TTL', 120))


def _version_cache():
    # LocMem payloads are fast, but invalidation must reach every Gunicorn worker.
    # Use a shared revision file on single-host installs without Redis.
    if settings.CACHES['default']['BACKEND'].endswith('LocMemCache'):
        from django.core.cache.backends.filebased import FileBasedCache
        import hashlib
        import tempfile
        from pathlib import Path
        identity = hashlib.sha256(str(settings.BASE_DIR).encode()).hexdigest()[:16]
        path = getattr(settings, 'CMS_CACHE_REVISION_DIR', str(Path(tempfile.gettempdir()) / ('1box-cms-revision-' + identity)))
        return FileBasedCache(path, {'TIMEOUT': None})
    return cache


def cache_version() -> int:
    batch = _invalidation_batch.get()
    if batch is not None and batch['version'] is not None:
        return batch['version']
    memo = _request_memo.get()
    if memo is not None and 'cache_revision' in memo:
        return memo['cache_revision']
    revision = _version_cache()
    version = revision.get(VERSION_KEY)
    if version is None:
        # add avoids resetting a revision concurrently created by another worker.
        revision.add(VERSION_KEY, 1, None)
        version = revision.get(VERSION_KEY, 1)
    if memo is not None:
        memo['cache_revision'] = int(version)
    return int(version)


_invalidation_batch = ContextVar('cms_invalidation_batch', default=None)


def _inventory_only(scope):
    return bool(scope and scope.get('inventory') and not (
        scope.get('all') or scope.get('menus') or scope.get('pages')))


def content_cache_version() -> int:
    """Revision for content-only projections; ticket stock cannot change these."""
    batch = _invalidation_batch.get()
    if batch is not None and batch['version'] is not None and not _inventory_only(batch['scope']):
        return batch['version']
    memo = _request_memo.get()
    if memo is not None and 'content_cache_revision' in memo:
        return memo['content_cache_revision']
    revision = _version_cache()
    version = revision.get(CONTENT_VERSION_KEY)
    if version is None:
        revision.add(CONTENT_VERSION_KEY, 1, None)
        version = revision.get(CONTENT_VERSION_KEY, 1)
    if memo is not None:
        memo['content_cache_revision'] = int(version)
    return int(version)


def _store_cache_revision(version, scope):
    import logging
    import sys
    caller = sys._getframe(1)
    logging.getLogger('cms.cache_bumps').info(
        'catalog_revision_write version=%s caller=%s:%s function=%s inventory_only=%s',
        version, caller.f_code.co_filename, caller.f_lineno, caller.f_code.co_name,
        _inventory_only(scope))
    revision = _version_cache()
    if not _inventory_only(scope):
        # Publish sources first: a reader seeing the new response revision must
        # never build that response from a still-old content projection.
        revision.set(CONTENT_VERSION_KEY, version, None)
    revision.set(VERSION_KEY, version, None)
    memo = _request_memo.get()
    if memo is not None:
        memo.pop('cache_revision', None)
        if not _inventory_only(scope):
            memo.pop('content_cache_revision', None)


def _combine_scope(target, source):
    target['inventory'] = target.get('inventory', False) or bool(source.get('inventory'))
    target['all'] = target.get('all', False) or bool(source.get('all'))
    target['menus'] = target.get('menus', False) or bool(source.get('menus'))
    pages = target.setdefault('pages', [])
    for incoming in source.get('pages') or []:
        keys = sorted(set(incoming.get('keys') or []))
        existing = next((page for page in pages if page['keys'] == keys), None)
        if existing is None:
            pages.append({'keys': keys, 'paths': list(dict.fromkeys(incoming.get('paths') or []))})
        else:
            existing['paths'] = list(dict.fromkeys([*existing['paths'], *(incoming.get('paths') or [])]))


def _publish_cache_revision(version, scope):
    try:
        _store_cache_revision(version, scope)
    except (ConnectionError, TimeoutError, OSError) as exc:
        logger.exception('CMS content saved, but cache revision publication failed')
        _schedule_storefront_revalidate(scope)
        return False
    except Exception as exc:
        from redis.exceptions import RedisError
        if not isinstance(exc, RedisError):
            raise
        logger.exception('CMS content saved, but Redis cache revision publication failed')
        _schedule_storefront_revalidate(scope)
        return False
    _schedule_storefront_revalidate(scope)
    return True


def reset_storefront_cache() -> bool:
    """Expire the catalog inputs and rotate all revisioned public responses."""
    import time
    from redis.exceptions import RedisError
    try:
        clear_stable_catalog_blobs()
    except (RedisError, OSError):
        logger.exception('Unable to clear cached catalog data')
        return False
    return _publish_cache_revision(time.time_ns(), {'all': True})


@contextmanager
def batch_public_cache_invalidation(*, defer_catalog=False):
    """Merge committed changes within one admin request; never publish rolled-back writes."""
    existing = _invalidation_batch.get()
    if existing is not None:
        yield existing
        return
    state = {'version': None, 'scope': {'all': False, 'menus': False, 'pages': []},
             'defer_catalog': defer_catalog, 'catalog_dirty': False}
    token = _invalidation_batch.set(state)
    try:
        yield state
    finally:
        _invalidation_batch.reset(token)
        if state['catalog_dirty']:
            clear_stable_catalog_blobs()
        if state['version'] is not None:
            state['publication_failed'] = not _publish_cache_revision(state['version'], state['scope'])


# Stock / price changes come from live ticket checks, i.e. from ordinary visitor traffic, many
# times a minute. Each one used to rotate both the public cache version and the inventory wire
# version, so the cached menus, route table and page structures were thrown away every few
# seconds and every Gunicorn thread rebuilt them at once (CPU pinned, 20-30 s queues).
# Inventory-driven rotations now happen at most once per CMS_INVENTORY_BUMP_INTERVAL (60 s): the first change
# applies at once, later ones in the window are applied together when it ends. Edits from the
# admin (any non-inventory scope) still rotate immediately.
def inventory_bump_interval() -> int:
    """Seconds between inventory-driven rotations; 0 rotates on every change (no throttle)."""
    return int(getattr(settings, 'CMS_INVENTORY_BUMP_INTERVAL', 60))


INVENTORY_WIRE_KEY = 'cms:inventory:wire-version'
_inventory_timers: dict[str, threading.Timer] = {}
_inventory_timer_lock = threading.Lock()


def _rotate_public_version() -> None:
    # Legacy rotation callers must also leave page/content revisions alone.
    _rotate_wire_version()


def _rotate_wire_version() -> None:
    import time
    cache.set(INVENTORY_WIRE_KEY, time.time_ns(), None)


_INVENTORY_ROTATIONS = {'public': _rotate_public_version, 'wire': _rotate_wire_version}


def _inventory_rotation_keys(name: str) -> tuple[str, str]:
    return f'cms:inventory-rotation:{name}:lock', f'cms:inventory-rotation:{name}:pending'


def _try_inventory_rotation(name: str) -> bool:
    """Rotate now unless an inventory rotation of this kind ran within the interval."""
    lock, pending = _inventory_rotation_keys(name)
    revision = _version_cache()
    interval = inventory_bump_interval()
    if interval <= 0:
        _INVENTORY_ROTATIONS[name]()
        return True
    if not revision.add(lock, 1, interval):
        return False
    revision.delete(pending)
    _INVENTORY_ROTATIONS[name]()
    return True


def rotate_for_inventory(name: str) -> None:
    """Throttled rotation of 'public' (cache_version) or 'wire' (inventory wire version)."""
    try:
        if _try_inventory_rotation(name):
            return
        _version_cache().set(_inventory_rotation_keys(name)[1], 1, inventory_bump_interval() * 5)
    except Exception:  # noqa: BLE001 - never break a ticket check over a cache rotation
        logger.exception('inventory cache rotation failed')
        return
    _schedule_inventory_rotation(name)


def _schedule_inventory_rotation(name: str) -> None:
    with _inventory_timer_lock:
        if name in _inventory_timers:
            return
        timer = threading.Timer(inventory_bump_interval(), _run_pending_inventory_rotation, args=(name,))
        timer.daemon = True
        _inventory_timers[name] = timer
    timer.start()


def _run_pending_inventory_rotation(name: str) -> None:
    with _inventory_timer_lock:
        _inventory_timers.pop(name, None)
    try:
        if not _version_cache().get(_inventory_rotation_keys(name)[1]):
            return  # another worker already applied it
        if _try_inventory_rotation(name):
            return
    except Exception:  # noqa: BLE001
        logger.exception('pending inventory cache rotation failed')
        return
    _schedule_inventory_rotation(name)  # the window was taken again meanwhile: try at its end


def bump_public_cache(scope: dict | None = None) -> None:
    """Invalidate after commit, once per admin request; commands keep immediate behavior."""
    import time
    import sys
    import logging
    from django.db import transaction
    caller = sys._getframe(1)
    logging.getLogger('cms.cache_bumps').info(
        'catalog_bump_requested caller=%s:%s function=%s inventory_only=%s batched=%s',
        caller.f_code.co_filename, caller.f_lineno, caller.f_code.co_name,
        _inventory_only(scope), _invalidation_batch.get() is not None)
    if _inventory_only(scope):
        transaction.on_commit(lambda: rotate_for_inventory('wire'))
        return
    def committed():
        scope_value = scope or {'all': True}
        batch = _invalidation_batch.get()
        version = time.time_ns()
        if batch is None:
            _publish_cache_revision(version, scope_value)
        else:
            batch['version'] = version
            _combine_scope(batch['scope'], scope_value)
        memo = _request_memo.get()
        if memo is not None:
            memo.pop('cache_revision', None)
    if _invalidation_batch.get() is None:
        # Keep immediate revision changes for existing API/command callers; notification
        # still waits for commit. Signal callers already register their own commit hook.
        _store_cache_revision(time.time_ns(), scope or {'all': True})
        memo = _request_memo.get()
        if memo is not None:
            memo.pop('cache_revision', None)
        transaction.on_commit(lambda: _schedule_storefront_revalidate(scope or {'all': True}))
    else:
        transaction.on_commit(committed)


# Storefront notification: changes within REVALIDATE_DELAY seconds share one call, so bulk work
# (catalog syncs, imports) doesn't send hundreds of requests.
REVALIDATE_DELAY = 0.5
_revalidate_lock = threading.Lock()
_revalidate_timer: threading.Timer | None = None
# What changed since the last notification (merged until the timer sends it).
_pending_scope: dict = {'all': False, 'menus': False, 'pages': []}


def _merge_scope(scope: dict) -> None:
    _pending_scope['inventory'] = _pending_scope.get('inventory', False) or bool(scope.get('inventory'))
    _pending_scope['all'] = _pending_scope['all'] or bool(scope.get('all'))
    _pending_scope['menus'] = _pending_scope['menus'] or bool(scope.get('menus'))
    seen = {tuple(page['keys']) for page in _pending_scope['pages']}
    for page in scope.get('pages') or []:
        if tuple(page['keys']) not in seen:
            _pending_scope['pages'].append(page)
            seen.add(tuple(page['keys']))


def _schedule_storefront_revalidate(scope: dict | None = None) -> None:
    global _revalidate_timer
    if not getattr(settings, 'REVALIDATE_SECRET', ''):
        return
    with _revalidate_lock:
        _merge_scope(scope or {'all': True})
        if _revalidate_timer is not None:
            return
        # Not a daemon thread: a management command that ends right after a save still sends it.
        _revalidate_timer = threading.Timer(REVALIDATE_DELAY, _notify_storefront)
        _revalidate_timer.start()


def _notify_storefront() -> None:
    global _revalidate_timer, _pending_scope
    import json
    import urllib.request
    with _revalidate_lock:
        _revalidate_timer = None
        scope, _pending_scope = _pending_scope, {'all': False, 'menus': False, 'pages': []}
    from cms.cache_invalidation import _scope_memo
    _scope_memo.clear()  # pages may be renamed later; the next burst works scopes out afresh
    # A long burst (e.g. an import touching hundreds of pages) is simply "everything".
    if len(scope['pages']) > 50:
        scope = {'all': True, 'menus': scope['menus'], 'pages': []}
    request = urllib.request.Request(
        settings.FRONTEND_REVALIDATE_URL,
        data=json.dumps({'scope': scope}).encode(),
        method='POST',
        # A named user agent: Cloudflare's bot protection blocks Python's default
        # ("Python-urllib/3.x") when the call goes through the public site address.
        headers={
            'x-revalidate-secret': settings.REVALIDATE_SECRET,
            'Content-Type': 'application/json',
            'User-Agent': '1BoxOffice-CMS/1.0 (+storefront revalidate)',
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            response.read()
    except Exception as exc:  # The storefront refreshes on its own within a minute.
        logger.warning('Storefront revalidate call to %s failed: %s', settings.FRONTEND_REVALIDATE_URL, exc)


def directory_entities_context() -> ContextVar[dict[str, list[dict[str, Any]]] | None]:
    return _directory_entities_ctx


def defer_directory_grid() -> ContextVar[bool]:
    return _defer_directory_grid


def defer_tournament_directory_grid() -> ContextVar[bool]:
    """Backward-compatible alias."""
    return _defer_directory_grid


def _page_payload_key(slug: str, locale: str) -> str:
    return f'cms:public:page:{PAGE_PAYLOAD_VERSION}:c{content_cache_version()}:{hashlib.sha256(slug.encode()).hexdigest()}:{locale}'


def get_cached_page_payload(slug: str, locale: str) -> dict[str, Any] | None:
    from cms.cache_runtime import read
    entry, _ = read(_page_payload_key(slug, locale) + ':swr-v1', 'page')
    return entry['value'] if entry and entry['expires'] > time.time() else None


def set_cached_page_payload(slug: str, locale: str, payload: dict[str, Any]) -> None:
    from cms.cache_runtime import local_set
    ttl = max(600, public_cache_ttl())
    entry = {'until': time.time() + ttl, 'expires': time.time() + ttl + 1800, 'value': payload}
    key = _page_payload_key(slug, locale) + ':swr-v1'
    cache.set(key, entry, ttl + 1800)
    local_set(key, entry, ttl + 1800)


def catalog_index_key(name: str) -> str:
    return f'{CATALOG_INDEX_PREFIX}{cache_version()}:{hashlib.sha256(name.encode()).hexdigest()}'


def get_cached_catalog_index(name: str) -> list[dict[str, Any]] | None:
    value = cache.get(catalog_index_key(name))
    return value if isinstance(value, list) else None


def set_cached_catalog_index(name: str, rows: list[dict[str, Any]]) -> None:
    cache.set(catalog_index_key(name), rows, catalog_index_ttl())


def get_cached_catalog_blob(name: str) -> Any | None:
    key = catalog_index_key(name)
    memo = _request_memo.get()
    if memo is not None and ('catalog_blob', key) in memo:
        from copy import deepcopy
        return deepcopy(memo[('catalog_blob', key)])
    return cache.get(key)


def set_cached_catalog_blob(name: str, value: Any) -> None:
    key = catalog_index_key(name)
    memo = _request_memo.get()
    if memo is not None:
        from copy import deepcopy
        memo[('catalog_blob', key)] = deepcopy(value)
    cache.set(key, value, catalog_index_ttl())


# Catalog scans (upcoming events, etc.) do not depend on CMS copy edits. Keeping them off the
# public version means saving a section does not force a fresh database scan on the next request.
STABLE_CATALOG_TTL = 600
_STABLE_CATALOG_PREFIX = 'cms:stable-catalog:v1:'
_STABLE_CATALOG_INDEX = 'cms:stable-catalog:index'


def stable_catalog_key(name: str) -> str:
    return f'{_STABLE_CATALOG_PREFIX}{hashlib.sha256(name.encode()).hexdigest()}'


def get_stable_catalog_blob(name: str) -> Any | None:
    return cache.get(stable_catalog_key(name))


def set_stable_catalog_blob(name: str, value: Any) -> None:
    cache.set(stable_catalog_key(name), value, STABLE_CATALOG_TTL)
    index = list(cache.get(_STABLE_CATALOG_INDEX) or [])
    if name not in index:
        index.append(name)
        cache.set(_STABLE_CATALOG_INDEX, index, STABLE_CATALOG_TTL)


def clear_stable_catalog_blobs() -> None:
    """Drop scanned catalog snapshots after the catalog tables themselves change."""
    batch = _invalidation_batch.get()
    if batch is not None and batch.get('defer_catalog'):
        batch['catalog_dirty'] = True
        return
    index = list(cache.get(_STABLE_CATALOG_INDEX) or [])
    cache.delete_many([stable_catalog_key(name) for name in index] + [_STABLE_CATALOG_INDEX])


def serialize_public_page(
    page: SitePage,
    *,
    locale: str = DEFAULT_LOCALE,
    include_hidden: bool = False,
    admin_preview: bool = False,
    refresh_inventory: bool = True,
) -> dict[str, Any]:
    """Serialize a storefront page; cache published responses without admin overrides."""
    from cms.services import serialize_page

    if include_hidden or admin_preview or not page.is_published:
        return serialize_page(
            page,
            include_hidden=include_hidden,
            locale=locale,
            admin_preview=admin_preview,
        )
    from cms.cache_runtime import get_or_build
    slug = page.slug
    payload = get_or_build(_page_payload_key(slug, locale),
        lambda: serialize_page(page, locale=locale), layer='page',
        fresh=max(600, public_cache_ttl()), stale=1800, min_fresh=600)
    if refresh_inventory:
        from api.services.event_inventory import refresh_payload_inventory
        return refresh_payload_inventory(payload)
    return payload


def with_directory_entity_cache(build: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    token = _directory_entities_ctx.set({})
    try:
        return build()
    finally:
        _directory_entities_ctx.reset(token)


# Reuse materialized catalog rows only during this serialization, never across edits.
_request_memo = ContextVar('cms_request_memo', default=None)

_fill_guard = threading.Lock()
_fills: dict[str, list] = {}


@contextmanager
def cache_fill_lock(key: str, *, enabled=True, timeout=1.0):
    """Shared lease for legacy callers; no uncoordinated rebuild on timeout."""
    if not enabled:
        yield
        return
    import time
    from cms.cache_runtime import lease, CacheBusy
    deadline = time.monotonic() + 8
    while True:
        with lease(key) as acquired:
            if acquired:
                yield
                return
        if time.monotonic() >= deadline:
            raise CacheBusy()
        time.sleep(.05)


def with_cms_request_memo(function):
    from functools import wraps
    @wraps(function)
    def wrapped(*args, **kwargs):
        if _request_memo.get() is not None:
            return function(*args, **kwargs)
        token = _request_memo.set({})
        try:
            return function(*args, **kwargs)
        finally:
            _request_memo.reset(token)
    return wrapped


def memoize_catalog_rows(function):
    from functools import wraps
    @wraps(function)
    def wrapped(*args, **kwargs):
        memo = _request_memo.get()
        if memo is None:
            return function(*args, **kwargs)
        key = (function, args, tuple(sorted(kwargs.items())))
        if key not in memo:
            memo[key] = function(*args, **kwargs)
        return memo[key]
    return wrapped


def metadata_request_identity(request, locale):
    """Only inputs used by SEO/media builders; query order and tracking flags are irrelevant."""
    from cms.seo_routes import normalize_path
    path = normalize_path(request.query_params.get('path', '/'))
    return f'{request.build_absolute_uri("/")}:{locale}:{path}'
