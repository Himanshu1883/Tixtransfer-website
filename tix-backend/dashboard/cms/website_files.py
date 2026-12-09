from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import HttpResponse, Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from cms.models import SEOChange
from cms.seo import site_url
from cms.website_files import FILENAMES, MAX_BYTES, default_content, file_state, revision, save_file, validate_content, htaccess_status
from dashboard.auth import admin_only_required
from dashboard.cms.forms import _style
from dashboard.views import _base_context


class WebsiteFileForm(forms.Form):
    revision = forms.CharField(widget=forms.HiddenInput)
    target_revision = forms.CharField(required=False, widget=forms.HiddenInput)
    mode = forms.ChoiceField(choices=[('default', 'Use generated defaults'), ('custom', 'Use custom file')])
    content = forms.CharField(required=False, strip=False, widget=forms.Textarea(attrs={
        'rows': 24, 'spellcheck': 'false', 'aria-label': 'File contents'}))
    upload = forms.FileField(required=False, label='Upload a UTF-8 text file (128 KB maximum)')

    def __init__(self, *args, filename, **kwargs):
        self.filename = filename
        super().__init__(*args, **kwargs)
        _style(self)

    def clean(self):
        data = super().clean()
        uploaded = data.get('upload')
        content = data.get('content', '')
        if uploaded:
            if uploaded.name != self.filename:
                raise ValidationError(f'Upload a file named {self.filename}.')
            if uploaded.size > MAX_BYTES:
                raise ValidationError('The file must be no larger than 128 KB.')
            try:
                content = uploaded.read(MAX_BYTES + 1).decode('utf-8-sig')
            except UnicodeDecodeError:
                raise ValidationError('Upload plain UTF-8 text, not a binary file.')
            data['mode'] = 'custom'
        if data.get('mode') == 'default':
            content = default_content(self.filename)
        data['content'] = validate_content(self.filename, content)
        return data


@admin_only_required
@require_http_methods(['GET', 'POST'])
def website_files(request):
    filename = request.GET.get('file', 'robots.txt')
    if filename not in FILENAMES:
        raise Http404
    state = file_state(filename)
    default = default_content(filename)
    target = htaccess_status() if filename == '.htaccess' else {}
    published = target.get('content') if target.get('connected') else state.get('published')
    draft = state.get('draft', published)
    if filename == '.htaccess' and target.get('connected') and 'published' in state:
        last_published = state['published'] if state['published'] is not None else default
        target['changed_externally'] = target.get('content') != last_published
    initial = {'revision': revision(state), 'target_revision': target.get('revision', ''), 'mode': 'default' if draft is None else 'custom',
               'content': default if draft is None else draft}
    if request.method == 'GET' and request.GET.get('download') in ('draft', 'published'):
        content = draft if request.GET['download'] == 'draft' else published
        response = HttpResponse(default if content is None else content, content_type='text/plain; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        response['Cache-Control'] = 'no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response
    form = WebsiteFileForm(request.POST or None, request.FILES or None, filename=filename, initial=initial)
    preview = None
    if request.method == 'POST' and form.is_valid():
        action = request.POST.get('action')
        if action in ('preview', 'import'):
            preview = form.cleaned_data['content']
            form = WebsiteFileForm(filename=filename, initial={**form.cleaned_data, 'upload': None})
        elif action in ('draft', 'publish'):
            try:
                save_file(request.dashboard_user, filename, form.cleaned_data['content'],
                    form.cleaned_data['revision'], publish=action == 'publish',
                    use_default=form.cleaned_data['mode'] == 'default',
                    target_revision=form.cleaned_data.get('target_revision', ''))
                label = 'Published storefront robots.txt.' if filename == 'robots.txt' else 'Wrote .htaccess to the configured storefront folder.'
                messages.success(request, label if action == 'publish' else 'Draft saved. The published file is unchanged.')
                return redirect(reverse('dashboard:seo-files') + '?file=' + filename)
            except ValidationError as exc:
                form.add_error(None, exc)
        else:
            form.add_error(None, 'Choose Preview, Save draft or Publish.')
    history = []
    for row in SEOChange.objects.filter(source='website-files').order_by('-pk')[:100]:
        for change in row.changes:
            if change.get('field') == filename:
                history.append({'date': row.created_at, 'actor': row.actor_id, 'action': change.get('action', 'save')})
        if len(history) >= 10:
            break
    return render(request, 'dashboard/cms/website_files.html', _base_context(request,
        title='Storefront SEO files', active='seo-files', workspace=True, form=form, filename=filename,
        is_robots=filename == 'robots.txt', is_custom=published is not None, target=target,
        storefront_url=site_url(),
        published_content=default if published is None else published, preview=preview,
        default_content=default, live_url=site_url() + 'robots.txt', history=history))
