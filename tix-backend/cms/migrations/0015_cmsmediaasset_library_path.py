from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0014_alter_cmsmediaasset_file'),
    ]

    operations = [
        migrations.AddField(
            model_name='cmsmediaasset',
            name='library_path',
            field=models.CharField(
                blank=True,
                db_index=True,
                help_text='Relative path under site_images/ (maps to GET /images/<path>).',
                max_length=512,
                null=True,
                unique=True,
            ),
        ),
    ]
