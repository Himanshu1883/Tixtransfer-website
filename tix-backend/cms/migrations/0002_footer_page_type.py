from __future__ import annotations

from django.db import migrations, models


def move_footer_menus_to_footer_page(apps, schema_editor):
    SitePage = apps.get_model('cms', 'SitePage')
    NavMenu = apps.get_model('cms', 'NavMenu')
    topbar = SitePage.objects.filter(page_type='topbar').first()
    if topbar is None:
        return
    footer, _ = SitePage.objects.get_or_create(
        page_type='footer',
        defaults={
            'slug': 'footer',
            'title': 'Site footer',
            'is_published': True,
        },
    )
    for menu in NavMenu.objects.filter(page_id=topbar.pk, key__startswith='footer-'):
        new_key = menu.key[len('footer-') :]
        if NavMenu.objects.filter(page_id=footer.pk, key=new_key).exists():
            continue
        menu.page_id = footer.pk
        menu.key = new_key
        menu.save(update_fields=['page_id', 'key'])


class Migration(migrations.Migration):
    dependencies = [
        ('cms', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='sitepage',
            name='page_type',
            field=models.CharField(
                choices=[
                    ('topbar', 'Topbar'),
                    ('homepage', 'Homepage'),
                    ('footer', 'Footer'),
                ],
                max_length=32,
                unique=True,
            ),
        ),
        migrations.RunPython(move_footer_menus_to_footer_page, migrations.RunPython.noop),
    ]
