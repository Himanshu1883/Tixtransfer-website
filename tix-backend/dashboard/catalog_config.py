from urllib.parse import urlsplit
from django import forms
from django.conf import settings
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from api.models import ApiConnection, CatalogSyncRun, CatalogResetBackup
from api.services.catalog_jobs import enqueue, stop_run, next_midnight_ist, SYNC_SCOPES
from dashboard.cron_status import cron_rows
from dashboard.auth import admin_only_required
from dashboard.cms.forms import _style
from dashboard.views import _base_context


class ConnectionForm(forms.ModelForm):
    token = forms.CharField(required=False, widget=forms.PasswordInput(render_value=False), label='API key', help_text='Paste your provider API key. Leave blank to keep the saved key; it is never shown again.')

    class Meta:
        model = ApiConnection
        fields = ['name', 'base_url', 'token', 'enabled', 'automated']
        labels = {'base_url': 'API base URL', 'automated': 'Enable automated sync'}
        help_texts = {'base_url': 'SeatsBrokers-compatible base URL, for example https://sandbox-externalapi.seatsbrokers.com. Do not include /api/events.', 'automated': 'The catalog worker must be running. Runs daily at 12:00 AM IST (Asia/Kolkata).'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)

    def clean_base_url(self):
        value = self.cleaned_data['base_url'].rstrip('/')
        parsed = urlsplit(value)
        if parsed.scheme != 'https' or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise forms.ValidationError('Use an HTTPS base URL without credentials, query parameters or a fragment.')
        return value

    def clean_token(self):
        value = self.cleaned_data.get('token', '').strip()
        if value.lower().startswith('bearer '):
            value = value[7:].strip()
        if value.lower().startswith('authorization:'):
            raise forms.ValidationError('Paste only the API key, without the Authorization header.')
        return value

    def clean(self):
        data = super().clean()
        if not data.get('token') and not self.instance.token_encrypted:
            self.add_error('token', 'Enter the API token for this connection.')
        elif not data.get('token'):
            from api.services.connection_secrets import ConnectionSecretError
            try:
                self.instance.get_token()
            except ConnectionSecretError as exc:
                self.add_error('token', str(exc))
        return data


def snapshot(connection):
    runs = list(connection.runs.all()[:20]) if connection.pk else []
    return [{'id': run.pk, 'status': run.status, 'trigger': run.trigger, 'scope': run.scope,
             'created_at': run.created_at.isoformat(), 'started_at': run.started_at.isoformat() if run.started_at else None,
             'finished_at': run.finished_at.isoformat() if run.finished_at else None,
             'counts': run.counts, 'progress': run.progress, 'error': run.error} for run in runs]


@never_cache
@admin_only_required
def catalog_config(request):
    connection = ApiConnection.objects.filter(key='seatsbrokers').first() or ApiConnection(key='seatsbrokers')
    form = ConnectionForm(instance=connection)
    if request.method == 'POST':
        action = request.POST.get('action')
        if action in ('reset', 'restore', 'resume-reset'):
            from api.services.catalog_reset import reset_and_enqueue, restore_backup, resume_reset
            try:
                if action == 'reset':
                    if request.POST.get('confirmation') != 'RESET CATALOG':
                        raise ValueError('Type RESET CATALOG to confirm.')
                    run = reset_and_enqueue(connection)
                    messages.success(request, f'Safe reset #{run.pk} queued. The worker will verify the live API, back up the catalog, clear it and resync. CMS and SEO are retained.')
                elif action == 'restore':
                    if request.POST.get('confirmation') != 'RESTORE CATALOG':
                        raise ValueError('Type RESTORE CATALOG to confirm.')
                    restore_backup(int(request.POST.get('backup_id', '0')))
                    messages.success(request, 'Catalog backup restored. CMS and SEO retained.')
                else:
                    run = resume_reset(connection)
                    messages.success(request, f'Reset sync #{run.pk} is {run.status}.')
            except (ValueError, CatalogResetBackup.DoesNotExist) as exc:
                messages.error(request, str(exc))
            return redirect('dashboard:catalog-config')
        if action == 'stop':
            run_id = request.POST.get('run_id', '')
            if connection.pk and run_id.isdigit() and stop_run(connection, int(run_id)):
                messages.success(request, 'Stop requested. Saved records are kept; automated syncing resumes at midnight IST.')
            else:
                messages.info(request, 'This sync is already stopped or finished.')
            return redirect('dashboard:catalog-config')
        if action == 'sync':
            try:
                if not connection.pk:
                    raise ValueError('Save the connection before syncing.')
                scope = request.POST.get('scope', 'all')
                if scope not in SYNC_SCOPES:
                    raise ValueError('Choose a valid catalog type.')
                run, created = enqueue(connection, scope=scope)
                messages.success(request, f'Sync #{run.pk} queued.' if created else f'Sync #{run.pk} is already {run.status}.')
            except ValueError as exc:
                messages.error(request, str(exc))
            return redirect('dashboard:catalog-config')
        if action in ('save', 'save_sync'):
            form = ConnectionForm(request.POST, instance=connection)
            if form.is_valid():
                connection = form.save(commit=False)
                if form.cleaned_data['token']:
                    connection.set_token(form.cleaned_data['token'])
                connection.next_run_at = next_midnight_ist() if connection.automated else None
                connection.save()
                pending = connection.runs.filter(status='queued')
                if not connection.enabled:
                    pending.update(status='cancelled', finished_at=timezone.now(), progress='Connection disabled before sync started.')
                elif not connection.automated:
                    pending.filter(trigger='scheduled').update(status='cancelled', finished_at=timezone.now(), progress='Scheduled sync disabled before it started.')
                if action == 'save_sync':
                    try:
                        run, created = enqueue(connection)
                        messages.success(request, f'Connection saved. Sync #{run.pk} queued.' if created else f'Connection saved. Sync #{run.pk} is already {run.status}.')
                    except ValueError as exc:
                        messages.warning(request, f'Connection saved. {exc}')
                else:
                    messages.success(request, 'Connection saved. You can start a sync when ready.')
                return redirect('dashboard:catalog-config')
    from api.services.catalog_reset import MODELS
    backup = CatalogResetBackup.objects.values('pk', 'created_at', 'restored', 'completed').order_by('-pk').first()
    return render(request, 'dashboard/catalog_config.html', _base_context(request,
        active='catalog-config', title='API & sync', form=form, connection=connection,
        runs=snapshot(connection), cron_rows=cron_rows(connection), catalog_counts={m._meta.verbose_name_plural: m.objects.count() for m in MODELS}, reset_backup=backup, local_worker_autostart=settings.CATALOG_SYNC_AUTOSTART))


@never_cache
@admin_only_required
def catalog_status(request):
    connection = ApiConnection.objects.filter(key='seatsbrokers').first()
    return JsonResponse({'runs': snapshot(connection) if connection else [],
        'worker_seen_at': connection.worker_seen_at.isoformat() if connection and connection.worker_seen_at else None,
        'next_run_at': connection.next_run_at.isoformat() if connection and connection.next_run_at else None})

