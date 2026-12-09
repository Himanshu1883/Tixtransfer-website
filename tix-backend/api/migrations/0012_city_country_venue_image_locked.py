from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0011_event_catalog_locked'),
    ]

    operations = [
        migrations.AddField(
            model_name='venue',
            name='image_locked',
            field=models.BooleanField(
                default=False,
                help_text='When set, SeatsBrokers sync will not replace image.',
            ),
        ),
        migrations.CreateModel(
            name='City',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('slug', models.SlugField(max_length=120, unique=True)),
                ('name', models.CharField(max_length=255)),
                ('subtitle', models.CharField(blank=True, default='', max_length=255)),
                ('body', models.TextField(blank=True, default='')),
                ('image', models.CharField(blank=True, default='', max_length=1024)),
                (
                    'image_locked',
                    models.BooleanField(
                        default=False,
                        help_text='When set, seed will not replace the image URL.',
                    ),
                ),
                ('is_published', models.BooleanField(default=True)),
                ('sort_order', models.PositiveIntegerField(default=0)),
            ],
            options={
                'verbose_name_plural': 'cities',
                'db_table': 'cities',
                'ordering': ['sort_order', 'name'],
            },
        ),
        migrations.CreateModel(
            name='Country',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('slug', models.SlugField(max_length=120, unique=True)),
                ('name', models.CharField(max_length=255)),
                ('body', models.TextField(blank=True, default='')),
                ('image', models.CharField(blank=True, default='', max_length=1024)),
                (
                    'image_locked',
                    models.BooleanField(
                        default=False,
                        help_text='When set, seed will not replace the image URL.',
                    ),
                ),
                ('is_published', models.BooleanField(default=True)),
                ('sort_order', models.PositiveIntegerField(default=0)),
            ],
            options={
                'verbose_name_plural': 'countries',
                'db_table': 'countries',
                'ordering': ['sort_order', 'name'],
            },
        ),
    ]
