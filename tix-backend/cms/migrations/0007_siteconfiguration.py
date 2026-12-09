# Generated manually for SiteConfiguration singleton.

from django.db import migrations, models


def ensure_singleton_row(apps, schema_editor):
    SiteConfiguration = apps.get_model('cms', 'SiteConfiguration')
    SiteConfiguration.objects.get_or_create(pk=1)


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0006_category_hub_page_type'),
    ]

    operations = [
        migrations.CreateModel(
            name='SiteConfiguration',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                (
                    'api_key',
                    models.CharField(blank=True, default='', max_length=128),
                ),
                (
                    'api_key_prefix',
                    models.CharField(
                        blank=True,
                        default='',
                        help_text='First characters of the active key for display in admin (not the secret).',
                        max_length=16,
                    ),
                ),
            ],
            options={
                'verbose_name': 'site configuration',
                'verbose_name_plural': 'site configuration',
                'db_table': 'cms_site_configuration',
            },
        ),
        migrations.RunPython(ensure_singleton_row, migrations.RunPython.noop),
    ]
