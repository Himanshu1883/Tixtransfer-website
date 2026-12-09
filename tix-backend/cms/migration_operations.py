"""Frozen schema compatibility operation for migration 0040.

Imported catalogues may use a different collation from the database default.
MySQL DDL is not transactional: a failed deferred FK can leave both new tables.
Only this migration opts into validated recovery; never fake a migration or drop data.
"""
import re
from django.db import migrations


def _columns(connection, table):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, CHARACTER_SET_NAME, "
            "COLLATION_NAME, EXTRA FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s", [table])
        return {row[0]: {'type': row[1], 'nullable': row[2] == 'YES',
                        'charset': row[3], 'collation': row[4], 'extra': row[5]}
                for row in cursor.fetchall()}


def _type(value):
    # MySQL 8 omits legacy integer display widths; they do not change storage.
    value = value.lower().replace(' auto_increment', '').strip()
    value = re.sub(r'\binteger\b', 'int', value)
    if value in {'bool', 'boolean'}:
        return 'tinyint'
    return re.sub(r'\b(tinyint|smallint|mediumint|int|bigint)\(\d+\)', r'\1', value)


def _identifier(value):
    if not value or not re.fullmatch(r'[a-zA-Z0-9_]+', value):
        raise RuntimeError('Unexpected database character set/collation; manual schema review required.')
    return value


class CatalogueCompatibleCreateModel(migrations.CreateModel):
    """Create normally, or resume a matching MySQL table left by failed 0040 DDL."""

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        connection = schema_editor.connection
        if connection.vendor != 'mysql':
            return super().database_forwards(app_label, schema_editor, from_state, to_state)
        model = to_state.apps.get_model(app_label, self.name)
        if not self.allow_migrate_model(connection.alias, model):
            return
        table = model._meta.db_table
        if table not in {'cms_event_lifecycle', 'cms_live_modules'}:
            raise RuntimeError('This recovery operation is restricted to CMS migration 0040.')
        relations = []
        for field in model._meta.local_fields:
            if not field.remote_field or not getattr(field, 'db_constraint', False):
                continue
            target = field.target_field
            parent = target.model._meta.db_table
            actual = _columns(connection, parent).get(target.column)
            if not actual or _type(actual['type']) != _type(field.db_type(connection)):
                raise RuntimeError(f'{table}.{field.column}: parent key type differs from migration state; schema review required.')
            relations.append((field, parent, target, actual))
        existing = _columns(connection, table)
        if existing:
            self._resume(schema_editor, model, existing, relations)
            return
        # ForeignKey.db_parameters reads collation from its historical target field.
        # Restore it immediately; only the new child column gets this DB collation.
        originals = [(target, target.db_collation) for _, _, target, actual in relations if actual['collation']]
        try:
            for _, _, target, actual in relations:
                if actual['collation']:
                    target.db_collation = _identifier(actual['collation'])
            super().database_forwards(app_label, schema_editor, from_state, to_state)
        finally:
            for target, collation in originals:
                target.db_collation = collation

    def _resume(self, editor, model, existing, relations):
        connection = editor.connection
        table = model._meta.db_table
        fields = {field.column: field for field in model._meta.local_fields}
        if set(existing) != set(fields):
            raise RuntimeError(f'{table}: unexpected columns in partially migrated table; no data was deleted. Schema review required.')
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(cursor, table)
        # Do not silently accept an unrelated or damaged table just because its name exists.
        for column, field in fields.items():
            actual = existing[column]
            if _type(actual['type']) != _type(field.db_type(connection)) or actual['nullable'] != field.null:
                raise RuntimeError(f'{table}.{column}: unexpected type/nullability; schema review required.')
            if field.primary_key or field.unique:
                flag = 'primary_key' if field.primary_key else 'unique'
                if not any(info.get(flag) and info['columns'] == [column] for info in constraints.values()):
                    raise RuntimeError(f'{table}.{column}: required {flag} constraint is missing; schema review required.')
            if field.primary_key and 'auto_increment' not in actual['extra']:
                raise RuntimeError(f'{table}.{column}: expected auto-increment primary key; schema review required.')
        quote = editor.quote_name
        pending = []
        for field, parent, target, actual in relations:
            found = [info for info in constraints.values() if info.get('foreign_key') and info['columns'] == [field.column]]
            if any(tuple(info['foreign_key']) != (parent, target.column) for info in found):
                raise RuntimeError(f'{table}.{field.column}: unexpected foreign key; schema review required.')
            child = existing[field.column]
            mismatch = child['collation'] != actual['collation'] or child['charset'] != actual['charset']
            if found and mismatch:
                raise RuntimeError(f'{table}.{field.column}: existing constraint has incompatible collation; schema review required.')
            # Validate data before any ALTER; never delete or reassign orphan rows.
            with connection.cursor() as cursor:
                cursor.execute(
                    f'SELECT 1 FROM {quote(table)} child LEFT JOIN {quote(parent)} parent '
                    f'ON child.{quote(field.column)} = parent.{quote(target.column)} '
                    f'WHERE child.{quote(field.column)} IS NOT NULL AND parent.{quote(target.column)} IS NULL LIMIT 1'
                    if not mismatch else
                    f'SELECT 1 FROM {quote(table)} child LEFT JOIN {quote(parent)} parent '
                    f'ON CONVERT(child.{quote(field.column)} USING {_identifier(actual["charset"])}) '
                    f'COLLATE {_identifier(actual["collation"])} = parent.{quote(target.column)} '
                    f'WHERE child.{quote(field.column)} IS NOT NULL AND parent.{quote(target.column)} IS NULL LIMIT 1')
                if cursor.fetchone():
                    raise RuntimeError(f'{table}.{field.column}: orphan records exist; no data was deleted. Resolve ownership before retrying.')
            pending.append((field, actual, mismatch, bool(found)))
        for field, actual, mismatch, found in pending:
            if mismatch:
                charset = _identifier(actual['charset'])
                collation = _identifier(actual['collation'])
                null = 'NULL' if field.null else 'NOT NULL'
                editor.execute(f'ALTER TABLE {quote(table)} MODIFY COLUMN {quote(field.column)} '
                               f'{field.db_type(connection)} CHARACTER SET {charset} COLLATE {collation} {null}')
            if not found:
                editor.deferred_sql.append(editor._create_fk_sql(model, field, '_fk_%(to_table)s_%(to_column)s'))
