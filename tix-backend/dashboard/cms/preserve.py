from __future__ import annotations

from cms.preserve import mark_cms_preserved


def preserve_site_page_extra(page) -> None:
    page.extra = mark_cms_preserved(page.extra)


def preserve_section_extra(section) -> None:
    section.extra = mark_cms_preserved(section.extra)


def preserve_section_item_extra(item) -> None:
    item.extra = mark_cms_preserved(item.extra)


def preserve_nav_item_extra(item) -> None:
    item.extra = mark_cms_preserved(item.extra)


def preserve_nav_menu_extra(menu) -> None:
    menu.extra = mark_cms_preserved(menu.extra)
