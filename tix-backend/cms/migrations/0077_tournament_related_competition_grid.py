"""Enable the editable catalogue competition grid below football tournament fixtures."""
from django.db import migrations
from django.db.models import Q


def configure(apps, schema_editor):
    Page = apps.get_model('cms', 'SitePage')
    Section = apps.get_model('cms', 'PageSection')
    Tournament = apps.get_model('api', 'Tournament')
    Event = apps.get_model('api', 'Event')
    alias = schema_editor.connection.alias
    football = Q(category_name__icontains='football') | Q(parent_category_name__icontains='football')
    ids = set(str(pk) for pk in Tournament.objects.using(alias).filter(
        football | Q(tournament_id__in=Event.objects.using(alias).filter(football).values('tournament_id'))
    ).values_list('pk', flat=True))
    for page in Page.objects.using(alias).filter(extra__entity_kind='tournament'):
        identity = str((page.extra or {}).get('catalog_id') or (page.extra or {}).get('entity_id') or '')
        if identity not in ids:
            continue
        section = Section.objects.using(alias).filter(page_id=page.pk).filter(
            Q(key='related-competitions') | Q(extra__template_key='related-competitions')).first()
        if section is None:
            section = Section(page_id=page.pk, key='related-competitions', sort_order=35)
        name = str((page.extra or {}).get('title') or page.title).removesuffix(' Tickets').removesuffix(' tickets')
        section.heading = 'Other Football Competitions'
        section.subheading = 'Explore More'
        section.body = f"Looking beyond {name}? Compare verified listings across Europe's biggest competitions."
        section.is_visible = True
        section.extra = {**(section.extra or {}), 'source': 'catalog', 'template_key': 'related-competitions',
                         'show_after_events': True, 'limit': 12, 'layout': 'competition_grid',
                         'blocks': [{'type': 'paragraph', 'text': section.body}]}
        section.save(using=alias)


class Migration(migrations.Migration):
    dependencies = [('cms', '0076_tournament_fixture_sidebar')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
