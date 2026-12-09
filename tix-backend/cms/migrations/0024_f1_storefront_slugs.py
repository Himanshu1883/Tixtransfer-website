""""formula-1" must not appear in storefront URLs: move F1 pages and links to "f1".

- The sports category page formula-1-tickets → f1-tickets (named "F1", as on www.1boxoffice.com).
- Tournament pages such as abu-dhabi-formula-1-tickets → abu-dhabi-f1-tickets.
- Stored links (`…/formula-1-tickets`, `…-formula-1-tickets`) in pages, sections, items, navigation
  and tournament storefront hrefs. Display text ("Formula 1") is not touched.
"""

import json
import re

from django.db import migrations

# Only the slug/URL form: "/formula-1-tickets", "-formula-1-tickets", "formula-1-tickets/…".
URL_PATTERN = re.compile(r'(^|[/-])formula-1(?=-tickets\b)')


# Bare root links to the old category (e.g. the footer's "/formula-1").
ROOT_PATHS = {'/formula-1': '/f1-tickets', '/formula-1-tickets': '/f1-tickets'}

# Audit notes keep the old slug exactly as it was.
UNTOUCHED_KEYS = ('slug_renamed_from', 'slug_reclaimed_from')


def _fix(value: str) -> str:
    if not value:
        return value
    if value.rstrip('/') in ROOT_PATHS:
        return ROOT_PATHS[value.rstrip('/')]
    return URL_PATTERN.sub(r'\1f1', value)


def _fix_json(value):
    if not value:
        return value
    kept = {key: value[key] for key in UNTOUCHED_KEYS if isinstance(value, dict) and key in value}
    rest = {key: item for key, item in value.items() if key not in kept} if kept else value
    raw = json.dumps(rest, ensure_ascii=False)
    fixed = _fix_url_strings(raw)
    return {**json.loads(fixed), **kept} if fixed != raw else value


def _fix_url_strings(raw: str) -> str:
    # Inside serialized JSON the slug always follows "/" or "-", or opens a string value.
    return re.sub(r'(["/-])formula-1(?=-tickets\b)', r'\1f1', raw)


def forwards(apps, schema_editor):
    db = schema_editor.connection.alias
    SitePage = apps.get_model('cms', 'SitePage')
    PageSection = apps.get_model('cms', 'PageSection')
    SectionItem = apps.get_model('cms', 'SectionItem')
    NavItem = apps.get_model('cms', 'NavItem')
    Tournament = apps.get_model('api', 'Tournament')

    for page in SitePage.objects.using(db).filter(slug__contains='formula-1'):
        new_slug = _fix(page.slug)
        if new_slug == page.slug or SitePage.objects.using(db).filter(slug=new_slug).exclude(pk=page.pk).exists():
            continue
        extra = dict(_fix_json(page.extra) or {})
        if extra.get('entity_kind') == 'sports_category':
            extra['title'] = 'F1'
            crumbs = extra.get('breadcrumbs')
            if isinstance(crumbs, list) and crumbs and isinstance(crumbs[-1], dict):
                crumbs[-1] = {**crumbs[-1], 'label': 'F1'}
            page.title = 'F1 Tickets'
            page.seo_title = page.seo_title.replace('Formula 1 Tickets', 'F1 Tickets')
        extra['slug_renamed_from'] = page.slug
        page.slug = new_slug
        page.extra = extra
        page.save()

    for page in SitePage.objects.using(db).exclude(extra={}).iterator(chunk_size=500):
        extra = _fix_json(page.extra)
        if extra is not page.extra:
            page.extra = extra
            page.save(update_fields=['extra'])

    for section in PageSection.objects.using(db).all().iterator(chunk_size=500):
        changed = []
        if _fix(section.cta_href) != section.cta_href:
            section.cta_href = _fix(section.cta_href)
            changed.append('cta_href')
        extra = _fix_json(section.extra)
        if extra is not section.extra:
            section.extra = extra
            changed.append('extra')
        if changed:
            section.save(update_fields=changed)

    for item in SectionItem.objects.using(db).all().iterator(chunk_size=1000):
        changed = []
        if _fix(item.href) != item.href:
            item.href = _fix(item.href)
            changed.append('href')
        extra = _fix_json(item.extra)
        if extra is not item.extra:
            item.extra = extra
            changed.append('extra')
        if changed:
            item.save(update_fields=changed)

    for nav in NavItem.objects.using(db).filter(href__contains='formula-1'):
        nav.href = _fix(nav.href)
        nav.save(update_fields=['href'])

    for tournament in Tournament.objects.using(db).filter(storefront_href__contains='formula-1'):
        tournament.storefront_href = _fix(tournament.storefront_href)
        tournament.save(update_fields=['storefront_href'])

    from django.core.cache import cache

    version_key = 'cms:public:version:v1'
    try:
        cache.incr(version_key)
    except ValueError:
        cache.set(version_key, 2, None)


class Migration(migrations.Migration):
    dependencies = [
        ('cms', '0023_about_us_country_flag_items'),
        ('api', '0024_venue_address'),
    ]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
