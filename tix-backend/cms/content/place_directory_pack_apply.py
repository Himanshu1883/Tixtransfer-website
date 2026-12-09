"""Apply JSON place-directory packs onto venues / cities / countries CMS pages."""

from __future__ import annotations

from typing import Any

from cms.models import PageSection, SitePage
from cms.content.core import _card, _section


def _upsert_section(
    page: SitePage,
    key: str,
    sort_order: int,
    *,
    heading: str = '',
    subheading: str = '',
    body: str = '',
    background_image_url: str = '',
    extra: dict | None = None,
) -> PageSection:
    section_extra = dict(extra or {})
    defaults = {
        'sort_order': sort_order,
        'heading': heading,
        'subheading': subheading,
        'body': body,
        'is_visible': True,
        'extra': section_extra,
    }
    if background_image_url:
        defaults['background_image_url'] = background_image_url
    section, _created = PageSection.objects.update_or_create(
        page=page,
        key=key,
        defaults=defaults,
    )
    return section


def _replace_faq_cards(section: PageSection, rows: list[list[str]]) -> None:
    from cms.models import SectionItem

    SectionItem.objects.filter(section=section).delete()
    for index, row in enumerate(rows, start=1):
        if len(row) < 2:
            continue
        _card(section, row[0], index * 10, body=row[1])


def _replace_step_cards(section: PageSection, rows: list[list[str]]) -> None:
    from cms.models import SectionItem

    SectionItem.objects.filter(section=section).delete()
    for index, row in enumerate(rows, start=1):
        if len(row) < 2:
            continue
        _card(section, row[0], index * 10, body=row[1])


def apply_place_directory_pack(page: SitePage, pack: dict[str, Any]) -> None:
    if pack.get('seo_title'):
        page.seo_title = pack['seo_title']
    if pack.get('seo_description'):
        page.seo_description = pack['seo_description']
    extra = dict(page.extra or {})
    if pack.get('breadcrumbs'):
        extra['breadcrumbs'] = pack['breadcrumbs']
    page.extra = extra
    page.save(update_fields=['seo_title', 'seo_description', 'extra', 'updated_at'])

    hero = pack.get('hero') or {}
    hero_extra = dict(hero.get('extra') or {})
    _upsert_section(
        page,
        'hero',
        10,
        heading=pack.get('hero_heading') or hero.get('heading', ''),
        subheading=hero.get('subheading', ''),
        background_image_url=hero.get('background_image_url', ''),
        extra=hero_extra,
    )

    for row in pack.get('sections') or []:
        if not isinstance(row, dict):
            continue
        key = str(row.get('key') or '').strip()
        if not key or key == 'hero':
            continue
        section = _upsert_section(
            page,
            key,
            int(row.get('sort_order') or 0) or 50,
            heading=str(row.get('heading') or ''),
            subheading=str(row.get('subheading') or ''),
            body=str(row.get('body') or ''),
            extra=dict(row.get('extra') or {}),
        )
        faqs = row.get('faqs')
        if key == 'faqs' and isinstance(faqs, list):
            _replace_faq_cards(section, faqs)
        steps = row.get('steps')
        if steps and isinstance(steps, list):
            _replace_step_cards(section, steps)
        items = row.get('items')
        if isinstance(items, list) and items:
            from cms.models import SectionItem

            SectionItem.objects.filter(section=section).delete()
            for index, item in enumerate(items, start=1):
                if not isinstance(item, dict):
                    continue
                _card(
                    section,
                    str(item.get('title') or ''),
                    int(item.get('sort_order') or index * 10),
                    body=str(item.get('body') or ''),
                    href=str(item.get('href') or ''),
                    extra=dict(item.get('extra') or {}),
                )

    pack_faqs = pack.get('faqs')
    if isinstance(pack_faqs, list) and pack_faqs:
        faq_section = PageSection.objects.filter(page=page, key='faqs').first()
        if faq_section is not None:
            _replace_faq_cards(faq_section, pack_faqs)
