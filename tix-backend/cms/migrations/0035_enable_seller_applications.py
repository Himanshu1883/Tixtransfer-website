from django.db import migrations


def enable(apps, schema_editor):
    Section = apps.get_model('cms', 'PageSection')
    for section in Section.objects.using(schema_editor.connection.alias).filter(page__slug='sell-tickets', key='seller-application'):
        extra = dict(section.extra or {})
        extra.update(submission_enabled=True, submit_endpoint='/api/sell-tickets/', submit_method='POST')
        section.extra = extra
        section.save(update_fields=['extra'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0034_locale_string_object_id_capacity'), ('api', '0029_sellerapplication')]
    operations = [migrations.RunPython(enable, migrations.RunPython.noop)]
