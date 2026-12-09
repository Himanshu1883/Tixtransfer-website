"""Adopt the legacy `url_redirects` table without touching existing rows.

Databases that already have the table (migrated from the old admin) keep it exactly as it is;
any other database (tests, a fresh server) gets an empty one. Reversing never drops it.
"""
from django.db import migrations, models


def create_table_if_missing(apps, schema_editor):
    model = apps.get_model('cms', 'UrlRedirect')
    if model._meta.db_table not in schema_editor.connection.introspection.table_names():
        schema_editor.create_model(model)


class Migration(migrations.Migration):
    dependencies = [
        ('cms', '0091_merge_event_defaults'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.CreateModel(
                    name='UrlRedirect',
                    fields=[
                        ('id', models.AutoField(primary_key=True, serialize=False)),
                        ('source_url', models.TextField()),
                        ('target_url', models.TextField(blank=True)),
                        ('status_code', models.IntegerField(default=301)),
                        ('status', models.BooleanField(default=True)),
                        ('sitemap_status', models.BooleanField(default=True)),
                        ('add_by', models.IntegerField(default=1)),
                        ('created_at', models.DateTimeField(auto_now_add=True)),
                        ('updated_at', models.DateTimeField(auto_now=True, null=True)),
                    ],
                    options={'db_table': 'url_redirects', 'ordering': ['-id']},
                ),
            ],
            database_operations=[],
        ),
        # Runs after the model is in the migration state, so it can be looked up here.
        # atomic=False: it may CREATE TABLE, and MySQL can't run DDL inside a transaction.
        migrations.RunPython(create_table_if_missing, migrations.RunPython.noop, atomic=False),
    ]
