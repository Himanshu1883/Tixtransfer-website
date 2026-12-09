"""Recoverable supplier-catalog replacement. CMS tables are never reset."""
import json
from contextlib import contextmanager
from contextvars import ContextVar

from django.core import serializers
from django.db import transaction
from django.db.models.deletion import Collector
from django.db.models.signals import pre_save

from cms.public_cache import batch_public_cache_invalidation

from api.models import Category, Event, Performer, Tournament, Venue, ApiConnection, CatalogSyncRun, CatalogResetBackup

MODELS = (Category, Venue, Performer, Tournament, Event)
_preserved = ContextVar('catalog_reset_preserved', default=None)


def _delete_catalog(expected=None):
    collector = Collector(using='default')
    for model in reversed(MODELS):
        collector.collect(model.objects.all())
    # Django includes empty related querysets in its deletion plan. They do not
    # change non-catalog rows and must not block a recoverable reset.
    collector.fast_deletes = [query for query in collector.fast_deletes if query.exists()]
    collector.field_updates = {key: groups for key, groups in collector.field_updates.items()
        if any(group.exists() if hasattr(group, 'exists') else bool(group) for group in groups)}
    touched = {model for model, rows in collector.data.items() if rows} | {query.model for query in collector.fast_deletes}
    touched |= {field.model for field, value in collector.field_updates}
    if touched - set(MODELS):
        raise ValueError('Reset blocked: a non-catalog relationship would be changed.')
    if expected is not None:
        actual = {(model._meta.label_lower, str(obj.pk)) for model, objects in collector.data.items() for obj in objects}
        if collector.fast_deletes or actual != expected:
            raise ValueError('Catalog changed during backup. Nothing was reset; try again.')
    collector.delete()


def _validate_connection(connection):
    if not connection.enabled or not connection.token_encrypted:
        raise ValueError('Save and enable the production connection first.')
    if connection.base_url.rstrip('/') != 'https://externalapi.seatsbrokers.com':
        raise ValueError('Reset requires the approved production API URL.')


def reset_and_enqueue(connection):
    """Queue only; backup and deletion run in the worker, never in an HTTP request."""
    from api.services.catalog_jobs import catalog_lock, wake_local_worker
    with catalog_lock() as acquired:
        if not acquired:
            raise ValueError('Wait for the current catalog worker to stop.')
        with transaction.atomic():
            connection = ApiConnection.objects.select_for_update().get(pk=connection.pk)
            if CatalogSyncRun.objects.filter(status__in=['queued', 'running', 'stopping']).exists():
                raise ValueError('Stop all catalog syncs before resetting.')
            _validate_connection(connection)
            if CatalogResetBackup.objects.filter(restored=False, completed=False).exists():
                raise ValueError('A reset is pending. Resume its sync or restore its backup first.')
            connection.automated = False
            connection.next_run_at = None
            connection.save(update_fields=['automated', 'next_run_at'])
            run = CatalogSyncRun.objects.create(connection=connection, trigger='manual', scope='reset', start_page=1)
            transaction.on_commit(wake_local_worker)
            return run


def resume_reset(connection):
    """Publish the queued run and its backup link in the same transaction."""
    from api.services.catalog_jobs import enqueue
    with transaction.atomic():
        connection = ApiConnection.objects.select_for_update().get(pk=connection.pk)
        _validate_connection(connection)
        backup = CatalogResetBackup.objects.select_for_update().filter(
            restored=False, completed=False).order_by('-pk').first()
        if not backup:
            raise ValueError('There is no unfinished reset.')
        run, created = enqueue(connection, scope='reset')
        if created:
            backup.run = run
            backup.save(update_fields=['run'])
        return run


def prepare_reset(run):
    """Called only by the worker holding the catalog advisory lock."""
    with batch_public_cache_invalidation(), transaction.atomic():
        connection = ApiConnection.objects.select_for_update().get(pk=run.connection_id)
        _validate_connection(connection)
        if CatalogSyncRun.objects.exclude(pk=run.pk).filter(status__in=['queued','running','stopping']).exists():
            raise ValueError('Another catalog sync is active.')
        # A failed/cancelled reset resumes its import without clearing data again.
        previous = CatalogResetBackup.objects.filter(run=run, restored=False).first()
        if previous:
            return previous
        from api.services.seatsbrokers import SeatsBrokersClient, _extract_page_block
        client = SeatsBrokersClient(connection=connection)
        try:
            response = client.session.get(client.base_url + '/api/venues', params={'page': 1, 'limit': 1}, headers=client._headers(), timeout=10)
            response.raise_for_status()
            rows = _extract_page_block(response.json(), list_key='data').get('data')
            if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
                raise ValueError('Invalid catalog response')
        except Exception:
            raise ValueError('Production API verification failed. Nothing was reset.') from None
        objects = [obj for model in MODELS for obj in model.objects.select_for_update().all()]
        backup = CatalogResetBackup.objects.create(run=run, payload=json.loads(serializers.serialize('json', objects)), counts={m._meta.model_name:m.objects.count() for m in MODELS})
        _delete_catalog(expected={(obj._meta.label_lower, str(obj.pk)) for obj in objects})
        return backup


def restore_backup(backup_id):
    from api.services.catalog_jobs import catalog_lock
    with catalog_lock() as acquired:
        if not acquired:
            raise ValueError('Stop the catalog worker before restoring.')
        with batch_public_cache_invalidation(), transaction.atomic():
            list(ApiConnection.objects.select_for_update().filter(key='seatsbrokers'))
            if CatalogSyncRun.objects.filter(status__in=['queued', 'running', 'stopping']).exists():
                raise ValueError('Stop all catalog syncs before restoring.')
            backup = CatalogResetBackup.objects.select_for_update().get(pk=backup_id)
            if backup.restored:
                raise ValueError('This backup has already been restored.')
            if CatalogResetBackup.objects.filter(pk__gt=backup.pk).exists():
                raise ValueError('Only the most recent backup can be restored.')
            _delete_catalog()
            restored = list(serializers.deserialize('json', json.dumps(backup.payload)))
            parents = []
            # Save every category before restoring its parent (names are not tree order).
            for obj in restored:
                if isinstance(obj.object, Category):
                    parents.append((obj.object.pk, obj.object.parent_id))
                    obj.object.parent_id = None
                    obj.save()
            for pk, parent_id in parents:
                Category.objects.filter(pk=pk).update(parent_id=parent_id)
            for obj in restored:
                if not isinstance(obj.object, Category):
                    obj.save()
            backup.restored = True
            backup.save(update_fields=['restored'])
            ApiConnection.objects.filter(key='seatsbrokers').update(automated=False, next_run_at=None)


@contextmanager
def preserve_editorial_fields(reset=False):
    backup = CatalogResetBackup.objects.filter(restored=False).order_by('-pk').first()
    records = {(r['model'],str(r['pk'])):r['fields'] for r in backup.payload} if backup else {}
    categories = {(r['fields']['name'].casefold(),r['fields']['parent']):r['pk'] for r in backup.payload if r['model']=='api.category'} if backup else {}
    token = _preserved.set((records,categories,reset))
    try:
        yield
    finally:
        _preserved.reset(token)


def preserve_before_create(sender, instance, raw=False, **kwargs):
    context = _preserved.get()
    if raw or not context or not instance._state.adding:
        return
    records,categories,_ = context
    if sender is Category and instance.pk is None:
        instance.pk = categories.get((instance.name.casefold(),instance.parent_id))
    old = records.get((sender._meta.label_lower,str(instance.pk)))
    if not old:
        return
    fields = {'bg_image','storefront_href','accent_color','checkout_attendees','catalog_locked','name_locked','image_locked','slug','address'}
    if sender is Event and old.get('catalog_locked'):
        fields.update(field.name for field in sender._meta.concrete_fields if not field.is_relation and not field.primary_key and field.name not in {'synced_at', 'supplier_tickets_available', 'inventory_checked_at'})
    if old.get('name_locked'): fields.add('name')
    if old.get('image_locked'): fields.add('image')
    for name in fields:
        if name in old:
            setattr(instance,name,sender._meta.get_field(name).to_python(old[name]))

for model in MODELS:
    pre_save.connect(preserve_before_create,sender=model,weak=False,dispatch_uid='catalog.reset.preserve.'+model._meta.label_lower)


def reset_import_active():
    context = _preserved.get()
    return bool(context and context[2])
