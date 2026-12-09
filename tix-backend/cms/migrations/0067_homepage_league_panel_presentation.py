"""Editable league-panel presentation matching the supplied homepage reference."""
from django.db import migrations


def configure(apps, schema_editor):
    Section = apps.get_model('cms', 'PageSection')
    Tournament = apps.get_model('api', 'Tournament')
    alias = schema_editor.connection.alias
    defaults = [
        (('Premier League', 'English Premier League'), 'English Premier League Tickets', 'View all English Premier League tickets', '#5F4B8B', 'football'),
        (('La Liga', 'LaLiga'), 'La Liga Tickets', 'View all La Liga tickets', '#9B2335', 'stadium'),
    ]
    for section in Section.objects.using(alias).filter(page__page_type='homepage', key='trending-teams'):
        extra = dict(section.extra or {})
        panels = dict(extra.get('league_panels') or {})
        for aliases, heading, cta, background, illustration in defaults:
            row = Tournament.objects.using(alias).filter(tournament_name__in=aliases).first()
            if row:
                current = panels.get(str(row.pk), {})
                panels[str(row.pk)] = {'heading': heading, 'cta_label': cta, 'background': background, 'illustration': illustration, **(current if isinstance(current, dict) else {})}
        section.extra = {**extra, 'league_panels': panels}
        section.save(using=alias, update_fields=['extra'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0066_homepage_teams_three_rows')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
