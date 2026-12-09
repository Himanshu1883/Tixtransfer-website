"""One row per core page type (topbar, homepage, footer, auth)."""

from __future__ import annotations

from django.http import Http404

from cms.models import NavMenu, PageSection, SitePage

SINGLETON_PAGE_TYPES: tuple[str, ...] = (
    SitePage.TYPE_TOPBAR,
    SitePage.TYPE_HOMEPAGE,
    SitePage.TYPE_FOOTER,
    SitePage.TYPE_AUTH,
)

_SINGLETON_DEFAULTS: dict[str, dict] = {
    SitePage.TYPE_TOPBAR: {
        'slug': 'topbar',
        'title': 'Site topbar',
        'is_published': True,
    },
    SitePage.TYPE_HOMEPAGE: {
        'slug': '1boxoffice',
        'title': '1BoxOffice homepage',
        'is_published': True,
    },
    SitePage.TYPE_FOOTER: {
        'slug': 'footer',
        'title': 'Site footer',
        'is_published': True,
    },
    SitePage.TYPE_AUTH: {
        'slug': 'auth',
        'title': 'Login & signup modals',
        'is_published': True,
    },
}


def ensure_singleton_pages() -> None:
    """Create missing core pages without get_or_create (safe when duplicates exist)."""
    for page_type in SINGLETON_PAGE_TYPES:
        if SitePage.objects.filter(page_type=page_type).exists():
            continue
        defaults = dict(_SINGLETON_DEFAULTS[page_type])
        SitePage.objects.create(page_type=page_type, **defaults)


def canonical_singleton_page(page_type: str) -> SitePage | None:
    return SitePage.objects.filter(page_type=page_type).order_by('pk').first()


def get_singleton_page(page_type: str) -> SitePage:
    page = canonical_singleton_page(page_type)
    if page is None:
        raise Http404('Site page not found.')
    return page


def dedupe_singleton_pages(*, dry_run: bool = False) -> list[str]:
    """
    Keep the oldest SitePage per singleton type; move menus/sections to it and delete extras.
    Returns human-readable log lines.
    """
    lines: list[str] = []
    for page_type in SINGLETON_PAGE_TYPES:
        rows = list(SitePage.objects.filter(page_type=page_type).order_by('pk'))
        if len(rows) <= 1:
            continue
        keep = max(
            rows,
            key=lambda p: (
                p.menus.count() + p.sections.count(),
                -p.pk,
            ),
        )
        remove = [row for row in rows if row.pk != keep.pk]
        lines.append(
            f'{page_type}: keep id={keep.pk} slug={keep.slug}, delete {[r.pk for r in remove]}'
        )
        if dry_run:
            continue
        for dup in remove:
            dup.delete()
    return lines
