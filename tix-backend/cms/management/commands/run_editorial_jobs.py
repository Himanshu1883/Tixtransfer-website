from cms.worker_locks import exclusive_worker, renew_worker
import json
from django.core.management.base import BaseCommand
from django.utils import timezone
from cms.seo_operations import run_due_publications
from cms.delivery import run_delivery_checks
from cms.bulk_jobs import run_bulk_jobs
from cms.event_lifecycle import refresh_ended_events
from cms.models import CMSWorkerRun
from cms.indexnow import run_submissions
from cms.search_console import run_refreshes


class Command(BaseCommand):
    help = 'Run publication, bulk and delivery jobs plus a bounded lifecycle scan. Schedule every minute.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=50)

    @exclusive_worker('editorial')
    def handle(self, *args, **options):
        from cms.meta_import_jobs import run_jobs
        from django.core.management.base import CommandError
        try:
            run_jobs()
        except CommandError as exc:
            if 'already running' not in str(exc):
                raise
        limit=max(1,min(options['limit'],500))
        worker,_=CMSWorkerRun.objects.get_or_create(name='editorial')
        started=timezone.now()
        CMSWorkerRun.objects.filter(pk=worker.pk).update(started_at=started,state='running')
        try:
            result={'publications':run_due_publications(limit),'bulk':run_bulk_jobs(min(limit,100)),
                    'delivery':run_delivery_checks(min(limit,20)),
                    'lifecycle':refresh_ended_events(limit,worker.cursor),
                    'search_console':run_refreshes(), 'indexnow':run_submissions()}
        except Exception:
            CMSWorkerRun.objects.filter(pk=worker.pk).update(state='failed',finished_at=timezone.now(),
                result={'error':'Worker failed; inspect the application log. No credentials recorded here.'})
            raise
        scan=result['lifecycle']
        cursor=scan['next_after'] if scan['checked']==limit else ''
        CMSWorkerRun.objects.filter(pk=worker.pk).update(state='completed',finished_at=timezone.now(),cursor=cursor,result=result)
        self.stdout.write(json.dumps(result))
