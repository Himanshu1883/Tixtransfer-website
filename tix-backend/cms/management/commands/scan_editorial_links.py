import json
from django.core.management.base import BaseCommand
from cms.models import SitePage
from cms.seo_routes import PUBLIC_TYPES
from cms.internal_links import scan_page_links
class Command(BaseCommand):
    help='Scan stored editorial links in a bounded batch. Does not request remote URLs or modify copy.'
    def add_arguments(self,p):
        p.add_argument('--after',type=int,default=0);p.add_argument('--limit',type=int,default=50)
    def handle(self,*args,**options):
        pages=list(SitePage.objects.filter(page_type__in=PUBLIC_TYPES,pk__gt=options['after']).order_by('pk')[:max(1,min(options['limit'],500))])
        findings=sum(len(scan_page_links(page)) for page in pages)
        self.stdout.write(json.dumps({'checked':len(pages),'findings':findings,'next_after':pages[-1].pk if pages else options['after']}))
