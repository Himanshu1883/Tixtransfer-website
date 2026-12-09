from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0015_alter_event_bg_image'),
    ]

    operations = [
        migrations.AddField(
            model_name='tournament',
            name='bg_image',
            field=models.CharField(
                blank=True,
                default='',
                help_text='Optional card background image (admin/catalog). Exposed as bg_image on tournament API and CMS cards.',
                max_length=1024,
            ),
        ),
    ]
