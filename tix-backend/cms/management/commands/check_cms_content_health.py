import json
from django.core.management.base import BaseCommand
from cms.content_health import scan_content
class Command(BaseCommand):
    help='Scan a bounded batch for stale Arabic, old seasons and ended-event references. Does not rewrite content.'
    def add_arguments(self,parser):
        parser.add_argument('--after',type=int,default=0)
        parser.add_argument('--limit',type=int,default=50)
    def handle(self,*args,**options):
        self.stdout.write(json.dumps(scan_content(options['limit'],options['after'])))
