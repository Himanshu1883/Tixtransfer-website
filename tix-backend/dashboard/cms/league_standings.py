from django import forms
from django.contrib import messages
from django.db import transaction
from django.core.cache import cache
from django.shortcuts import render, redirect
from django.views.decorators.http import require_http_methods
from cms.models import SitePage, CMSWriteAudit
from cms.league_standings import KEY, configuration, standings_page, source_url, keys, snapshot
from dashboard.auth import admin_only_required
from dashboard.views import _base_context

class StandingsForm(forms.Form):
    revision = forms.CharField(widget=forms.HiddenInput)
    enabled = forms.BooleanField(required=False, label='Show the table below Verified Reviews')
    season = forms.IntegerField(min_value=2000, max_value=2100, label='Season starting year', help_text='2026 means the 2026/27 season.')
    refresh_seconds = forms.IntegerField(min_value=60, max_value=3600, label='Automatic refresh interval (seconds)')
    stale_hours = forms.IntegerField(min_value=1, max_value=72, label='Keep last successful table during an outage (hours)')
    heading_en = forms.CharField(max_length=200, label='Heading · English')
    heading_ar = forms.CharField(max_length=200, label='Heading · Arabic', widget=forms.TextInput(attrs={'dir': 'rtl', 'lang': 'ar'}))
    kicker_en = forms.CharField(max_length=100, required=False, label='Eyebrow · English')
    kicker_ar = forms.CharField(max_length=100, required=False, label='Eyebrow · Arabic', widget=forms.TextInput(attrs={'dir': 'rtl', 'lang': 'ar'}))
    team_names_ar = forms.JSONField(label='Arabic club names by official team ID', widget=forms.Textarea(attrs={'rows': 10, 'dir': 'rtl'}))

    def clean_team_names_ar(self):
        data = self.cleaned_data['team_names_ar']
        if not isinstance(data, dict) or len(data) > 100 or any(not str(k).isdigit() or not isinstance(v, str) or not v.strip() or len(v) > 200 for k, v in data.items()):
            raise forms.ValidationError('Enter a JSON object with numeric team IDs and non-empty club names (up to 200 characters).')
        return data

@admin_only_required
@require_http_methods(['GET', 'POST'])
def league_standings(request):
    page = standings_page()
    config = configuration(page)
    form = StandingsForm(request.POST if request.method == 'POST' and request.POST.get('action') == 'save' else None,
                         initial={**config, 'revision': page.updated_at.isoformat() if page else ''})
    if request.method == 'POST':
        if not page:
            messages.error(request, 'Create the Premier League tournament CMS page before configuring its table.')
        elif request.POST.get('action') == 'refresh':
            result = snapshot(config, force=True)
            status = cache.get(keys(config)[1]) or {}
            CMSWriteAudit.objects.create(object_type='cms.league_standings', object_id=str(page.pk),
                actor_id=str(request.dashboard_user.pk), source='dashboard:league-standings', action='refresh',
                changes=[{'season': config['season'], 'success': bool(result and not status.get('error'))}])
            if result and not status.get('error'): messages.success(request, 'Standings refreshed successfully.')
            else: messages.error(request, status.get('error') or 'A refresh is in progress. Please reload shortly.')
            return redirect(request.path)
        elif request.POST.get('action') == 'save' and form.is_valid():
            with transaction.atomic():
                locked = SitePage.objects.select_for_update().get(pk=page.pk)
                if locked.updated_at.isoformat() != form.cleaned_data['revision']:
                    form.add_error(None, 'This page changed in another session. Reload before saving.')
                else:
                    saved = {key: value for key, value in form.cleaned_data.items() if key != 'revision'}
                    locked.extra = {**(locked.extra or {}), KEY: saved}
                    locked.save(update_fields=['extra', 'updated_at'])
                    messages.success(request, 'Table settings saved. Open storefront pages pick up changes on their next check.')
                    return redirect(request.path)
    key, status_key, _ = keys(config)
    stored = cache.get(key)
    return render(request, 'dashboard/cms/league_standings.html', _base_context(request,
        title='League standings', active='league-standings', workspace=True, form=form, cms_page=page,
        source=source_url(config), snapshot=stored, sync_status=cache.get(status_key) or {},
        history=CMSWriteAudit.objects.filter(object_type='cms.league_standings', object_id=str(page.pk) if page else '')[:10]))
