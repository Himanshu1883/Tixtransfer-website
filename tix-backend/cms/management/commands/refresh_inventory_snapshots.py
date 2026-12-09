from cms.worker_locks import exclusive_worker, renew_worker
import json
import time
from contextlib import nullcontext
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from api.services.event_inventory import get_event_inventory
from cms.models import CMSWorkerRun


class Command(BaseCommand):
    help = 'Refresh inventory sequentially. Use --resume for a scheduled catalogue scan with a saved cursor.'

    def add_arguments(self, parser):
        parser.add_argument('--after', default='')
        parser.add_argument('--limit', type=int, default=50)
        parser.add_argument('--event-id', default='')
        parser.add_argument('--all-events', action='store_true')
        parser.add_argument('--resume', action='store_true')
        parser.add_argument('--max-seconds', type=int, default=0, help='Stop between events after this time budget; zero disables it.')
        parser.add_argument('--yield-to-catalog', action='store_true', help='Defer while catalog sync owns the supplier worker lock.')

    @exclusive_worker('inventory')
    def handle(self, *args, **options):
        if options['resume'] and (options['after'] or options['event_id']):
            raise CommandError('Use --resume alone, or choose an explicit event/cursor.')
        if options['max_seconds'] < 0:
            raise CommandError('--max-seconds must be non-negative.')
        from api.services.catalog_jobs import catalog_lock
        with catalog_lock() if options['yield_to_catalog'] else nullcontext(True) as acquired:
            if not acquired:
                self.stdout.write('Inventory deferred: catalogue sync is running.')
                return
            return self.refresh(options)

    def refresh(self, options):
        started = time.monotonic()
        from cms.event_lifecycle import upcoming_events
        worker = None
        after = options['after']
        if options['resume'] or options['all_events']:
            worker, _ = CMSWorkerRun.objects.get_or_create(name='inventory')
            if options['resume']:
                after = worker.cursor
            CMSWorkerRun.objects.filter(pk=worker.pk).update(started_at=timezone.now(), state='running')
        from api.models import Event
        catalogue = Event.objects.all() if options['all_events'] else upcoming_events()
        query = catalogue.filter(pk__gt=after).order_by('pk')
        if options['event_id']:
            query = query.filter(pk=options['event_id'])
        limit = max(1, min(500, options['limit']))
        # One extra ID detects the end of a pass without another catalogue query.
        keys = query.values_list('pk', flat=True)
        ids = keys.iterator(chunk_size=100) if options['all_events'] else list(keys[:limit + 1])
        result = {'refreshed': 0, 'failed': 0, 'cursor': after, 'pass_complete': options['all_events'] or len(ids) <= limit}
        for event_id in (ids if options['all_events'] else ids[:limit]):
            if options['max_seconds'] and time.monotonic() - started >= options['max_seconds']:
                result['pass_complete'] = False
                result['time_budget_reached'] = True
                break
            renew_worker()
            try:
                get_event_inventory(event_id)
                result['refreshed'] += 1
            except Exception as exc:
                self.stderr.write(f'{event_id}: {type(exc).__name__}; previous snapshot retained')
                result['failed'] += 1
            result['cursor'] = event_id
            if worker:
                CMSWorkerRun.objects.filter(pk=worker.pk).update(cursor=event_id, result=result)
        if worker:
            CMSWorkerRun.objects.filter(pk=worker.pk).update(
                state='blocked' if result['failed'] else 'completed', finished_at=timezone.now(),
                cursor='' if result['pass_complete'] else result['cursor'], result=result)
        self.stdout.write(json.dumps(result))
