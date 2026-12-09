"""Use Serie A and Champions League on the lower tournament-browser row."""
from django.db import migrations


def configure(apps, schema_editor):
    Section = apps.get_model('cms', 'PageSection')
    Tournament = apps.get_model('api', 'Tournament')
    alias = schema_editor.connection.alias
    requested = [
        (('Premier League', 'English Premier League'), 'English Premier League Tickets', '#5F4B8B'),
        (('La Liga', 'LaLiga'), 'La Liga Tickets', '#9B2335'),
        (('Serie A', 'Italian Serie A', 'Italy Serie A'), 'Serie A Tickets', '#0068A8'),
        (('Champions League', 'UEFA Champions League'), 'Champions League Tickets', '#101D68'),
    ]
    for section in Section.objects.using(alias).filter(page__page_type='homepage', key='trending-teams'):
        extra = dict(section.extra or {})
        panels = dict(extra.get('league_panels') or {})
        ids = []
        for names, heading, color in requested:
            row = Tournament.objects.using(alias).filter(tournament_name__in=names).first()
            if row:
                pk = str(row.pk)
                ids.append(pk)
                panel = dict(panels.get(pk) or {})
                panel.update(background=color)
                panel.setdefault('heading', heading)
                panel.setdefault('cta_label', 'View all ' + row.tournament_name + ' tickets')
                panel.setdefault('illustration', 'football')
                panel.setdefault('empty_label', 'Club links will appear when fixtures are added.')
                panels[pk] = panel
        section.extra = {**extra, 'tournament_ids': ids, 'league_panels': panels}
        section.save(using=alias, update_fields=['extra'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0072_homepage_four_league_panels')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
