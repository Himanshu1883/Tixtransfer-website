"""Enable catalogue-backed league tabs on the homepage events section."""
from django.db import migrations

LEAGUES = (
    ('Premier League', 'English Premier League'),
    ('Champions League', 'UEFA Champions League'),
    ('Serie A', 'Italian Serie A', 'Italy Serie A'),
    ('La Liga', 'LaLiga', 'Spanish La Liga'),
)


def configure(apps, schema_editor):
    Section = apps.get_model('cms', 'PageSection')
    Tournament = apps.get_model('api', 'Tournament')
    alias = schema_editor.connection.alias
    ids = []
    for names in LEAGUES:
        rows = Tournament.objects.using(alias).filter(tournament_name__in=names)
        row = next((row for name in names for row in rows if row.tournament_name == name), None)
        if row:
            ids.append(str(row.pk))
    for section in Section.objects.using(alias).filter(page__page_type='homepage', key='featured-events'):
        extra = dict(section.extra or {})
        # Preserve other CMS-selected leagues, keeping the requested leagues first.
        extra['tournament_filter_ids'] = list(dict.fromkeys(ids + [str(pk) for pk in extra.get('tournament_filter_ids', [])]))
        section.extra = extra
        section.save(using=alias, update_fields=['extra'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0068_homepage_hero_categories_and_trust')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
