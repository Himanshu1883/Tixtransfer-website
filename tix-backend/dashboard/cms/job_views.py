from django.contrib import messages
from django.core import signing
from django.shortcuts import render,redirect,get_object_or_404
from cms.models import EditorialBulkJob,EditorialRevision,CMSWorkerRun
from cms.bulk_jobs import queue_job,control_job
from cms.editorial import authorise,EditorialError
from dashboard.auth import admin_required
from dashboard.views import _base_context
from dashboard.query import paginate,querystring

@admin_required
def bulk_jobs(request):
    authorise(request.dashboard_user)
    preview=[];token=''
    if request.method=='POST':
        try:
            action=request.POST.get('action')
            if action=='preview':
                ids=request.POST.get('revision_ids','').replace(',',' ').split()
                if not ids or len(ids)>5000 or any(not v.isdigit() for v in ids):raise EditorialError('Enter 1–5,000 draft revision IDs.')
                preview=list(EditorialRevision.objects.select_related('page').filter(pk__in=ids).order_by('page_id'))
                if len(preview)!=len(set(ids)) or any(r.status!='draft' for r in preview):raise EditorialError('Every selected revision must be an existing draft.')
                token=signing.dumps({'actor':str(request.dashboard_user.pk),'ids':[r.pk for r in preview]},salt='cms-bulk-job',compress=True)
            elif action=='queue':
                data=signing.loads(request.POST.get('preview',''),salt='cms-bulk-job',max_age=1800)
                if data['actor']!=str(request.dashboard_user.pk):raise EditorialError('Review this batch using your own account.')
                if request.POST.get('confirm')!='on':raise EditorialError('Confirm the reviewed batch.')
                job=queue_job(data['ids'],request.dashboard_user,request.POST.get('reason',''),request.POST.get('accept_warnings')=='on')
                messages.success(request,f'Job {job.pk} queued. The editorial worker processes it; live verification follows publication.')
                return redirect(request.path)
            elif action=='restore':
                original=get_object_or_404(EditorialBulkJob,pk=request.POST.get('job_id',''))
                if original.state not in ('completed','cancelled','blocked','paused') or not original.completed_ids or original.operation not in ('publish', 'seo'):raise EditorialError('Stop the publishing job before restoring its completed revisions.')
                if request.POST.get('confirm')!='on':raise EditorialError('Confirm restoration of this batch.')
                queue_job(original.revision_ids if original.operation == 'seo' else original.completed_ids,request.dashboard_user,request.POST.get('reason',''),True,'restore')
                messages.success(request,'Atomic restoration queued. Later conflicting edits will block the whole restoration.')
                return redirect(request.path)
            elif action in ('pause','resume','cancel'):
                control_job(int(request.POST.get('job_id','')),request.dashboard_user,action)
                messages.success(request, {'pause': 'Publishing job paused.', 'resume': 'Publishing job resumed.', 'cancel': 'Publishing job cancelled.'}[action])
                return redirect(request.path)
            else:raise EditorialError('Choose a supported action.')
        except (EditorialError,signing.BadSignature,ValueError,KeyError,EditorialBulkJob.DoesNotExist) as exc:messages.error(request,str(exc))
    from api.models import User
    from django.db.models import Count
    states = ('queued', 'paused', 'blocked', 'completed', 'cancelled')
    state = request.GET.get('state', '')
    query = EditorialBulkJob.objects.all()
    counts = {row['state']: row['count'] for row in query.values('state').annotate(count=Count('pk'))}
    if state in states:
        query = query.filter(state=state)
    jobs=paginate(request,query,20)
    users = {str(user.pk): user for user in User.objects.filter(pk__in={job.actor_id for job in jobs if job.actor_id.isdigit()})}
    for job in jobs:
        user = users.get(job.actor_id)
        job.actor_label = (user.name or user.email) if user else 'Former user ' + job.actor_id
    filters = [{'value': value, 'count': counts.get(value, 0)} for value in states]
    return render(request,'dashboard/cms/bulk_jobs.html',_base_context(request,title='Publishing jobs',active='publishing-jobs',
        workspace=True,jobs=jobs,filters=filters,state_filter=state,page_obj=jobs,querystring=querystring(request),preview=preview,preview_token=token,
        worker=CMSWorkerRun.objects.filter(pk='editorial').first()))
