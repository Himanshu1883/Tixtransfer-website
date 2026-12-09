import os
from collections import defaultdict
from django.contrib import messages
from django.db.models import Count, Sum, Q
from django.shortcuts import render,redirect
from django.utils import timezone
from cms.content_health import scan_content
from cms.editorial import EditorialError,authorise
from cms.locale_release import publish_arabic_release, coverage_issues, arabic_candidate_revision
from cms.models import SitePage,PageLocaleRelease,SEOIssue,InventorySnapshot,CMSWriteAudit,PublicationDeliveryCheck
from cms.services import serialize_page
from dashboard.auth import admin_required
from dashboard.views import _base_context
from dashboard.query import paginate, querystring


@admin_required
def release_readiness(request):
    authorise(request.dashboard_user)
    technical_report = None
    page_id=request.GET.get('page_id','')
    page=SitePage.objects.filter(pk=page_id).first() if page_id.isdigit() else None
    result=None
    if request.method=='POST':
        try:
            authorise(request.dashboard_user)
            if request.POST.get('action') == 'technical_check':
                from cms.deployment_checks import deployment_report
                technical_report = deployment_report()
            elif request.POST.get('action')=='scan':
                after=int(request.POST.get('after','0'))
                result=scan_content(50,after)
                messages.success(request,f"Checked {result['checked']} pages; {result['findings']} findings. Continue from {result['next_after']}.")
            elif request.POST.get('action')=='season_draft' and page:
                from cms.season_rollover import prepare_season_draft
                revision=prepare_season_draft(page.pk,request.dashboard_user,request.POST.get('previous','').strip(),request.POST.get('upcoming','').strip())
                messages.success(request,f'Season draft #{revision.pk} created. Review it in Drafts & publishing before publishing.')
            elif request.POST.get('action')=='arabic_review' and page:
                publish_arabic_release(page.pk,request.dashboard_user,request.POST.get('candidate_revision',''))
                messages.success(request,'Arabic editorial copy published. Catalogue prices continue updating independently.')
            else:raise EditorialError('Choose a page or a check to run.')
        except (EditorialError,ValueError) as exc:messages.error(request,str(exc))
    from checkout.models import Booking
    # Aggregate only: no customer identity, payment credentials or order references in the CMS workspace.
    paid=list(Booking.objects.filter(paid_at__isnull=False).values('currency').annotate(count=Count('pk'),total=Sum('total')))
    refunded=list(Booking.objects.filter(refunded_at__isnull=False).values('currency').annotate(count=Count('pk'),total=Sum('total')))
    search=request.GET.get('q','').strip()
    pages=SitePage.objects.all()
    if search:pages=pages.filter(Q(title__icontains=search)|Q(slug__icontains=search))
    audit_page=paginate(request,CMSWriteAudit.objects.all(),25)
    return render(request,'dashboard/cms/release_readiness.html',_base_context(request,
        title='Release readiness',active='release-readiness',workspace=True,cms_page=page,
        pages=pages.order_by('title')[:100],search=search,
        issue_count=SEOIssue.objects.exclude(state='resolved').count(),
        delivery_pending=PublicationDeliveryCheck.objects.filter(state__in=['pending','running']).count(),
        delivery_failed=PublicationDeliveryCheck.objects.filter(state__in=['failed','blocked']).count(),
        delivery_checks=PublicationDeliveryCheck.objects.select_related('revision__page')[:25],
        coverage=coverage_issues(serialize_page(page,locale='ar',review_locale=True)) if page else None,
        candidate_revision=arabic_candidate_revision(page) if page else None,
        arabic_release=PageLocaleRelease.objects.filter(page=page,locale='ar').first() if page else None,
        write_audits=audit_page,page_obj=audit_page,querystring=querystring(request),
        issues=SEOIssue.objects.exclude(state='resolved').select_related('page')[:100],
        technical_report=technical_report, scan_result=result,latest_snapshot=InventorySnapshot.objects.order_by('-captured_at').first(),
        paid_totals=paid,refund_totals=refunded,translation_configured=bool(os.getenv('OPENAI_API_KEY') and os.getenv('CMS_TRANSLATION_MODEL'))))
