"""CMS publishing workspace. Uses existing dashboard authentication and models."""
import csv
import io
import json
from zoneinfo import ZoneInfo

from django import forms
from django.contrib import messages
from django.db.models import Q, Count
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_http_methods

from cms.editorial import (EditorialError, CSV_COLUMNS, create_revision, export_rows, fingerprint,
    import_csv, page_rows, publish_revisions, restore_revision, schedule_revision, cancel_revision)
from cms.models import EditorialRevision, SitePage, TranslationReview, SEOIssue, SEORouteRule
from cms.translation_review import queue_translation, import_translation, publish_translation, restore_translation
from dashboard.auth import admin_required
from dashboard.query import paginate
from dashboard.views import _base_context


class RouteForm(forms.Form):
    source_path = forms.CharField(max_length=500, label='Source path')
    destination_path = forms.CharField(max_length=500, required=False, label='Destination path')
    status_code = forms.TypedChoiceField(coerce=int, choices=[
        (301, '301 · Permanent'), (302, '302 · Temporary'),
        (307, '307 · Temporary, preserve method'), (308, '308 · Permanent, preserve method'),
        (404, '404 · Not found'), (410, '410 · Gone')])
    reason = forms.CharField(max_length=500)
    revision = forms.CharField(required=False, widget=forms.HiddenInput)


@admin_required
@require_http_methods(['GET', 'POST'])
def editorial_workspace(request):
    page = get_object_or_404(SitePage, pk=request.GET['page_id']) if request.GET.get('page_id', '').isdigit() else None
    if request.method == 'GET' and request.GET.get('export') == 'page' and page:
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(CSV_COLUMNS)
        writer.writerows(export_rows(page))
        response = HttpResponse(stream.getvalue(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="cms-page-{page.pk}.csv"'
        response['Cache-Control'] = 'private, no-store'
        return response
    if request.method == 'GET' and request.GET.get('translation', '').isdigit():
        job = get_object_or_404(TranslationReview, pk=request.GET['translation'])
        response = JsonResponse({'id': job.pk, 'locale': job.locale, 'source_revision': job.source_revision,
                                 'source': job.source, 'translated': job.translated, 'qa': job.qa})
        response['Cache-Control'] = 'private, no-store'
        return response
    from cms.routing import route_revision
    selected_route = get_object_or_404(SEORouteRule, pk=request.GET['route_id']) if request.GET.get('route_id', '').isdigit() else None
    route_form = RouteForm(
        request.POST if request.method == 'POST' and request.POST.get('action') == 'route' else None,
        initial={'source_path': selected_route.source_path, 'destination_path': selected_route.destination_path,
                 'status_code': selected_route.status_code, 'reason': selected_route.reason,
                 'revision': route_revision(selected_route)} if selected_route else {'status_code': 301})
    if selected_route:
        route_form.fields['source_path'].disabled = True
    post_failed = False
    if request.method == 'POST':
        try:
            action = request.POST.get('action')
            identifier = request.POST.get('revision_id', '')
            if action in ('publish', 'restore', 'schedule', 'verify', 'verify_restore', 'cancel', 'pause', 'resume') and not identifier.isdigit():
                raise EditorialError('Select a revision.')
            if action in ('assign_issue', 'recheck_issue'):
                from cms.seo_operations import assign_issue, recheck_issue
                issue_id = request.POST.get('issue_id', '')
                if not issue_id.isdigit():
                    raise EditorialError('Select an issue.')
                if action == 'assign_issue':
                    due = parse_datetime(request.POST.get('due_at', ''))
                    if request.POST.get('due_at') and due is None:
                        raise EditorialError('Enter a valid due date and time.')
                    if due and due.tzinfo is None:
                        due = due.replace(tzinfo=ZoneInfo('Asia/Dubai'))
                    assign_issue(int(issue_id), request.dashboard_user, request.POST.get('owner_id'), due)
                    messages.success(request, 'Issue assigned.')
                else:
                    result = recheck_issue(int(issue_id), request.dashboard_user)
                    messages.success(request, 'Recheck passed.' if result['passed'] else 'Issue remains open; live checks still fail.')
            elif action == 'route':
                from cms.routing import save_route
                if not route_form.is_valid():
                    raise EditorialError('Correct the highlighted routing fields.')
                data = route_form.cleaned_data
                save_route(request.dashboard_user, data['source_path'], data['destination_path'],
                           data['status_code'], data['reason'], expected_revision=data['revision'])
                messages.success(request, 'Routing rule saved. The storefront must have managed routing enabled to apply it.')
            elif action == 'disable_route':
                from cms.routing import disable_route
                identifier = request.POST.get('route_id', '')
                if not identifier.isdigit():
                    raise EditorialError('Select a routing rule.')
                disable_route(int(identifier), request.dashboard_user, request.POST.get('revision', ''),
                              request.POST.get('reason', ''))
                messages.success(request, 'Routing rule disabled. Its history is retained.')
            elif action == 'import':
                uploaded = request.FILES.get('file')
                if not uploaded or uploaded.size > 10 * 1024 * 1024:
                    raise EditorialError('Choose a UTF-8 CSV smaller than 10 MB.')
                revisions = import_csv(uploaded.read().decode('utf-8-sig'), request.dashboard_user, request.POST.get('reason'))
                messages.success(request, f'{len(revisions)} drafts created. Review their changes before publishing.')
            elif action == 'draft' and page:
                create_revision(page.pk, request.dashboard_user, request.POST.get('base_revision'),
                                json.loads(request.POST.get('changes', '[]')), request.POST.get('reason'))
                messages.success(request, 'Draft saved. Published content is unchanged.')
            elif action == 'restore_batch':
                from cms.bulk_jobs import queue_job
                ids=request.POST.getlist('revision_ids')
                if not ids or any(not value.isdigit() for value in ids):raise EditorialError('Select revisions to restore.')
                job = queue_job([int(value) for value in ids], request.dashboard_user, 'Restore reviewed revisions', True, 'restore')
                messages.success(request, f'Restoration job {job.pk} queued. Track it in Publishing jobs.')
            elif action == 'publish_batch':
                ids = request.POST.getlist('revision_ids')
                if not ids or any(not value.isdigit() for value in ids):
                    raise EditorialError('Select draft revisions to publish.')
                from cms.bulk_jobs import queue_job
                job = queue_job([int(value) for value in ids], request.dashboard_user, 'Publish reviewed drafts', request.POST.get('accept_warnings') == 'on')
                messages.success(request, f'Publication job {job.pk} queued. Track it in Publishing jobs.')
            elif action == 'publish':
                publish_revisions([int(identifier)], request.dashboard_user, request.POST.get('accept_warnings') == 'on')
                messages.success(request, 'Published to CMS. Live storefront verification is still required.')
            elif action == 'restore':
                restore_revision(int(identifier), request.dashboard_user)
                messages.success(request, 'Restoration published as a new revision.')
            elif action == 'verify_restore':
                from cms.seo_operations import verify_and_restore_revision
                result = verify_and_restore_revision(int(identifier), request.dashboard_user)
                messages.info(request, f"Verification: {result['restoration']}. {result.get('reason', '')}")
            elif action == 'verify':
                from cms.seo_operations import verify_revision
                result = verify_revision(int(identifier), request.dashboard_user)
                if result['passed']:
                    messages.success(request, 'Live metadata checks passed. Content and transaction checks remain separate.')
                else:
                    messages.error(request, 'Live check failed: ' + '; '.join(result['failures']))
            elif action in ('pause','resume'):
                from cms.editorial import pause_revision,resume_revision
                (pause_revision if action=='pause' else resume_revision)(int(identifier),request.dashboard_user)
                messages.success(request,'Scheduled publication '+('paused.' if action=='pause' else 'resumed. Past-due schedules run on the next worker cycle.'))
            elif action == 'cancel':
                cancel_revision(int(identifier), request.dashboard_user)
                messages.success(request, 'Pending publication cancelled. Live content was not changed.')
            elif action == 'schedule':
                when = parse_datetime(request.POST.get('scheduled_at', ''))
                if when is None:
                    raise EditorialError('Choose a valid publication time (Dubai).')
                if when.tzinfo is None:
                    when = when.replace(tzinfo=ZoneInfo('Asia/Dubai'))
                schedule_revision(int(identifier), request.dashboard_user, when, request.POST.get('accept_warnings') == 'on')
                messages.success(request, 'Scheduled. The publishing worker must be running on the server.')
            elif action == 'queue_translation' and page:
                queue_translation(page.pk, request.dashboard_user, request.POST.get('tier', 'T1'))
                messages.success(request, 'Arabic review created. Download the source and import the translated fields.')
            elif action in ('import_translation', 'publish_translation', 'restore_translation'):
                job_id = request.POST.get('job_id', '')
                if not job_id.isdigit():
                    raise EditorialError('Select a translation job.')
                if action == 'restore_translation':
                    restore_translation(int(job_id), request.dashboard_user)
                    messages.success(request, 'Previous Arabic restored as an audited change.')
                elif action == 'import_translation':
                    import_translation(int(job_id), request.dashboard_user, json.loads(request.POST.get('translated', '[]')))
                    messages.success(request, 'Translation checked. Review the QA results.')
                else:
                    publish_translation(int(job_id), request.dashboard_user, request.POST.get('accept_warnings') == 'on')
                    messages.success(request, 'Reviewed Arabic published. English was not changed.')
            else:
                raise EditorialError('Choose a supported action.')
        except (EditorialError, ValueError, UnicodeDecodeError, SitePage.DoesNotExist,
                EditorialRevision.DoesNotExist, TranslationReview.DoesNotExist, SEOIssue.DoesNotExist, SEORouteRule.DoesNotExist) as exc:
            messages.error(request, str(exc))
            post_failed = True
        if not post_failed:
            return redirect(request.get_full_path())
    workspace_view = request.GET.get('view', '')
    revisions = EditorialRevision.objects.select_related('page').all()
    if workspace_view == 'review':
        revisions = revisions.filter(status__in=['draft', 'scheduled', 'paused'])
    issues = SEOIssue.objects.select_related('page')
    issue_states = list(issues.order_by().values('state').annotate(total=Count('pk')))
    search = request.GET.get('q', '').strip()[:160]
    status = request.GET.get('status', '')
    if status:
        issues = issues.filter(state=status)
    else:
        issues = issues.exclude(state='resolved')
    if search:
        issues = issues.filter(Q(kind__icontains=search) | Q(page__title__icontains=search))
        revisions = revisions.filter(Q(page__title__icontains=search) | Q(reason__icontains=search))
    if request.GET.get('severity'):
        issues = issues.filter(severity=request.GET['severity'])
    if workspace_view != 'issues' and status:
        revisions = revisions.filter(status=status)
    if request.GET.get('issue_id', '').isdigit():
        issues = issues.filter(pk=request.GET['issue_id'])
    jobs = TranslationReview.objects.select_related('page').all()
    if page:
        issues = issues.filter(page=page)
        revisions = revisions.filter(page=page)
        jobs = jobs.filter(page=page)
    from api.models import User
    issue_owners = User.objects.filter(is_active=True, role__in=[User.ROLE_ADMIN, User.ROLE_MARKETING]).only('id', 'name')
    page_obj = paginate(request, revisions, 20)
    issue_page = paginate(request, issues.order_by('-last_seen', '-pk'), 20, page_param='issues_page')
    translation_page = paginate(request, jobs.order_by('-created_at', '-pk'), 20, page_param='translations_page')
    routes = SEORouteRule.objects.order_by('source_path', 'pk')
    if search:
        routes = routes.filter(Q(source_path__icontains=search) | Q(destination_path__icontains=search))
    route_page = paginate(request, routes, 25, page_param='routes_page')
    for rule in route_page:
        rule.revision = route_revision(rule)
    def pager(page, parameter, anchor):
        def link(number):
            params = request.GET.copy()
            params[parameter] = str(number)
            return '?' + params.urlencode() + '#' + anchor
        return {'page': page,
                'previous': link(page.previous_page_number()) if page.has_previous() else '',
                'next': link(page.next_page_number()) if page.has_next() else ''}

    return render(request, 'dashboard/cms/editorial_workspace.html', _base_context(request,
        title={'issues': 'Issues', 'review': 'Pending review', 'redirects': 'URL redirects'}.get(workspace_view, 'Drafts & publishing'),
        workspace_heading={'issues': 'Issues', 'review': 'Pending review', 'redirects': 'URL redirects'}.get(workspace_view, 'Drafts & publishing'),
        revision_count=page_obj.paginator.count, issue_count=issue_page.paginator.count, route_count=route_page.paginator.count,
        search=search, status_filter=status, issue_states=issue_states, route_form=route_form, selected_route=selected_route,
        post_data=request.POST if post_failed else {}, active={'issues': 'editorial-issues', 'review': 'editorial-review', 'redirects': 'editorial-redirects'}.get(workspace_view, 'editorial-workspace'), workspace=True, cms_page=page, workspace_view=workspace_view,
        revisions=page_obj, page_obj=page_obj, translation_jobs=translation_page, issues=issue_page,
        revision_pager=pager(page_obj, 'page', 'revisions'),
        issue_pager=pager(issue_page, 'issues_page', 'open-issues'),
        translation_pager=pager(translation_page, 'translations_page', 'arabic-review'),
        route_pager=pager(route_page, 'routes_page', 'url-routing'),
        issue_owners=issue_owners, route_rules=route_page, base_revision=fingerprint(page_rows(page)) if page else '',
        sample_changes=json.dumps([{'object_type': 'page', 'object_id': str(page.pk), 'field': 'seo_title', 'value': page.seo_title}] if page else [], ensure_ascii=False, indent=2)))
