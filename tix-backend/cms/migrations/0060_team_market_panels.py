from django.db import migrations


def configure(apps, schema_editor):
    Page = apps.get_model('cms', 'SitePage')
    Section = apps.get_model('cms', 'PageSection')
    alias = schema_editor.connection.alias
    for page in Page.objects.using(alias).filter(extra__entity_kind='team').iterator():
        name = (page.extra or {}).get('title') or page.title
        Section.objects.using(alias).get_or_create(page_id=page.pk, key='popular-fixtures', defaults={
            'heading': 'Popular fixtures', 'sort_order': 15,
            'extra': {'source': 'catalog', 'i18n': {'ar': {'heading': 'المباريات الشائعة'}}}})
        Section.objects.using(alias).get_or_create(page_id=page.pk, key='live-team-prices', defaults={
            'heading': f'{name} Ticket Prices Right Now', 'subheading': 'Prices at a glance',
            'body': 'From current ticket listings. Prices change as tickets are listed and sold.', 'sort_order': 25,
            'extra': {'source': 'cms', 'i18n': {'ar': {'heading': 'أسعار التذاكر الحالية', 'subheading': 'الأسعار في لمحة', 'body': 'من عروض التذاكر الحالية. تتغير الأسعار عند عرض التذاكر وبيعها.'}}}})


class Migration(migrations.Migration):
    dependencies = [('cms', '0059_homepage_tournament_filters')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
