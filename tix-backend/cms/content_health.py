"""Bounded content-health scan. Findings never rewrite or unpublish content."""
import re
from datetime import timedelta
from django.utils import timezone
from api.models import Event
from cms.models import SitePage, LiveContentModule, SEOIssue, EventLifecycle, PageLocaleRelease
from cms.seo_operations import report_issue
from cms.editorial import fingerprint,page_rows
from cms.live_modules import module_event_ids
from cms.inventory_snapshots import summaries


HEALTH_KINDS={'ended_event_reference','season_copy_review','module_inventory_unavailable','module_arabic_missing','arabic_source_changed','literal_price_review'}


def current_copy(text):
    # Explicitly marked historical quotations are kept as historical evidence.
    # An ordinary sentence containing a date must still be reviewed.
    from html.parser import HTMLParser
    class Copy(HTMLParser):
        def __init__(self):super().__init__();self.stack=[];self.parts=[]
        def handle_starttag(self,tag,attrs):
            attrs=dict(attrs)
            from cms.rich_text import historical_attributes
            inherited=any(hidden for _,hidden in self.stack)
            historical=tag=='blockquote' and bool(historical_attributes(attrs))
            if tag not in ('img','br','hr','input','meta','link'):self.stack.append((tag,inherited or historical or tag in ('script','style')))
        def handle_endtag(self,tag):
            if tag in [name for name,_ in self.stack]:
                while self.stack:
                    name,_=self.stack.pop()
                    if name==tag:break
        def handle_data(self,data):
            if not any(hidden for _,hidden in self.stack):self.parts.append(data)
    parser=Copy();parser.feed(text)
    return ' '.join(parser.parts)


def scan_content(limit=50,after=0):
    pages=list(SitePage.objects.filter(pk__gt=after).order_by('pk')[:max(1,min(limit,500))])
    findings=0; now=timezone.now()
    for page in pages:
        modules=list(page.live_modules.all())
        ids={v for m in modules for v in module_event_ids(m)}
        lifecycle={row.event_id:row for row in EventLifecycle.objects.filter(event_id__in=ids)}
        ended=set()
        for event in Event.objects.filter(pk__in=ids):
            state=lifecycle.get(event.pk)
            start=state.start if state and state.start else event.match_date
            end=state.end if state and state.end else (start+timedelta(minutes=state.grace_minutes if state else 240) if start else None)
            if state and state.status in ('ended','cancelled'):
                ended.add(event.pk)
            elif (not state or state.status != 'postponed') and end and end < now:
                ended.add(event.pk)
        source_rows=page_rows(page)
        if (page.extra or {}).get('blog_id'):
            from cms.models import BlogPost
            from django.core.exceptions import ValidationError
            try:article=BlogPost.objects.filter(pk=page.extra['blog_id']).first()
            except ValidationError:article=None
            if article:source_rows[('blog',str(article.pk))]=article
        literal_seasons=[]
        literal_prices=[]
        for (kind,pk),row in source_rows.items():
            for field in ('title','seo_title','heading','subheading','body','content_html'):
                text=getattr(row,field,'') or ''
                text=current_copy(text) if isinstance(text,str) else ''
                if field in ('body','content_html') and re.search(r'(?:[£€$]\s*\d|\b(?:GBP|EUR|USD|AED)\s*\d|\d[\d,.]*\s*(?:GBP|EUR|USD|AED)\b)',text):
                    literal_prices.append({'object_type':kind,'object_id':pk,'field':field})
                if isinstance(text,str) and any(int(y)<now.year for y in re.findall(r'\b(20\d{2})\b',text)):
                    literal_seasons.append({'object_type':kind,'object_id':pk,'field':field})
        inventory={}
        identifiers=sorted(ids)
        for offset in range(0,len(identifiers),100):inventory.update(summaries(identifiers[offset:offset+100],now=now))
        unavailable=[identifier for identifier,value in inventory.items() if value.get('state')=='unknown' and identifier not in ended]
        checks={
            'literal_price_review': {'fields':literal_prices[:100],'count':len(literal_prices),'note':'Use a live module for current ticket prices, or explicitly mark a sourced historical quotation.'} if literal_prices else None,
            'ended_event_reference': {'event_ids':sorted(ended)} if ended else None,
            'season_copy_review': {'fields':literal_seasons[:100],'count':len(literal_seasons),'note':'Review historical references; do not replace them automatically.'} if literal_seasons else None,
            'module_inventory_unavailable': {'event_ids':unavailable} if unavailable else None,
            'module_arabic_missing': {'module_ids':[m.pk for m in modules if (m.title and not m.title_ar) or (m.body and not m.body_ar) or (m.kind=='season' and not m.season_ar)]},
        }
        if not checks['module_arabic_missing']['module_ids']: checks['module_arabic_missing']=None
        release=PageLocaleRelease.objects.filter(page=page,locale='ar').first()
        if release and release.source_revision != fingerprint(page_rows(page)):
            PageLocaleRelease.objects.filter(pk=release.pk).update(status='stale')
            checks['arabic_source_changed']={'release_id':release.pk,'reviewer_id':release.reviewer_id}
        else: checks['arabic_source_changed']=None
        for kind,evidence in checks.items():
            if evidence:
                report_issue(kind,page,evidence);findings+=1
            else: SEOIssue.objects.filter(page=page,kind=kind).update(state='resolved')
    return {'checked':len(pages),'findings':findings,'next_after':pages[-1].pk if pages else after}
