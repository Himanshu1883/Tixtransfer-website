"""Configure text-only club links and a navy hospitality panel."""
from django.db import migrations


def configure(apps, schema_editor):
    Section = apps.get_model('cms', 'PageSection')
    alias = schema_editor.connection.alias
    for section in Section.objects.using(alias).filter(page__page_type='homepage', key__in=['trending-teams', 'hospitality']):
        extra = dict(section.extra or {})
        if section.key == 'trending-teams':
            extra['show_team_logos'] = False
        else:
            extra['storefront_design'] = {**(extra.get('storefront_design') or {}), 'hero_base': '#0B1F3A', 'hero_text': '#FFFFFF'}
        section.extra = extra
        section.save(using=alias, update_fields=['extra'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0073_homepage_requested_league_headers')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
