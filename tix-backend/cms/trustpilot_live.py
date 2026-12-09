"""Trustpilot's live rating and review count for public copy.

CMS text still carries the figures it was written with ("Trustpilot 4.6★", "Rated 4.0 / 5", a
review count of 330). Every public response is rewritten with Trustpilot's current figures, so the
copy never goes out of date and nobody has to edit it by hand.

Source: the same public TrustBox data the site's Trustpilot widgets read (their ids and tokens are
in the topbar page's ``trustpilot_widgets`` setting). The figures are cached for an hour. If
Trustpilot cannot be reached, the last good figures are used, then ``FALLBACK``.

Editors can also put ``{{trustpilot_score}}`` and ``{{trustpilot_reviews}}`` in any CMS text.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import urllib.parse
import urllib.request
from typing import Any

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

PROFILE_URL = 'https://www.trustpilot.com/review/www.1boxoffice.com'
# Last figures read from Trustpilot; shown only until the first successful lookup.
FALLBACK = {'score': 3.8, 'reviews': 337}

_DATA_URL = 'https://widget.trustpilot.com/trustbox-data/'
# The public "Micro Combo" embed installed by migration 0079: used when the CMS has no widget set.
_DEFAULT_EMBED = {
    'data-template-id': '5419b6ffb0d04a076446a9af',
    'data-businessunit-id': '5a83f9a5313a1a00014ccc43',
    'data-token': '7e0f6be2-466f-444d-b362-0ca3523b0079',
    'data-locale': 'en-US',
}
_FRESH_KEY = 'cms:trustpilot:stats:v1'
_LAST_GOOD_KEY = 'cms:trustpilot:last-good:v1'
_LOCK_KEY = 'cms:trustpilot:refresh-lock:v1'
_FRESH_TTL = 60 * 60
_FAILED_TTL = 5 * 60
_LAST_GOOD_TTL = 60 * 60 * 24 * 30
_TIMEOUT = 3


# --- Reading the live figures -------------------------------------------------------------------

def _embeds() -> list[dict[str, str]]:
    """Widget settings to try, the CMS's own first, then the built-in one."""
    found: list[dict[str, str]] = []
    try:
        from cms.models import SitePage
        for page in SitePage.objects.filter(page_type='topbar'):
            widgets = ((page.extra or {}).get('trustpilot_widgets') or {}).get('widgets') or {}
            for name in ('header_2', 'checkout_side', 'home_banner', *widgets):
                attributes = (widgets.get(name) or {}).get('attributes') or {}
                if all(isinstance(attributes.get(key), str) and attributes[key]
                       for key in ('data-template-id', 'data-businessunit-id', 'data-token')):
                    found.append({**_DEFAULT_EMBED, **{k: v for k, v in attributes.items() if isinstance(v, str)}})
    except Exception:  # The built-in embed still works without the database.
        logger.warning('Could not read the Trustpilot widget settings', exc_info=True)
    found.append(dict(_DEFAULT_EMBED))
    unique, seen = [], set()
    for embed in found:
        key = (embed['data-template-id'], embed['data-businessunit-id'], embed['data-token'])
        if key not in seen:
            seen.add(key)
            unique.append(embed)
    return unique[:4]


def _fetch_remote(embed: dict[str, str]) -> dict[str, Any] | None:
    query = urllib.parse.urlencode({
        'businessUnitId': embed['data-businessunit-id'], 'locale': embed.get('data-locale', 'en-US'),
        'templateId': embed['data-template-id'], 'token': embed['data-token'],
    })
    request = urllib.request.Request(
        f"{_DATA_URL}{embed['data-template-id']}?{query}",
        headers={'User-Agent': '1BoxOffice-CMS/1.0 (+trustpilot stats)', 'Accept': 'application/json'})
    with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:
        data = json.loads(response.read(500_000))
    unit = data.get('businessUnit') or data.get('businessEntity') or {}
    count = unit.get('numberOfReviews')
    reviews = count.get('total') if isinstance(count, dict) else count
    score, reviews = float(unit['trustScore']), int(reviews)
    if not (1.0 <= score <= 5.0 and reviews >= 1):
        return None
    return {'score': round(score, 1), 'reviews': reviews, 'live': True}


def _refresh_in_thread() -> None:
    try:
        _refresh()
    finally:
        from django.db import connection
        connection.close()  # a background thread must not keep its database connection open


def _refresh() -> dict[str, Any]:
    """Ask Trustpilot (once at a time) and cache the answer; never raises."""
    last_good = cache.get(_LAST_GOOD_KEY)
    if not cache.add(_LOCK_KEY, 1, 30):  # another worker or thread is already asking
        return last_good or {**FALLBACK, 'live': False}
    try:
        for embed in _embeds():
            try:
                value = _fetch_remote(embed)
            except Exception as exc:
                logger.warning('Trustpilot lookup failed: %s', exc)
                continue
            if value:
                cache.set(_FRESH_KEY, value, _FRESH_TTL)
                cache.set(_LAST_GOOD_KEY, value, _LAST_GOOD_TTL)
                return value
        fallback = last_good or {**FALLBACK, 'live': False}
        cache.set(_FRESH_KEY, fallback, _FAILED_TTL)  # do not retry on every request
        return fallback
    finally:
        cache.delete(_LOCK_KEY)


def stats() -> dict[str, Any]:
    """``{'score': 3.8, 'reviews': 337, 'live': True}``: cached; refreshed in the background."""
    if not getattr(settings, 'TRUSTPILOT_LIVE_STATS', True):
        return {**FALLBACK, 'live': False}
    fresh = cache.get(_FRESH_KEY)
    if fresh:
        return fresh
    last_good = cache.get(_LAST_GOOD_KEY)
    if last_good:  # serve the previous figures now; update them without making this request wait
        threading.Thread(target=_refresh_in_thread, name='trustpilot-refresh', daemon=True).start()
        return last_good
    return _refresh()


def public_stats() -> dict[str, Any]:
    value = stats()
    return {'score': value['score'], 'reviews': value['reviews'], 'url': PROFILE_URL}


# --- Rewriting public copy ----------------------------------------------------------------------

_TRUSTPILOT = r'(?:Trustpilot|تراست\s*بايلوت|ترست\s*بايلوت|تروست\s*بايلوت)'
_NUMBER = r'\d(?:[.,]\d)?'
# The homepage badge, "Trustpilot 4.6★", and its Arabic form: only when that is the whole label
# (a sentence such as "5★ reviews on Trustpilot" is not our rating).
_BADGE = re.compile(rf'^\s*Trustpilot\s*{_NUMBER}\s*★\s*$', re.I)
_BADGE_AR = re.compile(rf'^(?P<lead>\s*تقييم\s*)(?P<score>{_NUMBER})(?P<tail>\s*★\s*على\s*{_TRUSTPILOT}\s*)$')
# "Rated 4.0 / 5" and "Rated 4/5 on Trustpilot": only when that is the whole label.
_RATED = re.compile(
    rf'^(?P<lead>\s*(?:Rated|التقييم|تقييم)\s*)(?P<score>{_NUMBER})(?P<tail>\s*/\s*5'
    rf'(?:\s+(?:on\s+{_TRUSTPILOT}|على\s+{_TRUSTPILOT}))?\s*)$', re.I)
# 1BoxOffice's own sentence only ("1BoxOffice holds a 4.1 Trustpilot score from 330 reviews").
# Other companies' scores in comparison articles are left alone.
_OWN_EN = re.compile(
    rf'(?P<lead>\b1BoxOffice\b[^.\d]{{0,40}}?)(?P<score>{_NUMBER})'
    rf'(?P<mid>\s+Trustpilot\s+(?:score|rating)\s+(?:from|based\s+on)\s+)(?P<count>\d[\d,]*)', re.I)
_OWN_AR = re.compile(
    rf'(?P<lead>1BoxOffice[^\d]{{0,30}})(?P<score>{_NUMBER})'
    rf'(?P<mid>\s*(?:على|في)?\s*{_TRUSTPILOT}\s*من\s*)(?P<count>\d[\d,]*)')
_PLACEHOLDER = re.compile(r'\{\{\s*trustpilot_(score|rating|reviews|review_count)\s*\}\}', re.I)
_ARABIC_BADGE = 'تقييم {score}★ على تراست بايلوت'


def _score_text(value: dict[str, Any]) -> str:
    return f"{value['score']:.1f}"


def _reviews_text(value: dict[str, Any]) -> str:
    return f"{value['reviews']:,}"


def _rewrite_text(text: str, get: Any, locale: str) -> str:
    if '★' not in text and 'rustpilot' not in text and 'بايلوت' not in text and '{{' not in text \
            and not text.lstrip().startswith(('Rated', 'التقييم', 'تقييم')):
        return text
    original = text
    if '{{' in text:
        text = _PLACEHOLDER.sub(lambda m: _reviews_text(get()) if m.group(1).lower() in ('reviews', 'review_count')
                                else _score_text(get()), text)
    if _RATED.match(text):
        text = _RATED.sub(lambda m: f"{m.group('lead')}{_score_text(get())}{m.group('tail')}", text)
    if '★' in text:
        if _BADGE.match(text):
            return _ARABIC_BADGE.format(score=_score_text(get())) if locale == 'ar' \
                else f'Trustpilot {_score_text(get())}★'
        if _BADGE_AR.match(text):
            text = _BADGE_AR.sub(lambda m: f"{m.group('lead')}{_score_text(get())}{m.group('tail')}", text)
    for own in (_OWN_EN, _OWN_AR):
        text = own.sub(lambda m: f"{m.group('lead')}{_score_text(get())}{m.group('mid')}{_reviews_text(get())}", text)
    return text if text != original else original


def _has_trustpilot_source(row: dict[str, Any]) -> bool:
    return any(isinstance(row.get(key), str) and 'trustpilot' in row[key].lower()
               for key in ('source', 'review_source', 'cta_href'))


def _rewrite(value: Any, get: Any, locale: str) -> Any:
    """Copy-on-write: unchanged branches are returned as they are."""
    if isinstance(value, str):
        return _rewrite_text(value, get, locale)
    if isinstance(value, list):
        rewritten = [_rewrite(child, get, locale) for child in value]
        return rewritten if any(new is not old for new, old in zip(rewritten, value)) else value
    if isinstance(value, dict):
        changes = {}
        for key, child in value.items():
            new = _rewrite(child, get, locale)
            if new is not child:
                changes[key] = new
        # The aggregate rating of a Trustpilot reviews block (never a single review's own stars).
        if 'review_count' in value and _has_trustpilot_source(value):
            live = get()
            for key, number in (('rating', live['score']), ('review_count', live['reviews'])):
                if key in value:
                    changes[key] = (f'{number:.1f}' if key == 'rating' else str(number)) \
                        if isinstance(value[key], str) else number
        if 'trustpilot_rating' in value:
            changes['trustpilot_rating'] = _score_text(get()) if isinstance(value['trustpilot_rating'], str) \
                else get()['score']
        changes = {key: new for key, new in changes.items() if new != value.get(key)}
        return {**value, **changes} if changes else value
    return value


def apply_live_trustpilot(payload: Any, locale: str = 'en') -> Any:
    """``payload`` with every Trustpilot rating and review count replaced by the live figures."""
    cached: list[dict[str, Any]] = []

    def get() -> dict[str, Any]:  # looked up only when a figure is actually found
        if not cached:
            cached.append(stats())
        return cached[0]

    try:
        return _rewrite(payload, get, locale)
    except Exception:  # A rating lookup must never break a page.
        logger.exception('Could not apply the live Trustpilot figures')
        return payload
