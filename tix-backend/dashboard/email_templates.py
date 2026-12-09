"""Emails → Overview and Templates: what every email says (EN / AR), its switches, previews with
made-up data, test sends, and version history. Admins only."""
from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib import messages
from django.db.models import Count, Max
from django.http import Http404
from django.shortcuts import redirect, render
from django.template import TemplateSyntaxError
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.views.decorators.cache import never_cache

from dashboard.auth import admin_only_required
from dashboard.views import _base_context
from notifications import registry
from notifications.content import (
    LAYOUT,
    Content,
    base_context,
    compile_template,
    current_content,
    render as render_email,
    render_string,
    save_version,
    version_content,
)
from notifications.models import EmailMessage, EmailTemplateVersion, EmailTypeSetting, split_addresses
from notifications.samples import sample_context, variables
from notifications.services import due_ids, send_test



class TemplateForm(forms.Form):
    subject = forms.CharField(max_length=500, required=False)
    text_body = forms.CharField(required=False, label='Plain text', widget=forms.Textarea(attrs={'rows': 12}))
    html_body = forms.CharField(required=False, label='HTML', widget=forms.Textarea(attrs={'rows': 22}))
    use_layout = forms.BooleanField(required=False, label='Wrap in the shared layout (header and footer)')
    note = forms.CharField(max_length=255, required=False, label='What changed (optional)')

    def __init__(self, *args, is_layout=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.is_layout = is_layout
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'input')
            if isinstance(field.widget, forms.Textarea):
                field.widget.attrs.update({'spellcheck': 'false', 'class': 'input email-code'})

    def clean(self):
        data = super().clean()
        for name in ('subject', 'text_body', 'html_body'):
            try:
                compile_template(data.get(name) or '')
            except TemplateSyntaxError as exc:
                self.add_error(name, f'Template error: {exc}')
        if self.is_layout:
            if '{{ content }}' not in (data.get('html_body') or ''):
                self.add_error('html_body', 'The layout must contain {{ content }} where each email goes.')
        else:
            if not (data.get('subject') or '').strip():
                self.add_error('subject', 'Enter a subject.')
            if not (data.get('text_body') or '').strip():
                self.add_error('text_body', 'Enter the plain-text version (some mail apps only show this).')
        return data

    def content(self) -> Content:
        data = self.cleaned_data
        return Content(data['subject'], data['text_body'], data['html_body'], data['use_layout'])


class SettingsForm(forms.ModelForm):
    class Meta:
        model = EmailTypeSetting
        fields = ['enabled', 'from_email', 'reply_to', 'recipients', 'bcc']
        labels = {'enabled': 'Send this email', 'from_email': 'Sender', 'reply_to': 'Reply-to',
                  'recipients': 'Team recipients', 'bcc': 'BCC (hidden copy to)'}

    def __init__(self, *args, email_type=None, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name != 'enabled':
                field.widget.attrs['class'] = 'input'
        if not email_type.can_disable:
            self.fields['enabled'].disabled = True
            self.fields['enabled'].help_text = 'Security emails can’t be switched off.'
        if not email_type.is_team:
            del self.fields['recipients']

    def clean(self):
        data = super().clean()
        for name in ('reply_to', 'recipients', 'bcc'):
            for address in split_addresses(data.get(name) or ''):
                try:
                    forms.EmailField().clean(address)
                except forms.ValidationError:
                    self.add_error(name, f'“{address}” is not a valid email address.')
        return data


class TestForm(forms.Form):
    to = forms.EmailField(label='Send a test to', widget=forms.EmailInput(attrs={'class': 'input'}))


def _status(version):
    if version is None:
        return 'Built-in'
    return 'Built-in (reset)' if version.is_reset else f'Edited · v{version.version}'


@never_cache
@admin_only_required
def overview(request):
    now = timezone.now()
    test_form = TestForm(initial={'to': request.dashboard_user.email})
    if request.method == 'POST':
        test_form = TestForm(request.POST)
        if test_form.is_valid():
            message = send_test('system.test', test_form.cleaned_data['to'], request.dashboard_user)
            if message.status == EmailMessage.STATUS_SENT:
                messages.success(request, f'Test email accepted by the mail server for {message.to}.')
            else:
                messages.error(request, f'The test email failed: {message.last_error}')
            return redirect('dashboard:emails-overview')

    def counts(since):
        rows = dict(EmailMessage.objects.filter(created_at__gte=since, is_test=False).values('status')
                    .annotate(total=Count('pk')).values_list('status', 'total'))
        problems = rows.get(EmailMessage.STATUS_FAILED, 0) + rows.get(EmailMessage.STATUS_RETRYING, 0)
        total = sum(rows.values())
        return {'sent': rows.get(EmailMessage.STATUS_SENT, 0), 'problems': problems,
                'queued': rows.get(EmailMessage.STATUS_QUEUED, 0), 'cancelled': rows.get(EmailMessage.STATUS_CANCELLED, 0),
                'total': total, 'failure_rate': round(100 * problems / total, 1) if total else 0}

    failing = (EmailMessage.objects.filter(created_at__gte=now - timedelta(days=7),
                                           status__in=(EmailMessage.STATUS_FAILED, EmailMessage.STATUS_RETRYING))
               .values('key').annotate(total=Count('pk'), last=Max('created_at')).order_by('-total')[:6])
    oldest_due = EmailMessage.objects.filter(pk__in=due_ids(limit=1)).values_list('created_at', flat=True).first()
    return render(request, 'dashboard/emails/overview.html', _base_context(request,
        title='Emails overview', active='emails-overview', workspace=True, test_form=test_form,
        day=counts(now - timedelta(hours=24)), week=counts(now - timedelta(days=7)),
        failing=[{**row, 'name': registry.label(row['key'])} for row in failing],
        stuck=bool(oldest_due and oldest_due < now - timedelta(minutes=10)),
        setup={'backend': getattr(settings, 'EMAIL_DELIVERY_BACKEND', settings.EMAIL_BACKEND).rsplit('.', 2)[-2],
               'host': f'{settings.EMAIL_HOST or "—"}:{settings.EMAIL_PORT}' + (' (TLS)' if settings.EMAIL_USE_TLS else ''),
               'from': settings.DEFAULT_FROM_EMAIL, 'test_recipient': settings.EMAIL_TEST_RECIPIENT,
               'timeout': settings.EMAIL_TIMEOUT, 'attempts': settings.EMAIL_MAX_ATTEMPTS},
        edited=EmailTemplateVersion.objects.values('key').distinct().count(),
        switched_off=EmailTypeSetting.objects.filter(enabled=False).count()))


@never_cache
@admin_only_required
def template_list(request):
    latest = {}
    for version in EmailTemplateVersion.objects.order_by('key', '-version'):
        latest.setdefault(version.key, version)
    settings_by_key = {row.key: row for row in EmailTypeSetting.objects.all()}
    last_sent = dict(EmailMessage.objects.filter(status=EmailMessage.STATUS_SENT, is_test=False).values('key')
                     .annotate(last=Max('sent_at')).values_list('key', 'last'))
    rows = []
    for email_type in registry.TYPES.values():
        setting = settings_by_key.get(email_type.key)
        rows.append({'type': email_type, 'category': registry.CATEGORY_LABELS[email_type.category],
                     'audience': registry.AUDIENCE_LABELS[email_type.audience],
                     'enabled': setting.enabled if setting else True, 'last_sent': last_sent.get(email_type.key),
                     'status': _status(latest.get(email_type.key)),
                     'preview': _preview(email_type.key, current_content(email_type.key))})
    groups = {}
    for row in rows:
        groups.setdefault(row['type'].key.split('.')[0], []).append(row)
    group_names = {'auth': 'Account & security', 'seller_application': 'Seller applications', 'cart': 'Abandoned carts',
                   'order': 'Orders', 'listing': 'Customer listings', 'ticket_request': 'Ticket requests',
                   'system': 'System'}
    return render(request, 'dashboard/emails/templates.html', _base_context(request,
        title='Email templates', active='email-templates', workspace=True,
        groups=[(group_names.get(name, name), items) for name, items in groups.items()],
        layout_preview=_preview(LAYOUT, current_content(LAYOUT)), layout_status=_status(latest.get(LAYOUT))))


@never_cache
@admin_only_required
def template_preview(request, key):
    """The email's design as recipients see it, with made-up data: desktop / mobile / plain text."""
    is_layout = key == LAYOUT
    if not is_layout and key not in registry.TYPES:
        raise Http404
    email_type = None if is_layout else registry.get(key)
    content = current_content(key)
    test_form = TestForm(initial={'to': request.dashboard_user.email})
    if request.method == 'POST' and not is_layout:
        test_form = TestForm(request.POST)
        if test_form.is_valid():
            message = send_test(key, test_form.cleaned_data['to'], request.dashboard_user)
            (messages.success if message.status == EmailMessage.STATUS_SENT else messages.error)(
                request, f'Test sent to {message.to}.' if message.status == EmailMessage.STATUS_SENT
                else f'The test failed: {message.last_error}')
            return redirect(request.path)
    setting = EmailTypeSetting.objects.filter(key=key).first()
    return render(request, 'dashboard/emails/template_preview.html', _base_context(request,
        title='Email layout' if is_layout else email_type.name, active='email-templates', workspace=True,
        key=key, is_layout=is_layout, email_type=email_type, preview=_preview(key, content), test_form=test_form,
        category=registry.CATEGORY_LABELS.get(getattr(email_type, 'category', ''), ''),
        audience=registry.AUDIENCE_LABELS.get(getattr(email_type, 'audience', ''), ''),
        sender=(setting.from_email if setting and setting.from_email else '') or settings.DEFAULT_FROM_EMAIL,
        enabled=setting.enabled if setting else True,
        source='Built-in default' if content.version is None else f'Version {content.version.version}'))


@never_cache
@admin_only_required
def template_edit(request, key):
    is_layout = key == LAYOUT
    if not is_layout and key not in registry.TYPES:
        raise Http404
    email_type = None if is_layout else registry.get(key)
    actor = request.dashboard_user
    current = current_content(key)
    own_version = EmailTemplateVersion.objects.filter(key=key).order_by('-version').first()
    setting = EmailTypeSetting.objects.filter(key=key).first() or EmailTypeSetting(key=key)
    initial = {'subject': current.subject, 'text_body': current.text, 'html_body': current.html,
               'use_layout': current.use_layout}
    form = TemplateForm(initial=initial, is_layout=is_layout)
    settings_form = None if is_layout else SettingsForm(instance=setting, email_type=email_type)
    test_form = TestForm(initial={'to': actor.email})
    draft = current
    url = request.path

    if request.method == 'POST':
        action = request.POST.get('action')
        if action in ('preview', 'save', 'test'):
            form = TemplateForm(request.POST, is_layout=is_layout)
            test_form = TestForm(request.POST if action == 'test' else None, initial={'to': actor.email})
            if form.is_valid():
                draft = form.content()
                if action == 'save':
                    save_version(key, draft, actor, form.cleaned_data['note'])
                    messages.success(request, 'Saved. New emails use this version.')
                    return redirect(url)
                if action == 'test' and not is_layout and test_form.is_valid():
                    message = send_test(key, test_form.cleaned_data['to'], actor, content=draft)
                    (messages.success if message.status == EmailMessage.STATUS_SENT else messages.error)(
                        request, f'Test sent to {message.to} (not saved).' if message.status == EmailMessage.STATUS_SENT
                        else f'The test failed: {message.last_error}')
        elif action == 'restore':
            version = EmailTemplateVersion.objects.filter(key=key, pk=request.POST.get('version')).first()
            if version and not version.is_reset:
                save_version(key, version_content(version), actor, f'Restored v{version.version}')
                messages.success(request, f'Version {version.version} restored.')
            return redirect(url)
        elif action == 'reset':
            save_version(key, None, actor, 'Reset to the built-in default')
            messages.success(request, 'Reset. The built-in default is used again.')
            return redirect(url)
        elif action == 'settings' and not is_layout:
            settings_form = SettingsForm(request.POST, instance=setting, email_type=email_type)
            if settings_form.is_valid():
                row = settings_form.save(commit=False)
                if not email_type.can_disable:
                    row.enabled = True
                row.updated_by = actor.email
                row.save()
                messages.success(request, 'Settings saved.')
                return redirect(url)

    preview = _preview(key, draft)
    return render(request, 'dashboard/emails/template_edit.html', _base_context(request,
        title='Email layout' if is_layout else email_type.name, active='email-templates', workspace=True,
        key=key, is_layout=is_layout, email_type=email_type, form=form,
        settings_form=settings_form, test_form=test_form, preview=preview,
        category=registry.CATEGORY_LABELS.get(getattr(email_type, 'category', ''), ''),
        source='built-in default' if current.version is None else f'version {current.version.version}',
        versions=EmailTemplateVersion.objects.filter(key=key).order_by('-version')[:30],
        variables=[] if is_layout else variables(key), can_reset=own_version is not None and not own_version.is_reset,
        recipient_note=_recipient_note(key) if email_type and email_type.is_team else ''))


def _preview(key, content):
    """Render with made-up data. Errors are shown, never raised."""
    try:
        if key == LAYOUT:
            sample = '<h1 style="margin:0 0 12px;font-size:22px;color:#111111;">Sample email</h1><p style="margin:0;">Each email’s text goes here.</p>'
            data = {**base_context(), **sample_context('system.test'), 'subject': 'Sample email'}
            return {'subject': '', 'text': '', 'html': render_string(content.html, {**data, 'content': mark_safe(sample)}), 'error': ''}  # noqa: S308
        subject, text, html = render_email(content, sample_context(key))
        return {'subject': subject, 'text': text, 'html': html, 'error': ''}
    except Exception as exc:  # noqa: BLE001 — shown to the admin editing the template
        return {'subject': '', 'text': '', 'html': '', 'error': f'{type(exc).__name__}: {exc}'}


def _recipient_note(key):
    fallback = {'order.team_alert': 'ORDER_ALERT_EMAIL', 'order.failed_team': 'ORDER_ALERT_EMAIL',
                'order.refund_failed_team': 'ORDER_ALERT_EMAIL', 'order.late_tickets_team': 'ORDER_ALERT_EMAIL',
                'listing.hold_failed_team': 'ORDER_ALERT_EMAIL', 'ticket_request.team_alert': 'ORDER_ALERT_EMAIL',
                'cart.abandoned_alert': 'CART_ABANDONMENT_ALERT_EMAIL',
                'seller_application.admin_alert': 'SELLER_APPLICATION_ADMIN_EMAIL',
                'listing.review_team': 'SELLER_APPLICATION_ADMIN_EMAIL'}.get(key)
    if not fallback:
        return 'Sent to the address typed in when sending.'
    return f'Empty = the server setting {fallback} ({getattr(settings, fallback, "") or "not set"}).'
