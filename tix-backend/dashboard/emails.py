"""Emails: every email the platform sent or tried to send (the outbox log), with retry, cancel
and resend. Admins only — bodies hold personal data and ticket download links."""
from datetime import timedelta

from django import forms
from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from dashboard.auth import admin_only_required
from dashboard.query import paginate, querystring
from dashboard.views import _base_context
from notifications import registry
from notifications.models import EmailMessage
from notifications.services import ActionRefused, cancel, resend, retry_now, schedule_retries

PROBLEM_STATUSES = (EmailMessage.STATUS_FAILED, EmailMessage.STATUS_RETRYING)


class EmailFilters(forms.Form):
    q = forms.CharField(required=False, max_length=200)
    status = forms.ChoiceField(required=False, choices=[('', 'All statuses'), *EmailMessage.STATUS_CHOICES])
    key = forms.ChoiceField(required=False, choices=[('', 'All emails')] + sorted(
        ((t.key, t.name) for t in registry.TYPES.values()), key=lambda choice: choice[1]))
    start = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    end = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))


class ResendForm(forms.Form):
    to = forms.EmailField(required=False, label='Send to another address',
                         widget=forms.EmailInput(attrs={'placeholder': 'Leave empty for the original recipients',
                                                        'class': 'input'}))


def _filtered(request, failed_only):
    form = EmailFilters(request.GET)
    rows = EmailMessage.objects.select_related('booking', 'seller_application', 'listing')
    if failed_only:
        rows = rows.filter(status__in=PROBLEM_STATUSES)
    if form.is_valid():
        data = form.cleaned_data
        term = data['q'].strip()
        if term:
            match = Q(to__icontains=term) | Q(subject__icontains=term) | Q(booking__booking_no__icontains=term)
            if term.isdigit():
                match |= Q(pk=term)
            rows = rows.filter(match)
        if data['status']:
            rows = rows.filter(status=data['status'])
        if data['key']:
            rows = rows.filter(key=data['key'])
        if data['start']:
            rows = rows.filter(created_at__date__gte=data['start'])
        if data['end']:
            rows = rows.filter(created_at__date__lte=data['end'])
    return form, rows


@never_cache
@admin_only_required
def email_list(request, failed_only=False):
    route = 'emails-failed' if failed_only else 'emails'
    if request.method == 'POST':
        selected = EmailMessage.objects.filter(pk__in=[pk for pk in request.POST.getlist('ids') if pk.isdigit()])
        if request.POST.get('action') == 'retry':
            count = schedule_retries(selected, request.dashboard_user)
            messages.success(request, f'{count} email(s) will be retried within a minute.' if count
                             else 'None of the selected emails can be retried.')
        elif request.POST.get('action') == 'cancel':
            count = cancel(selected, request.dashboard_user)
            messages.success(request, f'{count} email(s) cancelled.' if count else 'None of the selected emails can be cancelled.')
        url = request.path + (f'?{request.POST["querystring"]}' if request.POST.get('querystring') else '')
        return redirect(url)
    form, rows = _filtered(request, failed_only)
    page = paginate(request, rows.order_by('-created_at', '-pk'), per_page=50)
    since = timezone.now() - timedelta(hours=24)
    counts = dict(EmailMessage.objects.filter(created_at__gte=since).values('status')
                  .annotate(total=Count('pk')).values_list('status', 'total'))
    return render(request, 'dashboard/emails/list.html', _base_context(request,
        title='Failed emails' if failed_only else 'Emails', active=route, workspace=True, failed_only=failed_only,
        form=form, page_obj=page, querystring=querystring(request),
        sent_24h=counts.get(EmailMessage.STATUS_SENT, 0),
        problems_24h=counts.get(EmailMessage.STATUS_FAILED, 0) + counts.get(EmailMessage.STATUS_RETRYING, 0),
        failed_now=EmailMessage.objects.filter(status=EmailMessage.STATUS_FAILED).count(),
        retrying_now=EmailMessage.objects.filter(status=EmailMessage.STATUS_RETRYING).count()))


@never_cache
@admin_only_required
def email_detail(request, pk):
    message = get_object_or_404(EmailMessage.objects.select_related(
        'booking', 'cart', 'user', 'seller_application', 'listing', 'resend_of', 'template_version'), pk=pk)
    resend_form = ResendForm()
    if request.method == 'POST':
        action = request.POST.get('action')
        try:
            if action == 'retry':
                if retry_now(message, request.dashboard_user):
                    messages.success(request, 'Sent. The mail server accepted the email.')
                else:
                    message.refresh_from_db()
                    messages.error(request, f'Still failing: {message.last_error}')
                return redirect('dashboard:email-detail', pk=pk)
            if action == 'cancel':
                if not cancel([message], request.dashboard_user):
                    raise ActionRefused('This email can’t be cancelled.')
                messages.success(request, 'Cancelled. It won’t be retried.')
                return redirect('dashboard:email-detail', pk=pk)
            if action == 'resend':
                resend_form = ResendForm(request.POST)
                if resend_form.is_valid():
                    new = resend(message, request.dashboard_user, to=resend_form.cleaned_data['to'])
                    if new is None:
                        messages.error(request, 'This email can’t be built again (its order or application is closed or gone).')
                        return redirect('dashboard:email-detail', pk=pk)
                    (messages.success if new.status == EmailMessage.STATUS_SENT else messages.warning)(
                        request, 'Resent.' if new.status == EmailMessage.STATUS_SENT
                        else f'The new email could not be sent yet: {new.last_error}')
                    return redirect('dashboard:email-detail', pk=new.pk)
        except ActionRefused as exc:
            messages.error(request, str(exc))
            return redirect('dashboard:email-detail', pk=pk)
    return render(request, 'dashboard/emails/detail.html', _base_context(request,
        title=f'Email #{message.pk}', active='emails', workspace=True, message=message, resend_form=resend_form,
        email_type=message.type, category=registry.CATEGORY_LABELS.get(getattr(message.type, 'category', ''), ''),
        attachment_count=len(message.attachments or []), resends=message.resends.order_by('-created_at'),
        actions=message.actions.all()))
