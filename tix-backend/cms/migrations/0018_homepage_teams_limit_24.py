from django.db import migrations


def set_homepage_teams_limit(apps, schema_editor):
    SitePage = apps.get_model('cms', 'SitePage')
    PageSection = apps.get_model('cms', 'PageSection')
    page = SitePage.objects.filter(slug='1boxoffice', page_type='homepage').first()
    if page is None:
        return
    section = PageSection.objects.filter(page_id=page.pk, key='teams').first()
    if section is None:
        return
    extra = dict(section.extra or {})
    extra['limit'] = 24
    section.extra = extra
    section.save(update_fields=['extra', 'updated_at'])


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0017_sectionitem_bg_image'),
    ]

    operations = [
        migrations.RunPython(set_homepage_teams_limit, migrations.RunPython.noop),
    ]
