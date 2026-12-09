# Common sections reuse the existing CMS tables.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0020_content_pages'),
    ]

    operations = [
        migrations.AlterField(
            model_name='sitepage',
            name='page_type',
            field=models.CharField(choices=[('section_library', 'Common sections (internal)'), ('content', 'Content / company page'), ('topbar', 'Topbar'), ('homepage', 'Homepage'), ('footer', 'Footer'), ('auth', 'Auth modals'), ('category_hub', 'Category hub'), ('directory', 'Directory (teams / tournaments / artists)'), ('entity_detail', 'Entity detail (team / tournament / artist)'), ('request_ticket', 'Request ticket form')], max_length=32),
        ),
    ]
