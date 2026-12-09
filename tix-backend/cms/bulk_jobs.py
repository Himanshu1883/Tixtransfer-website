"""Durable, bounded CMS publication work; no payment or inventory rollback."""
from django.db import transaction
from api.models import User
from cms.models import EditorialBulkJob,EditorialRevision,CMSWriteAudit,SitePage
from cms.editorial import authorise,EditorialError,publish_revisions,restore_revisions,page_rows,fingerprint,prepare_changes


def journal(job,actor,action,before,after):
    CMSWriteAudit.objects.create(object_type='cms.editorialbulkjob',object_id=str(job.pk),actor_id=str(actor.pk),
        source='cms.bulk_jobs',action=action,changes=[{'field':'job','before':before,'after':after}])


@transaction.atomic
def queue_job(ids,actor,reason,accept_warnings=False,operation='publish'):
    authorise(actor)
    if operation not in ('publish','restore') or not reason.strip() or len(reason)>500:
        raise EditorialError('Choose an operation and enter a reason of up to 500 characters.')
    ids=list(dict.fromkeys(ids))
    if not ids or len(ids)>5000:raise EditorialError('Select 1–5,000 revisions.')
    rows=list(EditorialRevision.objects.select_for_update().filter(pk__in=ids).order_by('page_id','pk'))
    if len(rows)!=len(ids) or len({r.page_id for r in rows})!=len(rows):
        raise EditorialError('Select exactly one existing revision per page.')
    allowed=('draft',) if operation=='publish' else ('published','verified')
    if any(r.status not in allowed for r in rows):raise EditorialError('Some revisions are not eligible for this operation.')
    # Validate the entire frozen set before queueing. Execution rechecks every page.
    for revision in rows:
        page=SitePage.objects.select_for_update().get(pk=revision.page_id)
        current=page_rows(page,lock=True)
        if operation=='publish':
            if fingerprint(current)!=revision.base_revision:raise EditorialError('A draft conflicts with a newer edit.')
            _,warnings=prepare_changes(current,revision.changes)
            if warnings and not accept_warnings:raise EditorialError('Review and accept the draft warnings.')
        elif any((c['object_type'],c['object_id']) not in current or getattr(current[(c['object_type'],c['object_id'])],c['field'])!=c['value'] for c in revision.changes):
            raise EditorialError('A later edit conflicts with restoration.')
    job=EditorialBulkJob.objects.create(actor_id=str(actor.pk),reason=reason,operation=operation,
        revision_ids=[r.pk for r in rows],accept_warnings=accept_warnings)
    journal(job,actor,'queue',None,{'operation':operation,'revision_ids':job.revision_ids,'reason':reason})
    return job


@transaction.atomic
def control_job(job_id,actor,action):
    authorise(actor)
    job=EditorialBulkJob.objects.select_for_update().get(pk=job_id)
    before=job.state
    transitions={'pause':({'queued'},'paused'),'resume':({'paused','blocked'},'queued'),'cancel':({'queued','paused','blocked'},'cancelled')}
    if action not in transitions or job.state not in transitions[action][0]:
        raise EditorialError('This action is not available in the current job state.')
    job.state=transitions[action][1];job.error='';job.save(update_fields=['state','error','updated_at'])
    journal(job,actor,action,before,job.state)
    return job


def run_bulk_jobs(limit=25):
    """One committed page per step. Row locks prevent duplicate workers and crash replay.

    Restore jobs run as one transaction: a later edit aborts the entire restoration.
    Pause/cancel waits only for the current page (or atomic restoration) to finish.
    """
    result={'published':0,'restored':0,'blocked':0}
    from cms.worker_locks import renew_worker
    for _ in range(max(1,min(limit,100))):
        renew_worker()
        with transaction.atomic():
            job=EditorialBulkJob.objects.select_for_update().filter(state='queued').order_by('pk').first()
            if job is None:break
            actor=User.objects.filter(pk=job.actor_id).first()
            pending=[pk for pk in job.revision_ids if pk not in job.completed_ids]
            if job.operation == 'seo':
                pending = [target for target in job.plan['targets'] if target['page_id'] not in job.completed_ids]
            if not pending:
                job.state = 'completed'
                job.save(update_fields=['state', 'updated_at'])
                continue
            try:
                authorise(actor)
                # Inner savepoint ensures a validation failure never leaves a partial page/batch.
                from cms.write_audit import audit_actor
                with transaction.atomic(), audit_actor(actor, 'cms.bulk_jobs'):
                    if job.operation == 'seo':
                        from cms.bulk_indexing import publish_seo_target
                        row = publish_seo_target(job, actor, pending[0])
                        job.revision_ids = [*job.revision_ids, row.pk]
                        done = [pending[0]['page_id']]
                        result['published'] += 1
                    elif job.operation=='restore':
                        restore_revisions(pending,actor)
                        done=pending;result['restored']+=len(done)
                    else:
                        row=EditorialRevision.objects.get(pk=pending[0])
                        if row.status!='draft':raise EditorialError('A queued draft changed state outside this job. Review it before continuing.')
                        publish_revisions([row.pk],actor,job.accept_warnings)
                        done=[row.pk];result['published']+=1
            except (EditorialError,EditorialRevision.DoesNotExist,SitePage.DoesNotExist) as exc:
                job.state='blocked';job.error=str(exc)[:500];job.save(update_fields=['state','error','updated_at'])
                if actor:journal(job,actor,'blocked',None,{'error':job.error})
                result['blocked']+=1
                continue
            job.completed_ids=[*job.completed_ids,*done]
            job.state='completed' if len(job.completed_ids)==job.total else 'queued'
            job.save(update_fields=['revision_ids','completed_ids','state','updated_at'])
            journal(job,actor,'progress',None,{'completed_revision_ids': [row.pk] if job.operation == 'seo' else done,
                'completed_page_ids': done if job.operation == 'seo' else [], 'state':job.state})
    return result
