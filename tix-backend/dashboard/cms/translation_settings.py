import json
from django import forms
from django.contrib import messages
from django.shortcuts import render, redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from cms.editorial import authorise, EditorialError
from cms.models import TranslationGlossary, CMSWriteAudit, SEOChange
from cms.translation_governance import approve_glossary, daily_usage
from dashboard.auth import admin_required
from dashboard.views import _base_context


class GlossaryForm(forms.Form):
    terms = forms.JSONField(label='English → Arabic terms', widget=forms.Textarea(attrs={'rows': 12, 'spellcheck': 'false'}))
    version = forms.IntegerField(widget=forms.HiddenInput, min_value=0)
    reason = forms.CharField(max_length=500, label='Review reason')
    reviewed = forms.BooleanField(label='I reviewed these terms and approve this version')


@admin_required
@require_http_methods(['GET', 'POST'])
def translation_settings(request):
    authorise(request.dashboard_user)
    current = TranslationGlossary.objects.filter(locale='ar').first()
    form = GlossaryForm(request.POST or None, initial={'terms': current.terms if current else {}, 'version': current.version if current else 0})
    if request.method == 'POST' and form.is_valid():
        try:
            approve_glossary(request.dashboard_user, form.cleaned_data['terms'], form.cleaned_data['version'], form.cleaned_data['reason'])
            messages.success(request, 'Glossary version approved. New provider jobs will use it; existing reviewed translations are unchanged.')
            return redirect(request.path)
        except EditorialError as exc:
            form.add_error(None, str(exc))
    from cms.translation_provider import configuration
    try:
        _, model, limit, _, version = configuration()
        configured = True; configuration_note = f'Model: {model}. Daily request limit: {limit}. Glossary: {version}.'
    except EditorialError as exc:
        configured = False; configuration_note = str(exc)
    try: usage = daily_usage()
    except EditorialError as exc: usage = {}; configuration_note += ' ' + str(exc)
    return render(request, 'dashboard/cms/translation_settings.html', _base_context(request,
        workspace=True, title='Translation settings', active='translation-settings', form=form, glossary=current,
        usage=usage, configured=configured, configuration_note=configuration_note,
        corrections=SEOChange.objects.filter(source='translation-correction', created_at__year=timezone.now().year, created_at__month=timezone.now().month).count(),
        history=CMSWriteAudit.objects.filter(object_type='cms.translationglossary', action='approve')[:20]))
