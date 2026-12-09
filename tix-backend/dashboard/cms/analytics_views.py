from django import forms
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from api.models import User
from cms.analytics import DEFAULTS
from cms.models import SiteConfiguration, CMSWriteAudit
from dashboard.auth import admin_required
from dashboard.cms.forms import _style
from dashboard.views import _base_context


class AnalyticsForm(forms.Form):
    enabled = forms.BooleanField(required=False, label='Enable Google Analytics')
    measurement_id = forms.RegexField(r'^G-[A-Z0-9]{6,20}$', label='GA4 measurement ID', max_length=22,
                                      help_text='Find this in Google Analytics → Admin → Data streams. Example: G-1WQSK0D87B.')
    page_views = forms.BooleanField(required=False, label='Track page views')
    ecommerce = forms.BooleanField(required=False, label='Track event views, checkout starts and paid purchases')
    approve = forms.BooleanField(required=False, label='I approve sending the ecommerce fields listed below to this GA4 property')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)

    def clean(self):
        data = super().clean()
        if data.get('ecommerce') and not data.get('approve'):
            self.add_error('approve', 'Approval is required when saving ecommerce tracking, including a change of property.')
        return data


@admin_required
@require_http_methods(['GET', 'POST'])
def analytics_settings(request):
    if request.dashboard_user.role != User.ROLE_ADMIN:
        return HttpResponseForbidden('Only administrators can configure analytics.')
    current = SiteConfiguration.load()
    saved = {**DEFAULTS, **(current.analytics_settings or {})}
    form = AnalyticsForm(request.POST if request.method == 'POST' else None, initial=saved)
    if request.method == 'POST' and form.is_valid():
        data = {key: form.cleaned_data[key] for key in ('enabled', 'measurement_id', 'page_views', 'ecommerce')}
        data.update(approved_by=str(request.dashboard_user.pk) if data['ecommerce'] else '',
                    approved_at=timezone.now().isoformat() if data['ecommerce'] else '')
        with transaction.atomic():
            current = SiteConfiguration.objects.select_for_update().get(pk=1)
            before = current.analytics_settings
            current.analytics_settings = data
            current.save(update_fields=['analytics_settings', 'updated_at'])
            CMSWriteAudit.objects.create(object_type='cms.analytics', object_id='1', actor_id=str(request.dashboard_user.pk),
                source='dashboard.analytics', action='update', changes=[{'before': before, 'after': data}])
        messages.success(request, 'Analytics settings saved. New page loads use these settings; open tabs refresh within one minute.')
        return redirect('dashboard:analytics-settings')
    return render(request, 'dashboard/cms/analytics_settings.html', _base_context(request,
        workspace=True, title='Google Analytics', active='analytics-settings', form=form, saved=saved,
        history=CMSWriteAudit.objects.filter(object_type='cms.analytics')[:10]))
