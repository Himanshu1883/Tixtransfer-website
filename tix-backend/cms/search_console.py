"""Read-only Google Search Console adapter. Credentials never enter CMS responses."""
from datetime import timedelta
import math
from urllib.parse import quote, urlsplit
import requests
from django.conf import settings
from django.utils import timezone
from cms.models import SearchConsoleSnapshot
from cms.seo_routes import page_path, is_private_path

class SearchConsoleError(ValueError):pass


def configured():
    return all(getattr(settings,key,'') for key in ('GSC_PROPERTY','GSC_CLIENT_ID','GSC_CLIENT_SECRET','GSC_REFRESH_TOKEN'))


class SearchConsoleClient:
    def __init__(self,session=None):
        if not configured():raise SearchConsoleError('Search Console access is not configured on the server.')
        self.session=session or requests.Session()
        self.token=None

    def post(self,url,body):
        try:
            if not self.token:
                reply=self.session.post('https://oauth2.googleapis.com/token',data={
                    'client_id':settings.GSC_CLIENT_ID,'client_secret':settings.GSC_CLIENT_SECRET,
                    'refresh_token':settings.GSC_REFRESH_TOKEN,'grant_type':'refresh_token'},timeout=(3,15),allow_redirects=False)
                if reply.status_code!=200:raise SearchConsoleError('Search Console authentication failed; check the authorised account.')
                token_body=reply.json()
                self.token=token_body.get('access_token') if isinstance(token_body,dict) else None
                if not isinstance(self.token,str) or not self.token:raise SearchConsoleError('Search Console did not return an access token.')
            reply=self.session.post(url,json=body,headers={'Authorization':'Bearer '+self.token},timeout=(3,20),allow_redirects=False)
            if reply.status_code!=200:
                raise SearchConsoleError('Search Console quota exceeded; retry later.' if reply.status_code==429 else f'Search Console request failed (HTTP {reply.status_code}).')
            result=reply.json()
            if not isinstance(result,dict):raise SearchConsoleError('Invalid Search Console response.')
            return result
        except (requests.RequestException,ValueError) as exc:
            if isinstance(exc,SearchConsoleError):raise
            # Never expose requests exceptions: these may contain authentication details.
            raise SearchConsoleError('Search Console is unavailable or returned an invalid response.') from None

    def performance(self,url,start,end):
        endpoint='https://www.googleapis.com/webmasters/v3/sites/'+quote(settings.GSC_PROPERTY,safe='')+'/searchAnalytics/query'
        base={'startDate':start.isoformat(),'endDate':end.isoformat(),'type':'web','dataState':'final',
              'dimensionFilterGroups':[{'filters':[{'dimension':'page','operator':'equals','expression':url}]}]}
        total=self.post(endpoint,{**base,'rowLimit':1}).get('rows',[])
        dimensions=self.post(endpoint,{**base,'dimensions':['device','country'],'rowLimit':1000}).get('rows',[])
        def metrics(row):
            if not isinstance(row,dict):raise SearchConsoleError('Invalid Search Console metrics.')
            try:values={k:float(row.get(k,0)) for k in ('clicks','impressions','ctr','position')}
            except (ValueError,TypeError,OverflowError):raise SearchConsoleError('Invalid Search Console metrics.') from None
            if any(not math.isfinite(v) or v<0 for v in values.values()):raise SearchConsoleError('Invalid Search Console metrics.')
            return values
        if not isinstance(total,list) or not isinstance(dimensions,list):raise SearchConsoleError('Invalid Search Console rows.')
        breakdown=[]
        for row in dimensions:
            values=metrics(row);keys=row.get('keys')
            if not isinstance(keys,list) or len(keys)!=2 or any(not isinstance(v,str) for v in keys):
                raise SearchConsoleError('Invalid Search Console dimensions.')
            breakdown.append({'device':keys[0],'country':keys[1],**values})
        return {'totals':metrics(total[0]) if total else metrics({}),
            'breakdown':breakdown,'breakdown_truncated':len(dimensions)>=1000,'search_type':'web'}

    def inspect(self,url):
        result=self.post('https://searchconsole.googleapis.com/v1/urlInspection/index:inspect',
            {'inspectionUrl':url,'siteUrl':settings.GSC_PROPERTY,'languageCode':'en-US'})
        # The indexed version, not a live URL test or an indexing submission.
        inspection=result.get('inspectionResult')
        source=inspection.get('indexStatusResult') if isinstance(inspection,dict) else None
        if not isinstance(source,dict):raise SearchConsoleError('Search Console returned no index status.')
        return {key:source.get(key) for key in ('verdict','coverageState','robotsTxtState','indexingState','lastCrawlTime','pageFetchState','googleCanonical','userCanonical')}


def sync_page(page,locale='en',days=28,inspect=False,client=None):
    path=page_path(page)
    if locale not in ('en','ar') or not path or is_private_path(path) or not page.is_published:
        raise SearchConsoleError('Choose a published public page and a supported locale.')
    origin=str(getattr(settings,'FRONTEND_URL','')).rstrip('/')
    url=origin+'/'+locale+(path if path!='/' else '')
    property=str(getattr(settings,'GSC_PROPERTY',''))
    host=urlsplit(origin).hostname or ''
    if property.startswith('sc-domain:'):
        domain=property[len('sc-domain:'):]
        valid=bool(domain) and (host==domain or host.endswith('.'+domain))
    else:
        parsed=urlsplit(property)
        valid=bool(parsed.hostname) and urlsplit(url).scheme==parsed.scheme and urlsplit(url).netloc==parsed.netloc and url.startswith(property)
    if not valid or urlsplit(url).scheme!='https':raise SearchConsoleError('The storefront URL does not belong to the configured HTTPS Search Console property.')
    client=client or SearchConsoleClient()
    row,_=SearchConsoleSnapshot.objects.get_or_create(page=page,locale=locale,defaults={'url':url})
    end=timezone.now().date()-timedelta(days=3);start=end-timedelta(days=max(1,min(days,90))-1)
    try:
        performance=client.performance(url,start,end)
        row.url=url;row.start_date=start;row.end_date=end;row.performance=performance;row.performance_checked_at=timezone.now();row.error=''
        row.save()
        if inspect:
            row.inspection=client.inspect(url);row.inspection_checked_at=timezone.now();row.save()
    except SearchConsoleError as exc:
        row.error=str(exc);row.save(update_fields=['error','updated_at']);raise
    return row



def queue_refresh(page, locale, actor):
    from django.db import transaction
    from cms.editorial import authorise
    authorise(actor)
    if not configured():
        raise SearchConsoleError('Search Console access is not configured on the server.')
    if not page.is_published or not page_path(page) or is_private_path(page_path(page)) or locale not in ('en','ar'):
        raise SearchConsoleError('Choose a published public page and a supported language.')
    with transaction.atomic():
        row, _ = SearchConsoleSnapshot.objects.get_or_create(page=page, locale=locale, defaults={'url':''})
        row = SearchConsoleSnapshot.objects.select_for_update().get(pk=row.pk)
        if row.refresh_state in ('queued', 'processing'):
            raise SearchConsoleError('This report is already waiting for refresh.')
        row.refresh_state = 'queued'; row.requested_by = str(actor.pk)
        row.save(update_fields=['refresh_state','requested_by','updated_at'])
    return row


def run_refreshes(limit=1):
    from django.db import transaction
    SearchConsoleSnapshot.objects.filter(refresh_state='processing',updated_at__lt=timezone.now()-timedelta(minutes=10)).update(
        refresh_state='failed',error='Refresh interrupted. Previous successful data is retained; queue a retry.')
    processed = 0
    for pk in list(SearchConsoleSnapshot.objects.filter(refresh_state='queued').order_by('updated_at').values_list('pk',flat=True)[:min(limit,2)]):
        with transaction.atomic():
            row = SearchConsoleSnapshot.objects.select_for_update().get(pk=pk)
            if row.refresh_state != 'queued': continue
            row.refresh_state = 'processing';row.save(update_fields=['refresh_state','updated_at'])
        try:
            sync_page(row.page,row.locale,inspect=True)
            SearchConsoleSnapshot.objects.filter(pk=pk).update(refresh_state='complete')
        except SearchConsoleError as exc:
            SearchConsoleSnapshot.objects.filter(pk=pk).update(refresh_state='failed',error=str(exc))
            break  # Stop on quota/authentication failure instead of hammering Google.
        processed += 1
    return {'refreshed':processed}
