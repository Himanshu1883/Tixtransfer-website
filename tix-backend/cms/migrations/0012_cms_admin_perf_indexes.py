from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0011_cms_media_assets'),
    ]

    operations = [
        migrations.AddIndex(
            model_name='sitepage',
            index=models.Index(fields=['page_type'], name='cms_pages_page_type_idx'),
        ),
        migrations.AddIndex(
            model_name='navmenu',
            index=models.Index(fields=['page', 'sort_order'], name='cms_nav_menus_page_sort_idx'),
        ),
        migrations.AddIndex(
            model_name='navitem',
            index=models.Index(fields=['menu', 'parent', 'sort_order'], name='cms_nav_items_menu_tree_idx'),
        ),
        migrations.AddIndex(
            model_name='pagesection',
            index=models.Index(fields=['page', 'sort_order'], name='cms_ps_page_sort_idx'),
        ),
        migrations.AddIndex(
            model_name='sectionitem',
            index=models.Index(fields=['section', 'sort_order'], name='cms_si_sec_sort_idx'),
        ),
    ]
