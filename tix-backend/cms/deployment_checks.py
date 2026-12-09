"""Read-only technical preflight; deliberately not a launch certification."""
import json
from urllib.parse import urlsplit
from django.conf import settings
from django.db import connection
from django.db.models import Q
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone
from datetime import timedelta

def deployment_report():
    checks=[]
    def record(name,passed,detail):checks.append({'check':name,'passed':passed,'detail':detail})
    executor=MigrationExecutor(connection)
    pending=executor.migration_plan(executor.loader.graph.leaf_nodes())
    record('migrations',not pending,f'{len(pending)} unapplied migrations')
    origin=urlsplit(getattr(settings,'FRONTEND_URL',''))
    record('storefront_origin',origin.scheme=='https' and bool(origin.hostname) and origin.hostname not in ('localhost','127.0.0.1'),
           'Configure the public HTTPS storefront origin for live verification.')
    record('debug_disabled',not settings.DEBUG,'DEBUG must be disabled for a public deployment.')
    backend=settings.CACHES['default']['BACKEND']
    shared=any(name in backend for name in ('RedisCache','PyMemcacheCache','PyLibMCCache','DatabaseCache'))
    record('shared_cache',shared,'Use a network/shared cache for multi-host deployments; local memory/file caches do not prove cross-host invalidation.')
    if not pending:
        from cms.models import CMSWorkerRun,EditorialBulkJob
        worker=CMSWorkerRun.objects.filter(pk='editorial').first()
        healthy=bool(worker and worker.state=='completed' and worker.finished_at and worker.finished_at>=timezone.now()-timedelta(minutes=10))
        record('editorial_worker',healthy,'An editorial worker must finish successfully within the last ten minutes.')
        for name, minutes in [('inventory', 60)]:
            last = CMSWorkerRun.objects.filter(pk=name).first()
            passed = bool(last and last.state == 'completed' and last.finished_at and last.finished_at >= timezone.now() - timedelta(minutes=minutes))
            record(name + '_worker', passed, f'A successful {name} worker run is required within {minutes} minutes.')
        from django.utils.dateparse import parse_datetime
        health = CMSWorkerRun.objects.filter(pk='content-health').first()
        complete_pass = parse_datetime(str((health.result if health else {}).get('last_complete_pass') or ''))
        recent_pass = bool(complete_pass and timezone.is_aware(complete_pass) and complete_pass >= timezone.now() - timedelta(hours=24))
        record('content_health_pass', recent_pass, 'Complete a content and registered-link scan of every page within 24 hours.')
        blocked=EditorialBulkJob.objects.filter(state='blocked').count()
        record('bulk_jobs',blocked==0,f'{blocked} blocked publication/restoration jobs')
        from cms.models import PublicationDeliveryCheck,LiveContentModule,InventorySnapshot
        overdue=PublicationDeliveryCheck.objects.filter(state='pending',due_at__lt=timezone.now()-timedelta(minutes=10)).count()
        abandoned=PublicationDeliveryCheck.objects.filter(state='running',lease_until__lt=timezone.now()).count()
        record('delivery_queue',overdue+abandoned==0,f'{overdue} overdue and {abandoned} expired delivery checks')
        modules=LiveContentModule.objects.filter(is_visible=True,mode='dynamic').exclude(kind__in=['season','update_log'])
        from cms.live_modules import module_event_ids
        ids={identifier for module in modules.iterator(chunk_size=200) for identifier in module_event_ids(module)}
        from api.models import Event
        eligible=set();fresh=set();identifiers=sorted(ids)
        cutoff=timezone.now()-timedelta(hours=4)
        for offset in range(0,len(identifiers),500):
            batch=identifiers[offset:offset+500]
            eligible.update(Event.objects.filter(pk__in=batch).exclude(seo_lifecycle__status__in=['ended','cancelled','postponed']).filter(Q(seo_lifecycle__start__gte=cutoff)|Q(seo_lifecycle__start__isnull=True,match_date__gte=cutoff)).values_list('pk',flat=True))
            fresh.update(InventorySnapshot.objects.filter(event_id__in=batch,captured_at__gte=timezone.now()-timedelta(minutes=60)).values_list('event_id',flat=True))
        missing=eligible-fresh
        record('active_module_inventory',not missing,f'{len(missing)} of {len(ids)} referenced events lack a snapshot from the last hour')
    import os
    if os.environ.get('CMS_TRANSLATION_ENABLED', '').lower() == 'true':
        record('translation_provider', bool(os.environ.get('OPENAI_API_KEY') and os.environ.get('CMS_TRANSLATION_MODEL')), 'Enabled translation requires server-side credentials and an explicitly configured model.')
    result={'technical_checks':checks,'technical_passed':all(c['passed'] for c in checks),
        'release_certified':False,'external_evidence_required':['Arabic review and full locale coverage','Payment-provider refund reconciliation','GSC property verification','Staging backup restoration','Full bilingual storefront acceptance suite']}
    return result
