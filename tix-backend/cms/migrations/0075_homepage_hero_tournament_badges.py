"""Select catalogue league and Summer Games badges in the homepage hero."""
from django.db import migrations


def configure(apps, schema_editor):
    Section = apps.get_model('cms', 'PageSection')
    Tournament = apps.get_model('api', 'Tournament')
    alias = schema_editor.connection.alias
    ids = []
    for names in [
        ('Premier League', 'English Premier League'),
        ('Serie A', 'Italian Serie A', 'Italy Serie A'),
        ('La Liga', 'LaLiga'),
        ('Champions League', 'UEFA Champions League'),
        ('Football Summer Games 2028',),
        ('Basketball Summer Games 2028',),
    ]:
        row = Tournament.objects.using(alias).filter(tournament_name__in=names).first()
        if row:
            ids.append(str(row.pk))
    for hero in Section.objects.using(alias).filter(page__page_type='homepage', key='hero'):
        extra = dict(hero.extra or {})
        extra.update(chip_source='categories', hero_tournament_ids=ids)
        # Replace the previous Football / All events selection with this requested set.
        extra.pop('hero_badge_ids', None)
        hero.extra = extra
        hero.save(using=alias, update_fields=['extra'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0074_homepage_club_logos_and_hospitality_navy')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
