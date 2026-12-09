"""Targeted, non-destructive FAQ setup using the existing editable CMS models."""
from __future__ import annotations

import json
from pathlib import Path

from django.db import transaction
from django.utils.text import slugify

from cms.models import PageSection, SectionItem, SitePage
from cms.public_cache import bump_public_cache
from cms.content.force import seed_force_enabled


def _apply_section(page: SitePage, spec: dict) -> PageSection:
    section, created = PageSection.objects.get_or_create(
        page=page,
        key=spec['key'],
        defaults={
            'heading': spec['heading'],
            'body': spec.get('body', ''),
            'sort_order': spec['sort_order'],
            'cta_label': spec.get('cta_label', ''),
            'cta_href': spec.get('cta_href', ''),
            'extra': spec['extra'],
            'is_visible': True,
        },
    )
    force = seed_force_enabled()
    if force and not created:
        section.heading = spec['heading']
        section.body = spec.get('body', '')
        section.sort_order = spec['sort_order']
        section.cta_label = spec.get('cta_label', '')
        section.cta_href = spec.get('cta_href', '')
        section.extra = spec['extra']
        section.is_visible = True
        section.save(
            update_fields=[
                'heading',
                'body',
                'sort_order',
                'cta_label',
                'cta_href',
                'extra',
                'is_visible',
                'updated_at',
            ],
        )
    elif not force:
        extra = {**spec['extra'], **(section.extra or {})}
        if extra != section.extra:
            section.extra = extra
            section.save(update_fields=['extra', 'updated_at'])
    return section


def _apply_item(section: PageSection, row: dict) -> SectionItem:
    slug = slugify(row['slug'])
    item, created = SectionItem.objects.get_or_create(
        section=section,
        slug=slug,
        defaults={
            'title': row['title'],
            'body': row['body'],
            'sort_order': row['sort_order'],
            'extra': row['extra'],
            'is_visible': True,
        },
    )
    force = seed_force_enabled()
    if force and not created:
        item.title = row['title']
        item.body = row['body']
        item.sort_order = row['sort_order']
        item.extra = row['extra']
        item.is_visible = True
        item.save(
            update_fields=['title', 'body', 'sort_order', 'extra', 'is_visible', 'updated_at'],
        )
    elif not force:
        extra = {**row['extra'], **(item.extra or {})}
        if extra != item.extra:
            item.extra = extra
            item.save(update_fields=['extra', 'updated_at'])
    return item


@transaction.atomic
def seed_faqs() -> SitePage:
    pack = json.loads(
        (Path(__file__).with_name('company_page_packs') / 'faqs.json').read_text(encoding='utf-8'),
    )
    page, _ = SitePage.objects.get_or_create(
        slug='faqs',
        defaults={
            'title': pack['title'],
            'page_type': SitePage.TYPE_CONTENT,
            'seo_title': pack['seo_title'],
            'seo_description': pack['seo_description'],
            'extra': pack['extra'],
            'is_published': True,
        },
    )
    for spec in pack['sections']:
        section = _apply_section(page, spec)
        for row in spec.get('items', []):
            _apply_item(section, row)
    transaction.on_commit(bump_public_cache)
    return page
