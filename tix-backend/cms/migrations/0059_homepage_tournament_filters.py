from django.db import migrations


def configure(apps, schema_editor):
    Page=apps.get_model('cms','SitePage');Section=apps.get_model('cms','PageSection')
    alias=schema_editor.connection.alias
    for page in Page.objects.using(alias).filter(page_type='homepage'):
        section, _=Section.objects.using(alias).get_or_create(page_id=page.pk,key='popular-competitions')
        section.heading='Popular Tournaments';section.subheading='Leagues and Cups';section.is_visible=True
        section.sort_order=25
        extra=dict(section.extra or {});extra.update(source='catalog',tabs=['Sports'],limit_per_tab=4)
        restored=['sports-premier-league','sports-champions-league','sports-la-liga','sports-serie-a']
        keys={f'competition:{key}' for key in restored}
        for field in ('catalog_hidden','catalog_deleted'):
            extra[field]=[key for key in extra.get(field,[]) if key not in keys]
        extra['popular_competitions_card_order']=[f'Sports|competition|{key}' for key in restored]

        i18n=dict(extra.get('i18n') or {});i18n['ar']={**(i18n.get('ar') or {}),'heading':'البطولات الشائعة','subheading':'الدوريات والكؤوس'}
        section.extra={**extra,'i18n':i18n};section.save(using=alias)

class Migration(migrations.Migration):
    dependencies=[('cms','0058_homepage_reference_content')]
    operations=[migrations.RunPython(configure,migrations.RunPython.noop)]
