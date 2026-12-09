from django.db import migrations, models


def create_categories_table(apps, schema_editor):
    performer = apps.get_model('api', 'Performer')
    through = performer._meta.get_field('categories').remote_field.through
    if schema_editor.connection.vendor != 'mysql':
        schema_editor.create_model(through)
        return
    connection = schema_editor.connection
    quote = connection.ops.quote_name
    table = through._meta.db_table
    with connection.cursor() as cursor:
        # A failed MySQL migration may leave the newly created table behind.
        if table in connection.introspection.table_names(cursor):
            cursor.execute(f'SELECT COUNT(*) FROM {quote(table)}')
            if cursor.fetchone()[0]:
                raise RuntimeError(f'{table} already contains data; inspect it before retrying migration 0043.')
            cursor.execute(f'DROP TABLE {quote(table)}')
        cursor.execute('SHOW FULL COLUMNS FROM %s WHERE Field = %%s' % quote(performer._meta.db_table), ['performer_id'])
        column = cursor.fetchone()
        if not column or not column[2]:
            raise RuntimeError('Cannot determine performers.performer_id collation')
        collation = column[2]
        cursor.execute('SELECT CHARACTER_SET_NAME FROM information_schema.COLLATIONS WHERE COLLATION_NAME = %s', [collation])
        charset_row = cursor.fetchone()
        if not charset_row:
            raise RuntimeError('Cannot determine performer character set')
        charset = charset_row[0]
        cursor.execute('SHOW COLUMNS FROM %s WHERE Field = %%s' % quote('categories'), ['id'])
        category_column = cursor.fetchone()
        if not category_column:
            raise RuntimeError('Cannot determine categories.id type')
        # Values are obtained from MySQL metadata and quoted as identifiers.
        cursor.execute(
            f'CREATE TABLE {quote(table)} ('
            f'{quote("id")} bigint NOT NULL AUTO_INCREMENT PRIMARY KEY, '
            f'{quote("performer_id")} {column[1]} CHARACTER SET {quote(charset)} COLLATE {quote(collation)} NOT NULL, '
            f'{quote("category_id")} {category_column[1]} NOT NULL, '
            f'UNIQUE ({quote("performer_id")}, {quote("category_id")}), '
            f'FOREIGN KEY ({quote("performer_id")}) REFERENCES {quote("performers")} ({quote("performer_id")}), '
            f'FOREIGN KEY ({quote("category_id")}) REFERENCES {quote("categories")} ({quote("id")})'
            ') ENGINE=InnoDB'
        )


def drop_categories_table(apps, schema_editor):
    performer = apps.get_model('api', 'Performer')
    schema_editor.delete_model(performer._meta.get_field('categories').remote_field.through)


class Migration(migrations.Migration):
    dependencies = [('api', '0042_contactenquiry')]
    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[migrations.AddField(model_name='performer', name='categories',
                field=models.ManyToManyField(blank=True, related_name='performers', to='api.category'))],
            database_operations=[],
        ),
        migrations.RunPython(create_categories_table, drop_categories_table),
        migrations.AddField(model_name='performer', name='schema_type', field=models.CharField(
            blank=True, choices=[('person', 'Person'), ('music_group', 'Music group'),
                ('sports_team', 'Sports team'), ('other', 'Other')], default='',
            help_text='Entity type used for structured data. Leave blank when unknown.', max_length=16)),
    ]
