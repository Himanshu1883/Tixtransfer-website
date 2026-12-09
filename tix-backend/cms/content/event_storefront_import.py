"""Import an event's editorial copy from its live fixture page (www.1boxoffice.com/en/<slug>).

The live page and ours share the URL (/<tournament>-<match>-tickets). Its long-form sections
(pricing and seating tables, step guide, history, FAQs, …) become ordinary CMS sections an admin
can edit; the lists that are really catalog data (match cards, each team's fixtures, related
competitions, other home/away fixtures) stay live (see cms/pages/catalogs/event_fixture.py).
"""
from __future__ import annotations

import time
from datetime import timedelta
from typing import Any

import requests
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from api.models import Event
from cms.models import PageSection, SitePage
from cms.pages.catalogs.event_fixture import ensure_event_fixture_sections
from cms.pages.event_slug import event_storefront_slug
from cms.preserve import is_cms_preserved
from cms.content.tournament_storefront_import import extract_storefront_pack

SOURCE_ROOT = 'https://www.1boxoffice.com/en/'
CONTENT_SOURCE = '1boxoffice.com'
# Live-site sections replaced by live catalog sections or shared site components.
SKIPPED_SOURCE_KEYS = {'reviews', 'source-reviews', 'source-related-competitions'}
SKIPPED_SOURCE_PREFIXES = ('source-other-',)
# The generic sections every event page is seeded with; an imported page has richer versions.
SUPERSEDED_DEFAULT_KEYS = ('event-facts', 'related-events', 'about', 'how-to-buy', 'faqs')
EDITORIAL_FIRST_SORT = 100


class EventSourceUnavailable(Exception):
    """The live site has no fixture page (or no editorial copy) for this event."""


def event_source_url(event: Event) -> str:
    return SOURCE_ROOT + event_storefront_slug(event)


def fetch_event_storefront_pack(event: Event, *, timeout: int = 20, source_url: str | None = None) -> dict[str, Any]:
    url = source_url or event_source_url(event)
    if not url.startswith(SOURCE_ROOT):
        raise EventSourceUnavailable("Source must be the original English storefront.")
    try:
        response = requests.get(url, timeout=timeout, headers={'User-Agent': 'Mozilla/5.0'}, allow_redirects=False)
    except requests.RequestException as exc:
        raise EventSourceUnavailable(f'{url}: {exc}') from exc
    if response.is_redirect or response.status_code != 200:
        # A redirect leads to some other page (the live site sends unknown fixtures elsewhere).
        raise EventSourceUnavailable(f'{url}: HTTP {response.status_code}')
    try:
        return extract_storefront_pack(response.text, event_storefront_slug(event), url)
    except ValueError as exc:
        raise EventSourceUnavailable(f'{url}: {exc}') from exc


def _is_skipped(key: str) -> bool:
    return key in SKIPPED_SOURCE_KEYS or key.startswith(SKIPPED_SOURCE_PREFIXES)


def apply_event_storefront_pack(page: SitePage, event: Event, pack: dict[str, Any]) -> dict[str, int]:
    """Write the pack's editorial sections onto the event page. Sections an admin edited
    (``cms_preserved``) are never touched; earlier imports no longer in the pack are removed."""
    source = pack.get('source') or {}
    specs = [spec for spec in pack.get('source_sections') or [] if spec.get('key')]
    stats = {'written': 0, 'kept': 0, 'removed': 0}
    with transaction.atomic():
        if not is_cms_preserved(page.extra):
            page.seo_title = pack.get('seo_title') or page.seo_title
            page.seo_description = pack.get('seo_description') or page.seo_description
        page.extra = {**(page.extra or {}), 'event_storefront_source': source}
        page.save(update_fields=['seo_title', 'seo_description', 'extra', 'updated_at'])

        imported_keys: set[str] = set()
        editorial_index = 0
        for spec in specs:
            key = str(spec['key']).strip()
            if _is_skipped(key):
                continue
            current = page.sections.filter(key=key).first()
            imported_keys.add(key)
            if current is not None and is_cms_preserved(current.extra):
                stats['kept'] += 1
                continue
            blocks = spec.get('blocks') or []
            if key == 'hero':
                hero_extra = {**((current.extra if current else None) or {}), 'heading_tag': 'h1', 'blocks': blocks,
                              'content_source': CONTENT_SOURCE, 'source_url': source.get('url', '')}
                PageSection.objects.update_or_create(page=page, key='hero', defaults={
                    'heading': pack.get('hero_heading') or spec.get('heading') or page.title,
                    'body': spec.get('body', ''),
                    'sort_order': 10,
                    'is_visible': True,
                    'extra': hero_extra,
                })
            else:
                PageSection.objects.update_or_create(page=page, key=key, defaults={
                    'heading': spec.get('heading', ''),
                    'subheading': spec.get('subheading', ''),
                    'body': spec.get('body', ''),
                    'sort_order': EDITORIAL_FIRST_SORT + editorial_index * 10,
                    'is_visible': True,
                    'extra': {
                        'source': 'cms',
                        'layout': 'rich_text',
                        'blocks': blocks,
                        'content_source': CONTENT_SOURCE,
                        'source_url': source.get('url', ''),
                    },
                })
                editorial_index += 1
            stats['written'] += 1

        # Imported earlier but gone from the live page now (and never edited here).
        for stale in page.sections.filter(extra__content_source=CONTENT_SOURCE).exclude(key__in=imported_keys | {'hero'}):
            if not is_cms_preserved(stale.extra):
                stale.delete()
                stats['removed'] += 1

        for default in page.sections.filter(key__in=SUPERSEDED_DEFAULT_KEYS, is_visible=True).exclude(key__in=imported_keys):
            if not is_cms_preserved(default.extra):
                default.is_visible = False
                default.save(update_fields=['is_visible', 'updated_at'])
        ensure_event_fixture_sections(page, event)
    return stats


def import_event_storefront(page: SitePage, event: Event) -> dict[str, int]:
    """Fetch and apply in one go (raises EventSourceUnavailable when there is nothing to import)."""
    return apply_event_storefront_pack(page, event, fetch_event_storefront_pack(event))


# An event the live site had no fixture page for is asked again after this long.
RECHECK_AFTER = timedelta(days=7)


def import_pending_event_storefronts(
    *, limit: int = 200, delay: float = 1.0, log=None, should_stop=None
) -> dict[str, int]:
    """Import the live-site copy of upcoming events (soonest first) whose page has none yet: run
    after every catalog sync, so new fixtures fill in by themselves. A page keeps its copy once
    imported; "Reset section structure" in the dashboard clears it, and the next run re-imports.
    At most ``limit`` live-site requests per call, ``delay`` seconds apart."""
    from cms.pages.catalogs.homepage import _upcoming_events
    from cms.pages.resolve import get_or_create_published_event_page
    from cms.public_cache import bump_public_cache

    pages = {
        str((page.extra or {}).get('event_id') or ''): page
        for page in SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind='event').order_by('-pk')
    }
    cutoff = timezone.now() - RECHECK_AFTER
    stats = {'checked': 0, 'imported': 0, 'missing': 0}
    for event in _upcoming_events().iterator(chunk_size=100):
        if stats['checked'] >= limit:
            break
        page = pages.get(event.event_id)
        extra = (page.extra or {}) if page else {}
        if extra.get('event_storefront_source'):
            continue
        checked_at = parse_datetime(str(extra.get('event_storefront_checked_at') or ''))
        if checked_at and checked_at > cutoff:
            continue
        if should_stop:
            should_stop()
        if stats['checked'] and delay:
            time.sleep(delay)
        stats['checked'] += 1
        page = page or get_or_create_published_event_page(event.event_id)
        if page is None:
            continue
        try:
            import_event_storefront(page, event)
            stats['imported'] += 1
        except EventSourceUnavailable:
            stats['missing'] += 1
            page.refresh_from_db(fields=['extra'])
            page.extra = {**(page.extra or {}), 'event_storefront_checked_at': timezone.now().isoformat()}
            page.save(update_fields=['extra', 'updated_at'])
        if log and stats['checked'] % 25 == 0:
            log(f'Event page copy: {stats["imported"]} imported, {stats["missing"]} without a live page ({stats["checked"]} checked)')
    if stats['imported']:
        bump_public_cache()
    return stats
