"""Durable import jobs serviced by the existing editorial worker or an immediate wake-up."""
import logging
import subprocess
import sys
from django.conf import settings
from django.db import transaction
from django.core.files.uploadedfile import SimpleUploadedFile
from cms.models import MetaImportBatch
from cms.editorial import authorise
from cms.worker_locks import exclusive_worker, renew_worker


def wake_worker():
    try:
        subprocess.Popen([sys.executable, str(settings.BASE_DIR / 'manage.py'), 'run_meta_import_jobs'],
                         cwd=str(settings.BASE_DIR), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        logging.getLogger(__name__).exception('Could not wake metadata worker; queued jobs remain available for retry.')


@exclusive_worker('meta-imports')
def run_jobs():
    from api.models import User
    from dashboard.cms.meta_bulk import read_workbook, preview_rows
    from dashboard.cms.meta_bilingual import publish_batch
    from cms.public_cache import batch_public_cache_invalidation
    # Interrupted work is safe to retry: publication and its final status commit together.
    while True:
        batch = MetaImportBatch.objects.filter(status__in=['queued_preview','validating','queued_publish','publishing']).order_by('pk').first()
        if batch is None: break
        renew_worker()
        try:
            actor = User.objects.get(pk=batch.actor_id)
            authorise(actor)
            if batch.status in ('queued_preview','validating'):
                batch.status = 'validating'; batch.save(update_fields=['status','updated_at'])
                rows = read_workbook(SimpleUploadedFile(batch.filename,bytes(batch.workbook)))
                batch.row_count = len(rows)
                batch.save(update_fields=['row_count'])
                batch.preview = preview_rows(rows,batch.category)
                batch.status = 'ready' if batch.preview else 'unchanged'
                batch.error = ''
                if batch.preview and batch.job_options.get('auto_publish'):
                    # Uploaded with "Publish on upload": publish in this same worker pass.
                    batch.status = 'queued_publish'
                batch.save()
            else:
                batch.status = 'publishing';batch.save(update_fields=['status','updated_at'])
                with batch_public_cache_invalidation(), transaction.atomic():
                    batch = MetaImportBatch.objects.select_for_update().get(pk=batch.pk)
                    batch.status = 'ready'
                    publish_batch(batch,actor,batch.job_options.get('reason',''),batch.job_options.get('confirm',False))
        except Exception as exc:
            logging.getLogger(__name__).exception('Metadata import %s failed',batch.pk)
            from cms.editorial import EditorialError
            message = str(exc) if isinstance(exc,EditorialError) else 'Processing failed. No changes from this publication were committed. Retry the original workbook or contact an administrator.'
            MetaImportBatch.objects.filter(pk=batch.pk).exclude(status='published').update(status='rejected',error=message)
