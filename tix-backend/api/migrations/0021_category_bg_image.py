from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0020_venue_bg_image'),
    ]

    operations = [
        migrations.AddField(
            model_name='category',
            name='bg_image',
            field=models.CharField(
                blank=True,
                default='',
                help_text='Optional card background image for category CMS cards and navigation.',
                max_length=1024,
            ),
        ),
    ]
