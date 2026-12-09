from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0013_cms_api_perf_indexes'),
    ]

    operations = [
        migrations.AddField(
            model_name='event',
            name='bg_image',
            field=models.CharField(blank=True, default='', max_length=1024),
        ),
    ]
