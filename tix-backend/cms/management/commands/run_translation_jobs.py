from cms.worker_locks import exclusive_worker, renew_worker
import json
from django.core.management.base import BaseCommand,CommandError
from django.utils import timezone
from cms.editorial import EditorialError
from cms.models import TranslationReview,CMSWorkerRun
from cms.translation_provider import configuration,translate_job,recover_expired_translation_jobs

class Command(BaseCommand):
    help='Process explicitly queued Arabic drafts with the configured provider. Never publishes.'
    def add_arguments(self,parser):
        parser.add_argument('--limit',type=int,default=5)
        parser.add_argument('--recover-only',action='store_true')
    @exclusive_worker('translation')
    def handle(self,*args,**options):
        if not options['recover_only']:
            try:configuration()
            except EditorialError as exc:raise CommandError(str(exc)) from exc
        worker,_=CMSWorkerRun.objects.get_or_create(name='translation')
        CMSWorkerRun.objects.filter(pk=worker.pk).update(started_at=timezone.now(),state='running')
        result={'recovered':recover_expired_translation_jobs(),'processed':0,'blocked':0}
        try:
            if not options['recover_only']:
                ids=list(TranslationReview.objects.filter(status='queued',attempts__lt=3).order_by('pk').values_list('pk',flat=True)[:max(1,min(options['limit'],100))])
                for pk in ids:
                    renew_worker()
                    try:translate_job(pk);result['processed']+=1
                    except EditorialError:
                        result['blocked']+=1
                        # Configuration, source or budget changed; leave the rest queued.
                        break
        except Exception:
            CMSWorkerRun.objects.filter(pk=worker.pk).update(state='failed',finished_at=timezone.now(),result={'error':'Translation worker failed; approved Arabic unchanged.'})
            raise
        CMSWorkerRun.objects.filter(pk=worker.pk).update(state='blocked' if result['blocked'] else 'completed',finished_at=timezone.now(),result=result)
        self.stdout.write(json.dumps(result))
