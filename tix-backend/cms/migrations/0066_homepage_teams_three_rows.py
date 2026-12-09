"""Show three desktop rows per homepage team carousel slide."""
from django.db import migrations


def configure(apps, schema_editor):
    Section = apps.get_model('cms', 'PageSection')
    alias = schema_editor.connection.alias
    for section in Section.objects.using(alias).filter(page__page_type='homepage', key='teams'):
        section.extra = {**(section.extra or {}), 'cards_per_slide': 18}
        section.save(using=alias, update_fields=['extra'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0065_homepage_lower_reference_layout')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
