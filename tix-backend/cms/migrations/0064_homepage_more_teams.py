"""Expand the homepage team catalogue and keep crest-free presentation."""
from django.db import migrations


def configure(apps, schema_editor):
    Section = apps.get_model('cms', 'PageSection')
    alias = schema_editor.connection.alias
    for section in Section.objects.using(alias).filter(page__page_type='homepage', key='teams'):
        extra = dict(section.extra or {})
        extra.update(limit=36, display_limit=36, cards_per_slide=30, photo_only=True)
        section.extra = extra
        section.save(using=alias, update_fields=['extra'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0063_homepage_card_controls')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
