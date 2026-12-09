from django.db import migrations


def hide_sections(apps, schema_editor):
    Section = apps.get_model('cms', 'PageSection')
    Section.objects.using(schema_editor.connection.alias).filter(
        page__page_type='homepage', key__in=('big-events', 'categories'),
    ).update(is_visible=False)


class Migration(migrations.Migration):
    dependencies = [('cms', '0082_alter_eventlifecycle_event')]
    operations = [migrations.RunPython(hide_sections, migrations.RunPython.noop)]
