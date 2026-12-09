from django.db import migrations
from django.db.models import Q


def hide_grid(apps, schema_editor):
    Section = apps.get_model('cms', 'PageSection')
    rows = Section.objects.using(schema_editor.connection.alias).filter(page__extra__entity_kind='tournament').filter(Q(key='related-competitions') | Q(extra__template_key='related-competitions'))
    for section in rows:
        section.is_visible = False
        section.extra = {**(section.extra or {}), 'show_after_events': False}
        section.save(update_fields=['is_visible', 'extra'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0077_tournament_related_competition_grid'), ('api', '0037_tournament_accent_color')]
    operations = [migrations.RunPython(hide_grid, migrations.RunPython.noop)]
