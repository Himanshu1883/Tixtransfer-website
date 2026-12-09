"""Sports category pages move from /sports-tickets/<slug> to /<slug> (e.g. /basketball-tickets), as on
www.1boxoffice.com: their canonical path (`extra.storefront_href`), breadcrumb and rich-text links.
Other stored /sports-tickets/<slug>-tickets links are already flattened when served
(cms.pages.entity_storefront_href.normalize_storefront_href)."""

import re

from django.db import migrations

RICH_TEXT_LINK = re.compile(r'\]\(/sports-tickets/([a-z0-9-]+-tickets)\)')


def forwards(apps, schema_editor):
    db = schema_editor.connection.alias
    SitePage = apps.get_model('cms', 'SitePage')
    PageSection = apps.get_model('cms', 'PageSection')

    for page in SitePage.objects.using(db).filter(extra__entity_kind='sports_category'):
        extra = dict(page.extra or {})
        extra['storefront_href'] = f'/{page.slug}'
        crumbs = extra.get('breadcrumbs')
        if isinstance(crumbs, list) and crumbs and isinstance(crumbs[-1], dict):
            crumbs[-1] = {**crumbs[-1], 'href': f'/{page.slug}'}
        page.extra = extra
        page.save(update_fields=['extra'])

        for section in PageSection.objects.using(db).filter(page=page):
            body = RICH_TEXT_LINK.sub(r'](/\1)', section.body or '')
            if body != section.body:
                section.body = body
                section.save(update_fields=['body'])

    from django.core.cache import cache

    version_key = 'cms:public:version:v1'
    try:
        cache.incr(version_key)
    except ValueError:
        cache.set(version_key, 2, None)


class Migration(migrations.Migration):
    dependencies = [('cms', '0024_f1_storefront_slugs')]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
