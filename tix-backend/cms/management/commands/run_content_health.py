"""Resume a local database scan; no crawling, translation or publication."""
import json
from django.core.management.base import BaseCommand
from django.utils import timezone
from cms.models import CMSWorkerRun, SitePage
from cms.content_health import scan_content
from cms.internal_links import scan_page_links
from cms.worker_locks import exclusive_worker, renew_worker


class Command(BaseCommand):
    help = 'Scan content and registered internal links in bounded, resumable batches.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=50)

    @exclusive_worker('content-health')
    def handle(self, *args, **options):
        worker = CMSWorkerRun.objects.get(pk='content-health')
        limit = max(1, min(options['limit'], 500))
        after = int(worker.cursor or '0')
        CMSWorkerRun.objects.filter(pk=worker.pk).update(state='running', started_at=timezone.now())
        result = {'checked': 0, 'findings': 0, 'last_complete_pass': worker.result.get('last_complete_pass')}
        ids = list(SitePage.objects.filter(pk__gt=after).order_by('pk').values_list('pk', flat=True)[:limit + 1])
        try:
            for identifier in ids[:limit]:
                renew_worker()
                report = scan_content(1, identifier - 1)
                page = SitePage.objects.filter(pk=identifier).first()
                if page is not None:
                    result['findings'] += len(scan_page_links(page))
                result['checked'] += report['checked']
                result['findings'] += report['findings']
                after = identifier
                CMSWorkerRun.objects.filter(pk=worker.pk).update(cursor=str(after), result=result)
            complete = len(ids) <= limit
            if complete:
                result['last_complete_pass'] = timezone.now().isoformat()
            result['pass_complete'] = complete
            CMSWorkerRun.objects.filter(pk=worker.pk).update(state='completed', finished_at=timezone.now(),
                cursor='' if complete else str(after), result=result)
        except Exception:
            CMSWorkerRun.objects.filter(pk=worker.pk).update(state='failed', finished_at=timezone.now(), result=result)
            raise
        self.stdout.write(json.dumps(result))
