from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0015_cmsmediaasset_library_path'),
    ]

    operations = [
        migrations.AddIndex(
            model_name='sitepage',
            index=models.Index(fields=['is_published', 'slug'], name='cms_pages_pub_slug_idx'),
        ),
        migrations.AddIndex(
            model_name='sitepage',
            index=models.Index(fields=['page_type', 'is_published'], name='cms_pages_type_pub_idx'),
        ),
    ]
