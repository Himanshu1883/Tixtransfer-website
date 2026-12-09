from django.db import migrations, models


def seed_default_locales(apps, schema_editor):
    SiteLocale = apps.get_model('cms', 'SiteLocale')
    SiteLocale.objects.update_or_create(
        code='en',
        defaults={
            'label': 'English',
            'direction': 'ltr',
            'is_default': True,
            'is_active': True,
            'sort_order': 0,
        },
    )
    SiteLocale.objects.update_or_create(
        code='ar',
        defaults={
            'label': 'العربية',
            'direction': 'rtl',
            'is_default': False,
            'is_active': True,
            'sort_order': 10,
        },
    )


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0004_localestring'),
    ]

    operations = [
        migrations.CreateModel(
            name='SiteLocale',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('code', models.CharField(max_length=16, unique=True)),
                ('label', models.CharField(max_length=64)),
                (
                    'direction',
                    models.CharField(
                        choices=[('ltr', 'Left-to-right'), ('rtl', 'Right-to-left')],
                        default='ltr',
                        max_length=3,
                    ),
                ),
                ('is_default', models.BooleanField(default=False)),
                ('is_active', models.BooleanField(default=True)),
                ('sort_order', models.PositiveIntegerField(default=0)),
            ],
            options={
                'db_table': 'cms_site_locales',
                'ordering': ['sort_order', 'code'],
            },
        ),
        migrations.RunPython(seed_default_locales, migrations.RunPython.noop),
    ]
