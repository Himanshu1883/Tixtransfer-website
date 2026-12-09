"""Bump public CMS API cache when content or catalog data changes.

The bump also tells the storefront what changed (cms/public_cache.py notifies /api/revalidate),
so it can refresh just that: a saved page / section / card names its page; a menu item names the
menus; anything else (media library, blog, catalogue syncs, bulk tools) counts as "everything".
"""

from __future__ import annotations

from cms.public_cache import bump_public_cache


def _page_of(instance):
    from cms.models import PageSection, SectionItem, SitePage
    if isinstance(instance, SitePage):
        return instance
    if isinstance(instance, PageSection):
        return getattr(instance, 'page', None)
    if isinstance(instance, SectionItem):
        section = getattr(instance, 'section', None)
        return getattr(section, 'page', None) if section is not None else None
    return None


def storefront_page_scope(page) -> dict:
    """What the storefront needs to refresh one page: the keys its fetches are tagged with (slugs,
    without "-tickets") and the public paths to rebuild."""
    from cms.models import SitePage
    if page.page_type in (SitePage.TYPE_TOPBAR, SitePage.TYPE_FOOTER):
        return {'menus': True}
    if page.page_type == SitePage.TYPE_HOMEPAGE:
        return {'pages': [{'keys': ['homepage'], 'paths': ['/']}]}
    extra = page.extra or {}
    try:
        from cms.seo_routes import page_path
        path = page_path(page) or ''
    except Exception:  # the storefront still refreshes it by slug
        path = ''
    candidates = [page.slug, extra.get('storefront_href'), extra.get('category_slug'),
                  *(extra.get('storefront_aliases') or [])]
    segments = [segment for segment in path.split('/') if segment and segment != 'event']
    candidates += segments[:1] + segments[-1:]
    keys = sorted({str(value).strip('/').split('/')[-1].removesuffix('-tickets') for value in candidates if value})
    paths = [path] if path else []
    if '/event/' in path:
        paths.append('/' + path.strip('/').split('/')[0])  # the fixture page as well as the ticket page
    return {'pages': [{'keys': [key for key in keys if key], 'paths': paths}]}


# Bulk work saves many sections of the same page: work out each page's scope once per burst.
_scope_memo: dict = {}


def change_scope(instance) -> dict:
    from cms.models import NavItem, NavMenu
    if instance is None:
        return {'all': True}
    if isinstance(instance, (NavMenu, NavItem)):
        return {'menus': True}
    page = _page_of(instance)
    if page is None:
        return {'all': True}
    if page.pk in _scope_memo:
        return _scope_memo[page.pk]
    try:
        scope = storefront_page_scope(page)
    except Exception:
        scope = {'all': True}
    if len(_scope_memo) > 2000:
        _scope_memo.clear()
    if page.pk is not None:
        _scope_memo[page.pk] = scope
    return scope


def invalidate_public_cms_cache(*_args, instance=None, **_kwargs) -> None:
    from django.conf import settings
    from django.db import transaction
    from api.models import Category, City, Country, Event, Performer, Tournament, Venue

    # Only worth working out when a storefront is told (REVALIDATE_SECRET); done now because on
    # delete the row (and its page) may be gone by the time the commit runs.
    scope = change_scope(instance) if getattr(settings, 'REVALIDATE_SECRET', '') else None
    # Clear immediately so a catalog write is visible on the next read even inside a
    # test transaction (on_commit does not run on rollback). Page/section saves do not
    # reach this branch, so editing CMS copy keeps the scanned catalog cache warm.
    if isinstance(instance, (Category, City, Country, Event, Performer, Tournament, Venue)):
        from cms.public_cache import clear_stable_catalog_blobs
        clear_stable_catalog_blobs()
    transaction.on_commit(lambda: bump_public_cache(scope=scope))
