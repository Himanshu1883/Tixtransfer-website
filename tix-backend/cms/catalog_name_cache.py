"""Cache large catalogue translation maps independently of inventory invalidations."""
import threading
from collections import OrderedDict
from time import time, time_ns
from django.core.cache import cache
from django.db import connection, transaction

_lock = threading.Lock()
_REVISION = 'cms:catalog-name-map:revision'
_decoded_maps = OrderedDict()
_MAX_DECODED_MAPS = 8
_MAP_TTL = 60


def invalidate_catalog_names(sender, instance, **kwargs):
    from cms.i18n import OBJECT_TYPE_CATALOG_NAME
    if instance.object_type != OBJECT_TYPE_CATALOG_NAME:
        return
    from cms.public_cache import _version_cache, _request_memo
    def committed():
        _version_cache().set(_REVISION, time_ns(), None)
        with _lock:
            _decoded_maps.clear()
        memo = _request_memo.get()
        if memo is not None:
            memo.pop('catalog_names', None)
    transaction.on_commit(committed)


def catalog_name_map(locale, field_name):
    from cms.models import LocaleString
    from cms.i18n import OBJECT_TYPE_CATALOG_NAME
    from cms.public_cache import _version_cache, _request_memo
    def load():
        return dict(LocaleString.objects.filter(
            object_type=OBJECT_TYPE_CATALOG_NAME, locale=locale,
            field_name=field_name,
        ).order_by().values_list('object_id', 'value'))
    # Never leak an uncommitted translation into the shared cache, or hide
    # a transaction's own edits behind an older cached dictionary.
    if connection.in_atomic_block:
        return load()
    # Localisation touches the same maps for pages, sections, menus and schema.
    # The revision is checked again on each request, including other workers'
    # committed edits. Only the decoded value is reused across requests.
    memo = _request_memo.get()
    names = memo.setdefault('catalog_names', {}) if memo is not None else {}
    identity = (locale, field_name)
    if identity in names:
        return dict(names[identity])
    # A short TTL also bounds staleness for bulk updates that bypass signals.
    if 'revision' not in names:
        names['revision'] = _version_cache().get(_REVISION, 0)
    revision = names['revision']
    key = f'cms:catalog-names:v2:{revision}:{locale}:{field_name}'
    # Unpickling the large Redis dictionaries was a measured CPU hotspot.
    # Retain a bounded number of decoded maps, not copies per request. The shared
    # entry carries its original expiry so reading it in another worker cannot
    # extend the existing 60-second bound for writes that bypass signals.
    with _lock:
        local = _decoded_maps.get(identity)
        if local is not None and local[0] == key and local[1] > time():
            _decoded_maps.move_to_end(identity)
            value = local[2]
        else:
            saved = cache.get(key)
            if saved is not None and saved[0] > time():
                expires, value = saved
            else:
                value = load()
                expires = time() + _MAP_TTL
                cache.set(key, (expires, value), _MAP_TTL)
            _decoded_maps[identity] = (key, expires, value)
            _decoded_maps.move_to_end(identity)
            while len(_decoded_maps) > _MAX_DECODED_MAPS:
                _decoded_maps.popitem(last=False)
    names[identity] = value
    return dict(value)
