from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0008_venue_blocks'),
    ]

    operations = [
        migrations.AlterField(
            model_name='user',
            name='role',
            field=models.PositiveSmallIntegerField(
                choices=[(0, 'Customer'), (1, 'Admin'), (2, 'Marketing')],
                default=0,
            ),
        ),
    ]
