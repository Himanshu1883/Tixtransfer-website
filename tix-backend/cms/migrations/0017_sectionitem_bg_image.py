from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0016_cms_public_api_indexes'),
    ]

    operations = [
        migrations.AddField(
            model_name='sectionitem',
            name='bg_image',
            field=models.URLField(blank=True, default='', max_length=1024),
        ),
    ]
