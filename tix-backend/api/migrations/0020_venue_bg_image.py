from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0019_storefront_href'),
    ]

    operations = [
        migrations.AddField(
            model_name='venue',
            name='bg_image',
            field=models.CharField(
                blank=True,
                default='',
                help_text='Optional card background image for venue CMS cards (logo/photo stays in image).',
                max_length=1024,
            ),
        ),
    ]
