"""Store the requested tournament sidebar copy in editable CMS hero extras."""
from django.db import migrations


TRUST = [
    '150% Money Back Guarantee!',
    'Trusted by Football Fans Since 2006',
    'Verified Tickets From Trusted Sellers',
    '24/7 Customer service all the way to your seat',
]


def configure(apps, schema_editor):
    Section = apps.get_model('cms', 'PageSection')
    alias = schema_editor.connection.alias
    for section in Section.objects.using(alias).filter(page__extra__entity_kind='tournament', key='hero').iterator():
        extra = dict(section.extra or {})
        sidebar = dict(extra.get('fixture_sidebar') or {})
        sidebar.update(trust_heading='Why Fans Trust 1BoxOffice', trust_messages=TRUST,
                       explore_label='Explore all clubs', explore_href='/teams')
        section.extra = {**extra, 'fixture_sidebar': sidebar}
        section.save(using=alias, update_fields=['extra'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0075_homepage_hero_tournament_badges')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
