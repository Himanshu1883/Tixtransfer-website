from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0016_tournament_bg_image'),
    ]

    operations = [
        migrations.AddField(
            model_name='performer',
            name='bg_image',
            field=models.CharField(
                blank=True,
                default='',
                help_text='Optional card background image for team/club CMS cards (logo stays in image).',
                max_length=1024,
            ),
        ),
    ]
