"""Durable, bounded live metadata verification with conflict-safe restoration."""
from datetime import timedelta
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from api.models import User
from cms.models import PublicationDeliveryCheck, SitePage
from cms.editorial import authorise, EditorialError, fingerprint, page_rows, restore_revision
from cms.seo_operations import verify_revision, fetch_public_html, report_issue


def queue_delivery_check(revision, expected_revision, auto_restore=True):
    return PublicationDeliveryCheck.objects.create(revision=revision, expected_revision=expected_revision,
        due_at=timezone.now()+timedelta(minutes=2), auto_restore=auto_restore)


def run_delivery_checks(limit=20, fetch=fetch_public_html):
    now=timezone.now()
    ids=list(PublicationDeliveryCheck.objects.filter(
        Q(state='pending',due_at__lte=now)|Q(state='running',lease_until__lt=now)
    ).order_by('due_at').values_list('pk',flat=True)[:max(1,min(limit,100))])
    counts={}
    for pk in ids:
        now=timezone.now()
        with transaction.atomic():
            job=PublicationDeliveryCheck.objects.select_for_update().select_related('revision').get(pk=pk)
            if job.state not in ('pending','running') or (job.state=='running' and job.lease_until and job.lease_until>=now):continue
            if job.state=='pending' and job.due_at>now:continue
            if job.attempts>=3:
                job.state='failed';job.result={'reason':'Verification lease expired after the retry limit.'};job.save()
                report_issue('delivery_verification_failed',job.revision.page,job.result,'error')
                counts['failed']=counts.get('failed',0)+1
                continue
            job.state='running';job.attempts+=1;job.lease_until=now+timedelta(minutes=3);job.save()
            attempt=job.attempts
        actor=User.objects.filter(pk=job.revision.published_by).first()
        try:
            authorise(actor)
            page=SitePage.objects.get(pk=job.revision.page_id)
            if fingerprint(page_rows(page))!=job.expected_revision or job.revision.status!='published':
                result={'superseded':True,'reason':'A later edit changed the page; verification cannot restore this revision.'}
            else:result=verify_revision(job.revision_id,actor,fetch=fetch)
        except EditorialError as exc:
            result={'passed':False,'http_status':None,'failures':[str(exc)]}
        with transaction.atomic():
            # Lock the page before the job, matching the publisher's lock order.
            page=SitePage.objects.select_for_update().get(pk=job.revision.page_id)
            job=PublicationDeliveryCheck.objects.select_for_update().get(pk=pk)
            if job.state!='running' or job.attempts!=attempt:continue
            if result.get('superseded') or fingerprint(page_rows(page))!=job.expected_revision:
                job.state='superseded'
            elif result.get('passed'):job.state='passed'
            elif job.attempts<3:
                job.state='pending';job.due_at=timezone.now()+timedelta(minutes=2*job.attempts)
            elif job.auto_restore and result.get('http_status')==200 and result.get('rollback_safe',False):
                try:
                    restored=restore_revision(job.revision_id,actor)
                    job.state='restored';result['restored_revision']=restored.pk
                except EditorialError as exc:
                    job.state='blocked';result['restoration_error']=str(exc)
            else:job.state='failed'
            job.result=result;job.lease_until=None;job.save()
            if job.state in ('failed','blocked'):
                report_issue('delivery_verification_failed',page,{'job':job.pk,**result},'error')
            elif job.state=='passed':
                from cms.models import SEOIssue
                SEOIssue.objects.filter(page=page,kind='delivery_verification_failed').update(state='resolved')
            counts[job.state]=counts.get(job.state,0)+1
    return counts
