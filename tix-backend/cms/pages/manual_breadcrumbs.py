"""Manual breadcrumb trails for event, tournament and team pages.

The storefront builds these trails automatically on every request (see
`build_event_breadcrumbs`, `build_tournament_breadcrumbs`, `build_team_breadcrumbs`). An admin can
override one page's trail in the dashboard (Content & SEO > Breadcrumbs). The override is kept in
the page's own `extra['manual_breadcrumbs']`, a key nothing else reads or writes, so:

* removing it ("Use automatic trail") brings the automatic trail back at once;
* sitemap and schema rules that read `extra['breadcrumbs']` are not affected;
* catalogue re-syncs keep it (see `_ensure_entity_page`).

Each step is `{'label', 'href'}` and may also carry `'label_ar'`, its Arabic name. The /ar storefront
shows `label_ar` when a step has one. A step without it keeps its English `label`, which the site's
normal Arabic translation then handles, exactly as before. The link is the same in both languages.
"""
from __future__ import annotations

import re
from typing import Any

from cms.models import SitePage
from cms.pages.kinds import ENTITY_EVENT, ENTITY_TEAM, ENTITY_TOURNAMENT

MANUAL_KEY = 'manual_breadcrumbs'
SUPPORTED_KINDS = (ENTITY_EVENT, ENTITY_TOURNAMENT, ENTITY_TEAM)
MAX_STEPS = 8
MAX_LABEL = 120
ARABIC = 'ar'
HOME = {'label': 'Home', 'href': '/'}
_LOCALE_PREFIX = re.compile(r'^/(?:en|ar)(?=/|$)', re.IGNORECASE)
_OWN_HOST = re.compile(r'^https?://(?:[a-z0-9-]+\.)*1boxoffice\.com(?=[/?#]|$)', re.IGNORECASE)


class BreadcrumbError(ValueError):
    """A trail the storefront could not show. The message is for the admin."""


def entity_kind(page: SitePage) -> str:
    return str((page.extra or {}).get('entity_kind') or '')


def supports_manual(page: SitePage) -> bool:
    return page.page_type == SitePage.TYPE_ENTITY_DETAIL and entity_kind(page) in SUPPORTED_KINDS


def clean_href(value: Any) -> str:
    """A path on this site ('/music-and-show-tickets'), without the /en or /ar prefix."""
    href = str(value or '').strip()
    if not href:
        return ''
    href = _OWN_HOST.sub('', href) or '/'
    if not href.startswith('/') or href.startswith('//') or any(char.isspace() for char in href):
        raise BreadcrumbError(f'"{href}" is not a link on this site. Use a path such as /music-and-show-tickets.')
    href = _LOCALE_PREFIX.sub('', href) or '/'
    return href


def _name(value: Any, step: int, language: str) -> str:
    text = re.sub(r'\s+', ' ', str(value or '')).strip()
    if len(text) > MAX_LABEL:
        raise BreadcrumbError(f'The {language} name of step {step} is longer than {MAX_LABEL} characters.')
    return text


def clean_trail(rows: Any, *, own_href: str = '') -> list[dict[str, str]]:
    """Validate a trail and return it as [{'label', 'href'}] starting with Home. A step with an
    Arabic name also has 'label_ar'.

    Home is added when missing. A last step with no link takes `own_href`, because the storefront's
    schema drops steps without a link."""
    if not isinstance(rows, (list, tuple)):
        raise BreadcrumbError('The trail must be a list of steps.')
    steps: list[dict[str, str]] = []
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise BreadcrumbError(f'Step {index} is not valid.')
        label = _name(row.get('label'), index, 'English')
        if not label:
            raise BreadcrumbError(f'Step {index} needs an English name.')
        step = {'label': label, 'href': clean_href(row.get('href'))}
        label_ar = _name(row.get('label_ar'), index, 'Arabic')
        if label_ar:
            step['label_ar'] = label_ar
        steps.append(step)
    if steps and steps[0]['href'] in ('', '/') and steps[0]['label'].lower() == 'home':
        steps = steps[1:]
    if not steps:
        raise BreadcrumbError('Add at least one step after Home.')
    if len(steps) + 1 > MAX_STEPS:
        raise BreadcrumbError(f'Use at most {MAX_STEPS} steps including Home.')
    if not steps[-1]['href']:
        steps[-1]['href'] = own_href
    for step in steps[:-1]:
        if not step['href']:
            raise BreadcrumbError(f'"{step["label"]}" needs a link. Only the last step can be without one.')
    return [dict(HOME), *steps]


def parse_trail_text(text: str, *, own_href: str = '') -> list[dict[str, str]]:
    """One step per line: `English name | /link | Arabic name`. The link is optional on the last
    line and the Arabic name is always optional."""
    rows = []
    for number, line in enumerate((text or '').splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        parts = [part.strip() for part in line.split('|')]
        if len(parts) > 3:
            raise BreadcrumbError(f'Line {number} has too many "|" separators. Use: English name | /link | Arabic name.')
        row = {'label': parts[0], 'href': parts[1] if len(parts) > 1 else ''}
        if len(parts) > 2 and parts[2]:
            row['label_ar'] = parts[2]
        rows.append(row)
    return clean_trail(rows, own_href=own_href)


def trail_to_text(trail: list[dict[str, str]], *, skip_home: bool = True) -> str:
    rows = trail[1:] if skip_home and trail and trail[0].get('href') in ('/', '') else trail
    lines = []
    for row in rows:
        parts = [str(row.get('label', '')), str(row.get('href', '')), str(row.get('label_ar', ''))]
        while parts and not parts[-1]:
            parts.pop()
        lines.append(' | '.join(parts))
    return '\n'.join(lines)


def localized_trail(trail: list[dict[str, str]], locale: str = 'en') -> list[dict[str, str]]:
    """What the storefront receives: {'label', 'href'} in the page language. Arabic uses a step's
    Arabic name when it has one; a step without one keeps its English name for the site's own
    translation to handle."""
    arabic = (locale or '').lower().startswith(ARABIC)
    return [{'label': (step.get('label_ar') if arabic and step.get('label_ar') else step['label']),
             'href': step['href']} for step in trail]


def manual_trail(page: SitePage) -> list[dict[str, str]] | None:
    """The admin's whole trail for this page, with Arabic names, or None. A damaged value is
    ignored, never shown."""
    if not supports_manual(page):
        return None
    stored = (page.extra or {}).get(MANUAL_KEY)
    if not stored:
        return None
    try:
        return clean_trail(stored)
    except BreadcrumbError:
        return None


def manual_breadcrumbs(page: SitePage, locale: str = 'en') -> list[dict[str, str]] | None:
    """The admin's trail in the given language, as the storefront receives it, or None."""
    trail = manual_trail(page)
    return localized_trail(trail, locale) if trail else None


def own_href(page: SitePage) -> str:
    return f'/{page.slug}'


def auto_breadcrumbs(page: SitePage) -> list[dict[str, str]]:
    """What the storefront shows when no manual trail is set."""
    kind = entity_kind(page)
    if kind == ENTITY_TOURNAMENT:
        from cms.pages.catalogs.tournament_entity import build_tournament_breadcrumbs
        return [dict(crumb) for crumb in build_tournament_breadcrumbs(page)]
    if kind == ENTITY_TEAM:
        from cms.pages.catalogs.team_entity import build_team_breadcrumbs
        return [dict(crumb) for crumb in build_team_breadcrumbs(page)]
    if kind == ENTITY_EVENT:
        from cms.pages.catalogs.event_fixture import build_event_breadcrumbs, page_event
        event = page_event(page)
        return build_event_breadcrumbs(event) if event is not None else []
    return []


def with_parents(auto: list[dict[str, str]], parents: list[dict[str, str]]) -> list[dict[str, str]]:
    """Home, the given parent steps, then the page's own last step from its automatic trail.

    This is what "merge edit" applies to many pages that share the same parents. The last step
    has no Arabic name of its own; the site's normal Arabic translation covers it."""
    if not auto:
        raise BreadcrumbError('This page has no automatic trail to take its last step from.')
    last = {'label': auto[-1]['label'], 'href': auto[-1].get('href', '')}
    body = [dict(step) for step in parents if step.get('label')]
    if body and body[0].get('href') in ('/', '') and body[0]['label'].lower() == 'home':
        body = body[1:]
    return clean_trail([*body, last])


def set_manual_breadcrumbs(page: SitePage, trail: list[dict[str, str]]) -> SitePage:
    cleaned = clean_trail(trail, own_href=own_href(page))
    extra = dict(page.extra or {})
    extra[MANUAL_KEY] = cleaned
    page.extra = extra
    page.save(update_fields=['extra', 'updated_at'])
    return page


def clear_manual_breadcrumbs(page: SitePage) -> bool:
    extra = dict(page.extra or {})
    if MANUAL_KEY not in extra:
        return False
    extra.pop(MANUAL_KEY)
    page.extra = extra
    page.save(update_fields=['extra', 'updated_at'])
    return True
