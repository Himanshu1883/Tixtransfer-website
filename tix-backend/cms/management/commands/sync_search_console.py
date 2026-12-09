import json
from django.core.management.base import BaseCommand,CommandError
from cms.models import SitePage
from cms.seo_routes import PUBLIC_TYPES,page_path,is_private_path
from cms.search_console import SearchConsoleClient,SearchConsoleError,sync_page

class Command(BaseCommand):
    help='Read Search Console performance and optional indexed-URL inspection in bounded sequential batches.'
    def add_arguments(self,parser):
        parser.add_argument('--limit',type=int,default=10)
        parser.add_argument('--after',type=int,default=0)
        parser.add_argument('--locale',choices=['en','ar'],default='en')
        parser.add_argument('--days',type=int,default=28)
        parser.add_argument('--inspect',action='store_true')
    def handle(self,*args,**options):
        try:client=SearchConsoleClient()
        except SearchConsoleError as exc:raise CommandError(str(exc))
        pages=SitePage.objects.filter(pk__gt=options['after'],is_published=True,page_type__in=PUBLIC_TYPES).order_by('pk')[:max(1,min(options['limit'],50))]
        result={'updated':0,'errors':0,'next_after':options['after']}
        for page in pages:
            path=page_path(page)
            if not path or is_private_path(path):
                result['next_after']=page.pk
                continue
            try:sync_page(page,options['locale'],options['days'],options['inspect'],client);result['updated']+=1
            except SearchConsoleError as exc:
                result['errors']+=1
                self.stderr.write(f'Page {page.pk}: {exc}')
                # Stop this batch on authentication/quota/provider failure; avoid hammering the API.
                break
            result['next_after']=page.pk
        self.stdout.write(json.dumps(result))
        if result['errors']:raise CommandError('Search Console sync stopped; previous successful evidence was preserved.')
