from django.contrib import messages
from django.core import signing
from django.shortcuts import render,redirect
from cms.editorial import authorise,EditorialError,preview_replace,apply_replace_preview,REPLACE_FIELDS
from cms.models import SitePage,TranslationReview
from dashboard.auth import admin_required
from dashboard.views import _base_context

@admin_required
def bulk_content(request):
    authorise(request.dashboard_user)
    preview=[];token=''
    if request.method=='POST':
        try:
            if request.POST.get('action')=='preview':
                ids=request.POST.getlist('page_ids')
                if any(not x.isdigit() for x in ids):raise EditorialError('Choose valid pages.')
                preview=preview_replace([int(x) for x in ids],request.dashboard_user,
                    request.POST.get('find',''),request.POST.get('replacement',''),request.POST.getlist('fields'))
                token=signing.dumps({'actor':str(request.dashboard_user.pk),'preview':preview},salt='cms-replacement',compress=True)
                if not preview:messages.info(request,'No matching text in the selected fields.')
            elif request.POST.get('action')=='apply':
                payload=signing.loads(request.POST.get('preview',''),salt='cms-replacement',max_age=1800)
                if payload['actor']!=str(request.dashboard_user.pk):raise EditorialError('Preview belongs to a different account.')
                rows=apply_replace_preview(payload['preview'],request.dashboard_user,request.POST.get('reason',''))
                messages.success(request,f'{len(rows)} drafts created. Review and publish in Drafts & publishing.')
                return redirect(request.path)
            elif request.POST.get('action')=='restore_translation_version':
                from cms.translation_review import restore_translation_version
                if request.POST.get('confirm')!='on':raise EditorialError('Review the version and confirm restoration.')
                rows=restore_translation_version(request.dashboard_user,request.POST.get('model',''),request.POST.get('prompt_version',''),request.POST.get('glossary_version',''))
                messages.success(request,f'{len(rows)} translation revisions restored. Newer conflicting edits are protected.')
                return redirect(request.path)
            else:raise EditorialError('Choose an action.')
        except (EditorialError,signing.BadSignature,ValueError,KeyError) as exc:messages.error(request,str(exc))
    return render(request,'dashboard/cms/bulk_content.html',_base_context(request,title='Bulk content',
        active='bulk-content',workspace=True,pages=SitePage.objects.order_by('title')[:500],
        fields=sorted(REPLACE_FIELDS),preview=preview,preview_token=token,
        versions=TranslationReview.objects.filter(status__in=['published','stale']).exclude(model='').values('model','prompt_version','glossary_version').order_by('model','prompt_version','glossary_version').distinct()))
