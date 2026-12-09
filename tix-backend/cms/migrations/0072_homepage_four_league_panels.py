"""Replace the homepage club tiles with four editable catalogue league panels."""
from django.db import migrations

LEAGUES = [
    (('Premier League', 'English Premier League'), 'English Premier League Tickets', '#5F4B8B', 'football'),
    (('La Liga', 'LaLiga'), 'La Liga Tickets', '#9B2335', 'stadium'),
    (('Serie A', 'Italian Serie A', 'Italy Serie A'), 'Serie A Tickets', '#145A73', 'football'),
    (('Bundesliga', 'German Bundesliga'), 'Bundesliga Tickets', '#A32638', 'stadium'),
]


def configure(apps, schema_editor):
    Page = apps.get_model('cms', 'SitePage')
    Section = apps.get_model('cms', 'PageSection')
    Tournament = apps.get_model('api', 'Tournament')
    alias = schema_editor.connection.alias
    for page in Page.objects.using(alias).filter(page_type='homepage'):
        section, _ = Section.objects.using(alias).get_or_create(page_id=page.pk, key='trending-teams')
        extra = dict(section.extra or {})
        panels = dict(extra.get('league_panels') or {})
        ids = []
        for names, heading, color, illustration in LEAGUES:
            row = Tournament.objects.using(alias).filter(tournament_name__in=names).first()
            if row:
                pk = str(row.pk)
                ids.append(pk)
                panels.setdefault(pk, {'heading': heading, 'cta_label': 'View all ' + row.tournament_name + ' tickets', 'background': color, 'illustration': illustration})
        section.extra = {**extra, 'source': 'catalog', 'tournament_ids': ids, 'league_panels': panels}
        section.is_visible = True
        section.save(using=alias, update_fields=['extra', 'is_visible'])
        extra = dict(page.extra or {})
        if isinstance(extra.get('lower_section_order'), list):
            extra['lower_section_order'] = [key for key in extra['lower_section_order'] if key != 'trending-teams']
        page.extra = extra
        page.save(using=alias, update_fields=['extra'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0071_homepage_marketplace_panels')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
