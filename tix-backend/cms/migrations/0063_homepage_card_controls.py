"""Simplify homepage controls and enable three more competition cards."""
from django.db import migrations

ADDED = ('sports-europa-league', 'sports-conference-league', 'sports-bundesliga')


def configure(apps, schema_editor):
    Section = apps.get_model('cms', 'PageSection')
    alias = schema_editor.connection.alias
    for section in Section.objects.using(alias).filter(page__page_type='homepage', key__in=['featured-events', 'popular-competitions', 'teams']):
        extra = dict(section.extra or {})
        if section.key == 'featured-events':
            extra['tabs'] = ['Trending', 'Sports', 'Concerts']
            extra['show_availability_filter'] = False
            extra['tournament_filter_ids'] = []
            i18n = dict(extra.get('i18n') or {})
            for locale, values in i18n.items():
                if isinstance(values, dict) and isinstance(values.get('tabs'), list):
                    i18n[locale] = {**values, 'tabs': values['tabs'][:3]}
            if i18n:
                extra['i18n'] = i18n
        elif section.key == 'teams':
            extra['photo_only'] = True
        else:
            extra['limit_per_tab'] = 7
            for key in ('catalog_hidden', 'catalog_deleted'):
                extra[key] = [value for value in extra.get(key, []) if value not in {f'competition:{slug}' for slug in ADDED}]
            order = list(extra.get('popular_competitions_card_order') or [])
            for slug in ADDED:
                slot = f'Sports|competition|{slug}'
                if slot not in order:
                    order.append(slot)
            extra['popular_competitions_card_order'] = order
        section.extra = extra
        section.save(using=alias, update_fields=['extra'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0062_homepage_original_presentation')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
