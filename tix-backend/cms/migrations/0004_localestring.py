from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0003_auth_page_type'),
    ]

    operations = [
        migrations.CreateModel(
            name='LocaleString',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('object_type', models.CharField(max_length=64)),
                ('object_id', models.CharField(max_length=64)),
                ('field_name', models.CharField(max_length=64)),
                ('locale', models.CharField(max_length=16)),
                ('value', models.TextField()),
            ],
            options={
                'db_table': 'cms_locale_strings',
                'ordering': ['object_type', 'object_id', 'field_name', 'locale'],
            },
        ),
        migrations.AddConstraint(
            model_name='localestring',
            constraint=models.UniqueConstraint(
                fields=('object_type', 'object_id', 'field_name', 'locale'),
                name='uniq_cms_locale_string',
            ),
        ),
    ]
