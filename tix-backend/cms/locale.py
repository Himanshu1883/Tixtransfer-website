from __future__ import annotations

from django.core.cache import cache
from django.http import HttpRequest

DEFAULT_LOCALE = 'en'
LOCALE_ARABIC = 'ar'
SUPPORTED_LOCALES = frozenset({DEFAULT_LOCALE, LOCALE_ARABIC})

LOCALE_QUERY_KEYS = ('lang', 'locale')
ACTIVE_LOCALES_CACHE_KEY = 'cms:site_locales:active'
ACTIVE_LOCALES_CACHE_TTL = 300


def normalize_locale(raw: str | None) -> str:
    if not raw:
        return DEFAULT_LOCALE
    code = raw.strip().lower().replace('_', '-')
    if code in ('ar', 'ar-sa', 'ar-ae', 'arabic'):
        return LOCALE_ARABIC
    if code.startswith('ar-'):
        return LOCALE_ARABIC
    if code in ('en', 'en-us', 'en-gb', 'english'):
        return DEFAULT_LOCALE
    if code.startswith('en-'):
        return DEFAULT_LOCALE
    return code.split('-', 1)[0] if code else DEFAULT_LOCALE


def _fallback_locales() -> tuple[tuple[str, str, str, bool], ...]:
    return (
        (DEFAULT_LOCALE, 'English', 'ltr', True),
        (LOCALE_ARABIC, 'العربية', 'rtl', False),
    )


def _cached_active_locales() -> tuple[tuple[str, str, str, bool], ...]:
    from redis.exceptions import RedisError
    cache_available = True
    try:
        cached = cache.get(ACTIVE_LOCALES_CACHE_KEY)
    except (RedisError, OSError):
        cached, cache_available = None, False
    if cached is not None:
        return cached
    from cms.models import SiteLocale

    rows = list(
        SiteLocale.objects.filter(is_active=True).order_by('sort_order', 'code').values_list(
            'code', 'label', 'direction', 'is_default'
        )
    )
    payload = tuple(rows) if rows else _fallback_locales()
    if cache_available:
        try:
            cache.set(ACTIVE_LOCALES_CACHE_KEY, payload, ACTIVE_LOCALES_CACHE_TTL)
        except (RedisError, OSError):
            pass  # Locale selection still uses current database configuration.
    return payload


def clear_locale_cache() -> None:
    cache.delete(ACTIVE_LOCALES_CACHE_KEY)


def active_locale_codes() -> frozenset[str]:
    return frozenset(code for code, *_ in _cached_active_locales())


def default_locale_code() -> str:
    for code, _label, _direction, is_default in _cached_active_locales():
        if is_default:
            return code
    return DEFAULT_LOCALE


def coerce_locale(code: str | None) -> str:
    normalized = normalize_locale(code)
    active = active_locale_codes()
    if normalized in active:
        return normalized
    return default_locale_code()


def resolve_locale(request: HttpRequest) -> str:
    """Resolve API locale from ?lang= / ?locale= only; otherwise the site default locale."""
    for key in LOCALE_QUERY_KEYS:
        value = request.GET.get(key)
        if value:
            return coerce_locale(value)
    return default_locale_code()


def text_direction(locale: str) -> str:
    for code, _label, direction, _default in _cached_active_locales():
        if code == locale:
            return direction
    return 'rtl' if locale == LOCALE_ARABIC else 'ltr'


def serialize_active_locales() -> list[dict[str, str | bool]]:
    return [
        {'code': code, 'label': label, 'direction': direction, 'is_default': is_default}
        for code, label, direction, is_default in _cached_active_locales()
    ]


def locale_switch_requested(request: HttpRequest) -> bool:
    return any(request.GET.get(key) for key in LOCALE_QUERY_KEYS)
