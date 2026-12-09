from __future__ import annotations

import logging
import time
from functools import lru_cache

from django.conf import settings
from django.utils.text import slugify

from cms.locale import DEFAULT_LOCALE, LOCALE_ARABIC
from cms.models import LocaleString

logger = logging.getLogger(__name__)

OBJECT_TYPE_CATALOG_NAME = 'catalog.name'

# Set once when the configured backend cannot run (missing package, etc.).
_translation_unavailable: str | None = None
_translation_rate_limited: bool = False
_rate_limit_warning_logged: bool = False


class TranslationRateLimited(Exception):
    """Raised when the translation API stays rate-limited after retries."""

MISSING_DEEP_TRANSLATOR = (
    'Machine translation requires deep-translator. '
    'Install it in this virtualenv: python -m pip install -r requirements.txt'
)


def translation_unavailable_reason() -> str | None:
    return _translation_unavailable


def translation_rate_limited() -> bool:
    return _translation_rate_limited


def _mark_translation_rate_limited(message: str | None = None) -> None:
    global _translation_rate_limited, _rate_limit_warning_logged
    _translation_rate_limited = True
    if _rate_limit_warning_logged:
        return
    _rate_limit_warning_logged = True
    logger.warning(
        message
        or 'Translation API rate limited; skipping further machine translation in this process.'
    )


def _mark_translation_unavailable(reason: str) -> None:
    global _translation_unavailable
    if _translation_unavailable is not None:
        return
    _translation_unavailable = reason
    logger.error(reason)


def check_translation_backend() -> None:
    """Fail fast for management commands; raises RuntimeError with a single clear message."""
    if _translation_unavailable:
        raise RuntimeError(_translation_unavailable)
    backend = getattr(settings, 'TRANSLATION_BACKEND', 'google').lower()
    if backend == 'google':
        try:
            import deep_translator  # noqa: F401
        except ImportError as exc:
            _mark_translation_unavailable(f'{MISSING_DEEP_TRANSLATOR} ({exc})')
            raise RuntimeError(_translation_unavailable) from exc
    elif backend == 'aws':
        try:
            import boto3  # noqa: F401
        except ImportError as exc:
            _mark_translation_unavailable(
                'Machine translation backend aws requires boto3. '
                'Install: python -m pip install boto3'
            )
            raise RuntimeError(_translation_unavailable) from exc


def catalog_name_slugs(text: str) -> list[str]:
    cleaned = (text or '').strip()
    if not cleaned:
        return []
    slugs = [slugify(cleaned)]
    if cleaned.endswith(' Tickets'):
        base = cleaned[: -len(' Tickets')].strip()
        if base:
            alt = slugify(base)
            if alt not in slugs:
                slugs.append(alt)
    return [slug for slug in slugs if slug]


def resolve_catalog_name(text: str, name_map: dict[str, str]) -> str | None:
    for slug in catalog_name_slugs(text):
        hit = name_map.get(slug)
        if isinstance(hit, str) and hit.strip():
            return hit
    return None


def auto_translate_enabled(locale: str) -> bool:
    if _translation_unavailable or _translation_rate_limited:
        return False
    if locale == DEFAULT_LOCALE:
        return False
    if not getattr(settings, 'AUTO_TRANSLATE_ENABLED', True):
        return False
    allowed = getattr(settings, 'AUTO_TRANSLATE_LOCALES', (LOCALE_ARABIC,))
    if isinstance(allowed, str):
        allowed = tuple(part.strip() for part in allowed.split(',') if part.strip())
    return locale in allowed


@lru_cache(maxsize=256)
def _google_translate(text: str, target: str) -> str:
    from deep_translator import GoogleTranslator

    return GoogleTranslator(source='auto', target=target).translate(text)


def _aws_translate(text: str, target: str) -> str:
    import boto3

    client = boto3.client('translate', region_name=getattr(settings, 'AWS_TRANSLATE_REGION', 'eu-west-1'))
    response = client.translate_text(
        Text=text,
        SourceLanguageCode='en',
        TargetLanguageCode=target,
    )
    return str(response['TranslatedText'])


def _target_language_code(target_locale: str) -> str:
    return 'ar' if target_locale == LOCALE_ARABIC else target_locale


def _google_translate_batch(texts: list[str], target: str) -> list[str]:
    from deep_translator import GoogleTranslator

    translator = GoogleTranslator(source='auto', target=target)
    return translator.translate_batch(texts)


def batch_translate_catalog_names(
    names: list[str],
    locale: str,
    *,
    batch_size: int = 40,
) -> dict[str, str]:
    """Translate many catalog display names; returns english -> translated for changed values."""
    if locale == DEFAULT_LOCALE or _translation_unavailable or _translation_rate_limited:
        return {}
    if not auto_translate_enabled(locale):
        return {}

    unique: list[str] = []
    seen: set[str] = set()
    for name in names:
        cleaned = (name or '').strip()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        unique.append(cleaned)
    if not unique:
        return {}

    backend = getattr(settings, 'TRANSLATION_BACKEND', 'google').lower()
    target = _target_language_code(locale)
    delay = float(getattr(settings, 'TRANSLATION_BACKFILL_DELAY', 1.0))
    chunk_size = max(1, int(batch_size))
    results: dict[str, str] = {}

    if backend == 'google':
        from deep_translator.exceptions import TooManyRequests
        from requests.exceptions import RequestException

        for chunk_index, start in enumerate(range(0, len(unique), chunk_size)):
            if chunk_index and delay:
                time.sleep(delay)
            chunk = unique[start : start + chunk_size]
            translated: list[str] | None = None
            last_exc: BaseException | None = None
            for attempt in range(3):
                try:
                    translated = _google_translate_batch(chunk, target)
                    break
                except ImportError as exc:
                    _mark_translation_unavailable(f'{MISSING_DEEP_TRANSLATOR} ({exc})')
                    return results
                except (TooManyRequests, RequestException) as exc:
                    last_exc = exc
                    if attempt < 2:
                        time.sleep(2 ** attempt)
            if translated is None:
                _mark_translation_rate_limited(
                    f'Machine translation failed ({backend}) for batch of {len(chunk)} string(s) '
                    f'after retries; aborting further API calls.'
                )
                raise TranslationRateLimited(str(last_exc) if last_exc else 'translation failed')
            for english, value in zip(chunk, translated, strict=True):
                text = (value or '').strip()
                if text and text != english:
                    results[english] = text
        return results

    for index, english in enumerate(unique):
        if index and delay:
            time.sleep(delay)
        translated = machine_translate(english, locale)
        if translated and translated != english:
            results[english] = translated
    return results


def machine_translate(text: str, target_locale: str) -> str:
    cleaned = (text or '').strip()
    if not cleaned or target_locale == DEFAULT_LOCALE:
        return cleaned
    if _translation_unavailable or _translation_rate_limited:
        return cleaned
    backend = getattr(settings, 'TRANSLATION_BACKEND', 'google').lower()
    target = _target_language_code(target_locale)
    try:
        if backend == 'aws':
            return _aws_translate(cleaned, target).strip()
        if backend == 'google':
            return _google_translate(cleaned, target).strip()
    except ImportError as exc:
        if backend == 'google':
            _mark_translation_unavailable(f'{MISSING_DEEP_TRANSLATOR} ({exc})')
        else:
            _mark_translation_unavailable(
                f'Machine translation backend {backend} is missing a dependency: {exc}'
            )
    except Exception as exc:
        from deep_translator.exceptions import TooManyRequests

        if isinstance(exc, TooManyRequests):
            _mark_translation_rate_limited(
                f'Machine translation rate limited ({backend}); skipping further API calls.'
            )
        else:
            logger.warning('Machine translation failed (%s): %s', backend, exc)
    return cleaned


def ensure_catalog_name_translation(english: str, locale: str) -> str:
    """Return Arabic (or target locale) for a catalog display name; persist in cms_locale_strings."""
    cleaned = (english or '').strip()
    if not cleaned or locale == DEFAULT_LOCALE:
        return cleaned
    object_id = slugify(cleaned)
    if not object_id:
        return cleaned
    row = LocaleString.objects.filter(
        object_type=OBJECT_TYPE_CATALOG_NAME,
        object_id=object_id,
        field_name='label',
        locale=locale,
    ).first()
    if row and row.value.strip():
        return row.value.strip()
    if not auto_translate_enabled(locale):
        return cleaned
    translated = machine_translate(cleaned, locale)
    if not translated or translated == cleaned:
        return cleaned
    LocaleString.objects.update_or_create(
        object_type=OBJECT_TYPE_CATALOG_NAME,
        object_id=object_id,
        field_name='label',
        locale=locale,
        defaults={'value': translated},
    )
    return translated


def resolve_or_translate_display_name(
    english: str,
    locale: str,
    name_map: dict[str, str],
) -> str:
    hit = resolve_catalog_name(english, name_map)
    if hit:
        return hit
    translated = ensure_catalog_name_translation(english, locale)
    if translated != english:
        for slug in catalog_name_slugs(english):
            name_map[slug] = translated
    return translated


def arabic_tickets_label(core: str) -> str:
    text = (core or '').strip()
    if not text:
        return text
    if text.startswith('تذاكر'):
        return text
    return f'تذاكر {text}'


def localize_tickets_display_label(
    english_label: str,
    locale: str,
    name_map: dict[str, str],
) -> str:
    """On-demand MT path for ticket labels (explicit fill — not request-time i18n)."""
    from cms.i18n import format_single_ticket_label, format_vs_ticket_label

    label = (english_label or '').strip()
    if not label or locale == DEFAULT_LOCALE:
        return label
    core, had_tickets = _strip_tickets_suffix(label)
    if ' vs ' in core.lower():
        parts = core.split(' vs ')
        if len(parts) == 2:
            home = resolve_or_translate_display_name(parts[0].strip(), locale, name_map)
            away = resolve_or_translate_display_name(parts[1].strip(), locale, name_map)
            return format_vs_ticket_label(locale, home, away)
    translated = resolve_or_translate_display_name(core, locale, name_map)
    if had_tickets or label.endswith(' Tickets'):
        return format_single_ticket_label(locale, translated)
    return translated


def _strip_tickets_suffix(text: str) -> tuple[str, bool]:
    cleaned = (text or '').strip()
    if cleaned.endswith(' Tickets'):
        return cleaned[: -len(' Tickets')].strip(), True
    return cleaned, False


def cache_event_label_translation(event_id: str, locale: str, value: str) -> None:
    if not event_id or not value or locale == DEFAULT_LOCALE:
        return
    LocaleString.objects.update_or_create(
        object_type='api.event',
        object_id=str(event_id),
        field_name='label',
        locale=locale,
        defaults={'value': value},
    )
