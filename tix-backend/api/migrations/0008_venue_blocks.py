from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0007_performer_admin_locks'),
    ]

    operations = [
        migrations.AddField(
            model_name='venue',
            name='block_categories',
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name='venue',
            name='blocks',
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name='venue',
            name='external_numeric_id',
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
    ]
