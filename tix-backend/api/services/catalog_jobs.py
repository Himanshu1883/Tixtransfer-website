"""Durable catalog queue; a dedicated DB advisory lock prevents overlapping workers."""
from contextlib import contextmanager
from datetime import timedelta
from zoneinfo import ZoneInfo
import time
import hashlib
from django.conf import settings
from django.db import connections, transaction, IntegrityError, OperationalError
from django.db.models.signals import post_save
from django.db.models import Q
from django.utils import timezone
from api.models import ApiConnection, CatalogSyncRun, Category, Event, Performer, Tournament, Venue


SYNC_SCOPES = ('all', 'categories', 'venues', 'performers', 'tournaments', 'events')


def _database_failure_detail(exc):
    # Driver messages may contain SQL or values. Only expose the numeric code and
    # our own explanation, never raw exception text.
    cause = exc.__cause__ or exc
    code = cause.args[0] if cause.args and type(cause.args[0]) is int else None
    explanations = {
        1054: 'Database column missing. Check that all migrations are applied.',
        1146: 'Database table missing. Check that all migrations are applied.',
        1364: 'Database column has no default. Check schema and migrations.',
        1205: 'Database lock wait timed out. Check competing writes and long transactions.',
        1213: 'Database deadlock. Check competing writes before retrying.',
        1040: 'Database connection limit reached.',
        1044: 'Database access denied for the configured account.',
        1045: 'Database authentication failed.',
        1142: 'Database account lacks permission for this operation.',
        2006: 'Database connection closed by the server.',
        2013: 'Database connection lost during the query.',
    }
    detail = explanations.get(code, 'Database operation failed. Check database logs and schema.')
    return f'MySQL error {code}: {detail}' if code is not None else detail


def next_midnight_ist(now=None):
    local = (now or timezone.now()).astimezone(ZoneInfo('Asia/Kolkata'))
    return (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)


@contextmanager
def catalog_lock():
    # Separate connection: sync helpers close old ORM connections between pages.
    db = connections['default'].copy(alias='catalog_lock')
    acquired = False
    database_name = str(connections['default'].settings_dict['NAME'])
    lock_name = 'catalog_sync_' + hashlib.sha256(database_name.encode()).hexdigest()[:32]
    try:
        if db.vendor != 'mysql':
            raise RuntimeError('Catalog workers require MySQL advisory locks.')
        with db.cursor() as cursor:
            cursor.execute("SELECT GET_LOCK(%s, 0)", [lock_name])
            acquired = cursor.fetchone()[0] == 1
        yield acquired
    finally:
        if acquired:
            with db.cursor() as cursor:
                cursor.execute("SELECT RELEASE_LOCK(%s)", [lock_name])
        db.close()


def wake_local_worker():
    """Local development has no Supervisor; queued jobs still need a worker."""
    if not getattr(settings, 'CATALOG_SYNC_AUTOSTART', False):
        return
    import logging
    import subprocess
    import sys
    try:
        subprocess.Popen(
            [sys.executable, str(settings.BASE_DIR / 'manage.py'), 'catalog_sync_worker', '--once'],
            cwd=str(settings.BASE_DIR), stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        logging.getLogger(__name__).exception('Could not start the local catalog worker.')




def enqueue(connection, trigger='manual', scope='all', start_page=1):
    if scope not in (*SYNC_SCOPES, 'reset'):
        raise ValueError('Choose a valid catalog type.')
    with transaction.atomic():
        connection = ApiConnection.objects.select_for_update().get(pk=connection.pk)
        if not connection.enabled or not connection.token_encrypted:
            raise ValueError('Save and enable an API connection with a token first.')
        connection.get_token()  # Fail before queueing if this deployment cannot decrypt the saved key.
        if trigger == 'scheduled' and (not connection.automated or (connection.next_run_at and connection.next_run_at > timezone.now())):
            return None, False
        from api.models import CatalogResetBackup
        if scope != 'reset' and CatalogResetBackup.objects.filter(restored=False, completed=False).exists():
            raise ValueError('Use Resume unfinished reset sync or restore its backup first.')
        active = connection.runs.filter(status__in=['queued', 'running', 'stopping']).first()
        if active:
            return active, False
        run = CatalogSyncRun.objects.create(connection=connection, trigger=trigger, scope=scope, start_page=start_page)
        transaction.on_commit(wake_local_worker)
        return run, True


class SyncStopped(Exception):
    """Cooperative cancellation at a safe checkpoint."""


def stop_run(connection, run_id):
    with transaction.atomic():
        connection = ApiConnection.objects.select_for_update().get(pk=connection.pk)
        run = connection.runs.filter(pk=run_id).first()
        if not run:
            return False
        now = timezone.now()
        cancelled = connection.runs.filter(pk=run.pk, status='queued').update(
            status='cancelled', finished_at=now, progress='Cancelled before sync started.')
        stopping = connection.runs.filter(pk=run.pk, status='running').update(
            status='stopping', progress='Stop requested. Waiting for the current request or batch to finish.')
        if (cancelled or stopping) and connection.automated:
            connection.next_run_at = next_midnight_ist(now)
            connection.save(update_fields=['next_run_at'])
        return bool(cancelled or stopping)


def _import_event_page_copy(save_progress, check_stop):
    """After the events sync: new fixtures' pages get their editorial copy from the live site
    (cms/content/event_storefront_import.py). Its failures never fail the catalog sync."""
    from cms.content.event_storefront_import import import_pending_event_storefronts

    try:
        stats = import_pending_event_storefronts(log=save_progress, should_stop=check_stop)
    except SyncStopped:
        raise
    except Exception as exc:  # noqa: BLE001 - the catalog itself synced fine
        save_progress(f'Catalog synced; event page copy import skipped ({type(exc).__name__}).')
        return
    save_progress(f'Event page copy: {stats["imported"]} imported, {stats["missing"]} without a live page.')


def execute(run):
    from api.services.seatsbrokers import SeatsBrokersClient
    from api.services.sync import sync_events, sync_tournaments, sync_venues, sync_performers
    counts = {}
    seen = {}
    last_progress_write = 0.0
    models = {Category: 'categories', Venue: 'venues', Performer: 'performers', Tournament: 'tournaments', Event: 'events'}
    def check_stop():
        if CatalogSyncRun.objects.filter(pk=run.pk, status='stopping').exists():
            raise SyncStopped()

    def save_progress(message=None):
        nonlocal last_progress_write
        now_monotonic = time.monotonic()
        if message is None and now_monotonic - last_progress_write < 1:
            return
        last_progress_write = now_monotonic
        values = {'counts': counts, 'heartbeat_at': timezone.now()}
        if message is not None:
            values['progress'] = message[:500]
        CatalogSyncRun.objects.filter(pk=run.pk).update(**values)
        # Only interrupt outside post_save: raising there can roll back an upsert.
        if message is not None:
            check_stop()
    def saved(sender, instance, created, **kwargs):
        key = models[sender]
        identity = (key, instance.pk)
        if identity in seen:
            return
        seen[identity] = True
        row = counts.setdefault(key, {'synced': 0, 'added': 0, 'replaced': 0})
        row['synced'] += 1
        row['added' if created else 'replaced'] += 1
        save_progress()
    now = timezone.now()
    if not CatalogSyncRun.objects.filter(pk=run.pk, status='queued').update(
        status='running', started_at=now, heartbeat_at=now):
        return
    for model in models:
        post_save.connect(saved, sender=model, weak=False)
    try:
        check_stop()
        from api.services.catalog_reset import prepare_reset, preserve_editorial_fields
        if run.scope == 'reset':
            save_progress('Verifying production API and preparing recoverable reset…')
            prepare_reset(run)
            run.connection.refresh_from_db()
            if not run.connection.enabled or run.connection.base_url.rstrip('/') != 'https://externalapi.seatsbrokers.com':
                raise ValueError('Production connection changed during reset.')
            check_stop()
        from cms.public_cache import batch_public_cache_invalidation
        # Keep storefront caches warm while rows are saved. Publish once on exit,
        # including failure/cancellation so partially committed updates are visible.
        with batch_public_cache_invalidation(defer_catalog=True), preserve_editorial_fields(reset=run.scope == 'reset'):
            client = SeatsBrokersClient(connection=run.connection, cancel_check=check_stop)
            if run.scope in ('all', 'reset', 'venues'):
                def venues_saved(added, replaced, identities):
                    row = counts.setdefault('venues', {'synced': 0, 'added': 0, 'replaced': 0})
                    row['synced'] += added + replaced
                    row['added'] += added
                    row['replaced'] += replaced
                    for identity in identities:
                        seen[('venues', identity)] = True
                sync_venues(client, log=save_progress, start_page=run.start_page, on_saved=venues_saved)
            if run.scope == 'categories':
                sync_tournaments(client, log=save_progress, categories_only=True)
            if run.scope == 'performers':
                sync_performers(client, log=save_progress)
            if run.scope in ('all', 'reset', 'tournaments'):
                sync_tournaments(client, log=save_progress)
            if run.scope in ('all', 'reset', 'events'):
                def record_unchanged(number):
                    row = counts.setdefault('events', {'synced': 0, 'added': 0, 'replaced': 0})
                    row['synced'] += number
                    row['unchanged'] = row.get('unchanged', 0) + number

                def events_saved(added, replaced):
                    row = counts.setdefault('events', {'synced': 0, 'added': 0, 'replaced': 0})
                    row['synced'] += added + replaced
                    row['added'] += added
                    row['replaced'] += replaced

                sync_events(client, log=save_progress, start_page=run.start_page,
                    on_unchanged=record_unchanged, on_saved=events_saved)
                if run.scope != 'reset' and getattr(settings, 'CATALOG_SYNC_IMPORT_EVENT_COPY', False):
                    _import_event_page_copy(save_progress, check_stop)
        if not CatalogSyncRun.objects.filter(pk=run.pk, status='running').update(status='completed', finished_at=timezone.now(), progress='Catalog sync completed.'):
            check_stop()
        from api.models import CatalogResetBackup
        CatalogResetBackup.objects.filter(run=run).update(completed=True)
    except SyncStopped:
        CatalogSyncRun.objects.filter(pk=run.pk).update(status='cancelled', finished_at=timezone.now(), progress='Stopped by admin. Saved records and counts are retained.')
    except Exception as exc:
        import logging
        import traceback
        # Record code locations, never provider exception text (which can contain credentials).
        database_detail = _database_failure_detail(exc) if isinstance(exc, (OperationalError, IntegrityError)) else ''
        logging.getLogger(__name__).error(
            'Catalog sync failed: run=%s scope=%s type=%s database=%s stack=%s',
            run.pk, run.scope, type(exc).__name__,
            database_detail,
            ''.join(traceback.format_tb(exc.__traceback__)))
        detail = ('Database constraint conflict. Check catalog worker logs for the failing write.'
                  if isinstance(exc, IntegrityError) else 'sync failed. Check connection settings and provider availability.')
        if isinstance(exc, OperationalError):
            detail = database_detail
        from api.services.connection_secrets import ConnectionSecretError
        if isinstance(exc, ConnectionSecretError):
            detail = str(exc)  # Fixed local message; contains no provider response or secret.
        status_code = getattr(exc, 'status_code', None)
        if isinstance(status_code, int):
            explanations = {
                401: 'Supplier authentication failed. Check the saved API key.',
                403: 'Supplier denied the request. Check API permissions and supported request parameters.',
                429: 'Supplier rate limit reached. Wait before retrying.',
            }
            detail = f'Supplier HTTP {status_code}: ' + explanations.get(
                status_code, 'Supplier request failed. Check provider availability.')
        # Provider exceptions may contain headers/body/URLs. Never persist secrets or response text.
        stopped = CatalogSyncRun.objects.filter(pk=run.pk, status='stopping').update(status='cancelled', finished_at=timezone.now(), progress='Stopped by admin. Saved records and counts are retained.')
        if not stopped:
            CatalogSyncRun.objects.filter(pk=run.pk).update(status='failed', finished_at=timezone.now(), error=f'{type(exc).__name__}: {detail}', progress='Sync stopped. Saved records and counts are retained.')
    finally:
        CatalogSyncRun.objects.filter(pk=run.pk).update(counts=counts)
        for model in models:
            post_save.disconnect(saved, sender=model)
        connection = ApiConnection.objects.get(pk=run.connection_id)
        if connection.automated and run.trigger == 'scheduled':
            ApiConnection.objects.filter(pk=connection.pk).update(next_run_at=next_midnight_ist())


def worker_once():
    now = timezone.now()
    # Inventory can hold the shared supplier lock while this worker is healthy.
    ApiConnection.objects.filter(Q(worker_seen_at__isnull=True) |
        Q(worker_seen_at__lt=now - timedelta(seconds=60))).update(worker_seen_at=now)
    with catalog_lock() as acquired:
        if not acquired:
            return False
        # Owning the lock proves the previous worker no longer owns an in-flight run.
        CatalogSyncRun.objects.filter(status='stopping').update(status='cancelled', finished_at=now, progress='Stop completed after previous worker exited.')
        CatalogSyncRun.objects.filter(status='running').update(status='failed', finished_at=now, error='Previous worker stopped. Start a new sync to resume updating the catalog.')
        for connection in ApiConnection.objects.filter(enabled=True, automated=True):
            if connection.next_run_at is None:
                connection.next_run_at = next_midnight_ist(now)
                connection.save(update_fields=['next_run_at'])
            if connection.next_run_at <= now:
                enqueue(connection, trigger='scheduled')
        run = CatalogSyncRun.objects.filter(status='queued', connection__enabled=True).select_related('connection').order_by('id').first()
        if run:
            execute(run)
        return bool(run)
