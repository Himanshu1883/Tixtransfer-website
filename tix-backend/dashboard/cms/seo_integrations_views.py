from datetime import timedelta
from django.conf import settings
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET
from cms.models import CMSWorkerRun
from cms.search_console import configured as gsc_configured
from cms.indexnow import configured as indexnow_configured
from dashboard.auth import admin_required
from dashboard.views import _base_context

@admin_required
@require_GET
def seo_integrations(request):
    worker=CMSWorkerRun.objects.filter(pk='editorial').first()
    healthy=bool(worker and worker.finished_at and worker.finished_at >= timezone.now()-timedelta(minutes=10) and worker.state=='completed')
    rows=[
        {'name':'Search Console','ready':gsc_configured(),'detail':'Requires a verified property and read-only OAuth credentials. Configuration presence does not prove provider access; queue a report to verify.'},
        {'name':'IndexNow','ready':indexnow_configured(),'detail':'Requires an ownership key and the deployed storefront key-file route. The worker verifies the file before delivery; receipt does not guarantee indexing.'},
        {'name':'Editorial worker','ready':healthy,'detail':'Processes scheduled publishing, delivery checks, Search Console refreshes and IndexNow notifications. A successful run in the last ten minutes is required.'},
        {'name':'Storefront revalidation','ready':bool(settings.FRONTEND_REVALIDATE_URL and settings.REVALIDATE_SECRET),'detail':'Backend and storefront must share the revalidation secret. Verify live delivery after publication to confirm that caches refresh.'},
        {'name':'Apache .htaccess target','ready':bool(getattr(settings,'STOREFRONT_HTACCESS_PATH','')),'detail':'Optional: applies only to an Apache storefront with a configured writable document-root target. Configuration presence is not a successful deployment check.'},
    ]
    return render(request,'dashboard/cms/seo_integrations.html',_base_context(request,title='SEO integrations',active='seo-integrations',workspace=True,integrations=rows))
