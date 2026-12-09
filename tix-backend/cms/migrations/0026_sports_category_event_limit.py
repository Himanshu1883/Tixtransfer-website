"""Sports category pages' events section stored limit 30, but the section editor's "Max catalog
items" field accepts 1–24, so saving that section failed validation. Cap it at 24."""

from django.db import migrations


def forwards(apps, schema_editor):
    PageSection = apps.get_model('cms', 'PageSection')
    sections = PageSection.objects.using(schema_editor.connection.alias).filter(
        page__extra__entity_kind='sports_category',
        key='upcoming-fixtures',
    )
    for section in sections:
        extra = dict(section.extra or {})
        try:
            limit = int(extra.get('limit') or 0)
        except (TypeError, ValueError):
            limit = 0
        if limit > 24:
            extra['limit'] = 24
            section.extra = extra
            section.save(update_fields=['extra'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0025_sports_category_root_paths')]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
