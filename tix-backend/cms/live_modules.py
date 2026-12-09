"""One inventory snapshot per render, shared by visible module data and schema."""
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit

from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from api.models import Event
from cms.editorial import EditorialError, authorise, validate_value
from cms.i18n import fetch_catalog_name_map, resolve_catalog_name
from cms.inventory_snapshots import summaries
from cms.models import LiveContentModule, EventLifecycle, LocaleString, SEOChange, SitePage
from cms.pages.event_slug import event_public_href
from cms.public_cache import bump_public_cache

LABELS = {
 'en': {'live':'Available', 'stale':'Prices last checked', 'unknown':'Check availability', 'sold_out':'Currently unavailable',
        'ended':'Event ended', 'cancelled':'Event cancelled', 'postponed':'Event postponed', 'from':'From', 'buy':'View tickets',
        'tickets':'Tickets available', 'listings':'Listings', 'vip':'Hospitality tickets', 'away':'Away tickets', 'vip_from':'Hospitality from', 'cheapest':'Cheapest category', 'trend':'Availability over 7 days', 'up':'Increased', 'down':'Decreased', 'steady':'Unchanged', 'date':'Date', 'venue':'Venue', 'competition':'Competition', 'question':'How much do tickets cost?',
        'days':'days to the event', 'check':'Check current prices on the event page.', 'updated':'Editorial update'},
 'ar': {'live':'متاح', 'stale':'آخر تحقق من الأسعار', 'unknown':'تحقق من التوفر', 'sold_out':'غير متاح حالياً',
        'ended':'انتهت الفعالية', 'cancelled':'أُلغيت الفعالية', 'postponed':'تأجلت الفعالية', 'from':'ابتداءً من', 'buy':'عرض التذاكر',
        'tickets':'التذاكر المتاحة', 'listings':'العروض', 'vip':'تذاكر الضيافة', 'away':'تذاكر الجمهور الضيف', 'vip_from':'أسعار الضيافة تبدأ من', 'cheapest':'الفئة الأقل سعراً', 'trend':'التوفر خلال سبعة أيام', 'up':'زاد', 'down':'انخفض', 'steady':'لم يتغير', 'date':'التاريخ', 'venue':'الملعب', 'competition':'البطولة', 'question':'كم تبلغ أسعار التذاكر؟',
        'days':'أيام حتى الفعالية', 'check':'تحقق من الأسعار الحالية في صفحة الفعالية.', 'updated':'تحديث تحريري'}
}
TITLES_AR = dict(zip([key for key, _ in LiveContentModule.KINDS], [
 'تذاكر الفعاليات','المباريات القادمة','الأسعار حسب الفئة','أسعار التذاكر','معلومات الفعالية','أسئلة عن التذاكر',
 'الموسم','تحديثات المحتوى','موعد الفعالية','فعاليات ذات صلة']))


def audit_module(page_id, actor, field, before, after):
    SEOChange.objects.create(page_id=page_id, actor_id=str(actor.pk), source='live-modules',
        before_revision='', after_revision='', changes=[{'field':field, 'before':before, 'after':after}])


@transaction.atomic
def save_module(page_id, actor, data, module_id=None):
    authorise(actor)
    page = SitePage.objects.select_for_update().get(pk=page_id)
    row = LiveContentModule.objects.select_for_update().get(pk=module_id, page=page) if module_id else LiveContentModule(page=page)
    before = {f.name:getattr(row,f.name) for f in row._meta.fields if f.name not in ('page','created_at','updated_at')} if row.pk else None
    for key in ('kind','title','title_ar','body','body_ar','currency','season','season_ar','mode','entity_kind','entity_id','placement'):
        if key in data:
            setattr(row, key, str(data[key]).strip())
    row.event_ids = list(dict.fromkeys(str(v).strip() for v in data.get('event_ids', []) if str(v).strip()))
    row.is_visible = bool(data.get('is_visible', True))
    row.sort_order = int(data.get('sort_order', 10))
    if len(row.event_ids) > 30 or Event.objects.filter(pk__in=row.event_ids).count() != len(row.event_ids):
        raise EditorialError('Choose up to 30 existing catalogue events.')
    if row.entity_kind not in ('', 'team', 'venue', 'tournament') or (row.entity_kind and not row.entity_id):
        raise EditorialError('Select a team, venue or tournament and its catalogue ID.')
    if not re.fullmatch('[A-Z]{3}', row.currency):
        raise EditorialError('Use a three-letter currency code, such as GBP.')
    if row.mode == 'dynamic' and row.kind not in ('season','update_log') and not row.event_ids and not row.entity_kind:
        raise EditorialError('Select an event or a catalogue entity for this module.')
    if row.kind == 'season' and not row.season:
        raise EditorialError('A reviewed season label is required.')
    if (row.mode == 'manual' or row.kind == 'update_log') and not row.body:
        raise EditorialError('Enter the saved text for this module.')
    for value in (row.title,row.title_ar,row.body,row.body_ar,row.season,row.season_ar):
        validate_value(value)
        from cms.module_copy import validate_copy
        validate_copy(value)
        if '<' in value or '>' in value:
            raise EditorialError('Use plain text for module copy.')
    from cms.module_copy import TOKEN
    for field in ('title','title_ar','body','body_ar','season','season_ar'):
        value=getattr(row,field)
        if TOKEN.search(value) and (field not in ('body','body_ar') or row.kind not in ('smart_sentence','data_faq') or row.mode=='manual'):
            raise EditorialError('Live tokens are supported in dynamic smart-sentence and FAQ text only.')
        if field.endswith('_ar') and value:
            from cms.locale_release import coverage_issues
            if coverage_issues({'text':TOKEN.sub('',value)}):
                raise EditorialError('Arabic module copy must be translated before saving.')
    row.reviewed_by = str(actor.pk)
    row.reviewed_at = timezone.now()
    row.full_clean(); row.save()
    after = {f.name:getattr(row,f.name) for f in row._meta.fields if f.name not in ('page','created_at','updated_at')}
    audit_module(page.pk, actor, f'module:{row.pk}', json.loads(json.dumps(before, default=str)), json.loads(json.dumps(after, default=str)))
    transaction.on_commit(bump_public_cache)
    return row


from cms.event_lifecycle import set_lifecycle


def module_event_ids(module):
    if module.event_ids:
        return module.event_ids[:30]
    filters = {'team': Q(team_id_a=module.entity_id)|Q(team_id_b=module.entity_id),
               'venue': Q(venue_id=module.entity_id), 'tournament': Q(tournament_id=module.entity_id)}
    if module.entity_kind not in filters:
        return []
    from cms.event_lifecycle import upcoming_events
    return list(upcoming_events().filter(filters[module.entity_kind])
                .order_by('lifecycle_start','pk').values_list('pk',flat=True)[:10])


def render_modules(page, locale='en', now=None, preview_state=None):
    locale = 'ar' if locale == 'ar' else 'en'; labels = LABELS[locale]; now = now or timezone.now()
    from cms.editions import page_edition
    edition = page_edition(page)
    modules = list(page.live_modules.filter(is_visible=True))
    if edition:
        for module in modules:
            module.season, module.season_ar = edition.name, edition.name_ar
    refs = {m.pk:module_event_ids(m) for m in modules}
    ids = list(dict.fromkeys(v for values in refs.values() for v in values))[:100]
    events = {str(e.pk):e for e in Event.objects.select_related('seo_lifecycle').filter(pk__in=ids)}
    inventory = summaries(ids, now)
    from cms.module_copy import event_timezone, resolve_copy
    from cms.inventory_snapshots import availability_trends
    trends = availability_trends(ids, now)
    lifecycle = {str(r.event_id):r for r in EventLifecycle.objects.filter(event_id__in=ids)}
    names = fetch_catalog_name_map('ar') if locale == 'ar' else {}
    event_ar = dict(LocaleString.objects.filter(object_type='api.event', object_id__in=ids, locale='ar', field_name='match_name').values_list('object_id','value')) if locale == 'ar' else {}
    def text(value):
        if locale == 'en' or not value:return value
        from cms.locale_release import coverage_issues
        if not coverage_issues({'text':value}):return value
        translated=resolve_catalog_name(value,names) or ''
        return translated if not coverage_issues({'text':translated}) else ''
    rows = {}
    for identifier, event in events.items():
        from cms.event_lifecycle import public_state
        state = lifecycle.get(identifier); snapshot = inventory.get(identifier,{})
        public = public_state(event, locale, now)
        start = state.start if state and state.start else event.match_date
        condition = snapshot.get('state','unknown')
        if not public['can_purchase']: condition = public['status']
        # A future reschedule must not inherit an ended state based on the supplier's old date.
        elif state and state.status == 'rescheduled' and condition == 'ended': condition = 'unknown'
        if preview_state in ('sold_out','stale','ended'):
            condition=preview_state
        title = event.match_name if locale == 'en' else text(event_ar.get(identifier,'')) or text(event.match_name)
        if not title and locale == 'ar':
            a,b = text(event.team_name_a),text(event.team_name_b)
            title = f'{a} ضد {b}' if a and b else ''
        if not title: continue
        zone = event_timezone(event)
        local_start = start.astimezone(zone) if start and zone else None
        time_known=bool(state and state.status=='rescheduled' and state.start) or bool(re.fullmatch(r'(?:[01]?[0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9])?',event.match_time or ''))
        href = event_public_href(event, '')
        if not href.startswith('/') or href.startswith('//'): continue
        href = re.sub(r'^/(en|ar)(/|$)', '/', href)
        rows[identifier] = {'id':identifier,'title':title,'venue':text(event.stadium_name),
            'competition':text(event.tournament_name),'date':start.isoformat() if start else None,
            'timezone':str(zone) if zone else None,
            'date_text':local_start.strftime('%Y-%m-%d') if local_start else '',
            'time_text':local_start.strftime('%H:%M') if local_start and time_known else '',
            'time_known':time_known,
            'availability_trend':trends.get(identifier),
            'previous_start':state.previous_start.isoformat() if state and state.previous_start else None,
            'event_status':public['status'], 'can_purchase':public['can_purchase'], 'notice':public['notice'], 'end':public['end'], 'state':condition,'state_label':labels[condition],
            'href':f'/{locale}{href}', 'snapshot_id':snapshot.get('snapshot_id'),'captured_at':snapshot.get('captured_at'),
            'currencies':snapshot.get('currencies',{}) if condition in ('live','stale') else {},
            'days': max(0,((local_start.date()-now.astimezone(zone).date()).days if local_start else (start.date()-now.date()).days)) if start and start > now else None}
    output=[]
    for module in modules:
        title = module.title if locale == 'en' else module.title_ar
        if locale == 'ar' and module.title and not title: continue
        title = title or (dict(LiveContentModule.KINDS)[module.kind] if locale == 'en' else TITLES_AR[module.kind])
        body = module.body if locale == 'en' else module.body_ar
        if locale == 'ar' and module.body and not body: continue
        item={'id':module.pk,'kind':module.kind,'mode':module.mode,'placement':module.placement,'title':title,'body':body,'events':[],
              'labels':labels,'locale':locale,'reviewed_at':module.reviewed_at.isoformat() if module.reviewed_at else None}
        if module.mode == 'manual': output.append(item); continue
        if module.kind == 'season':
            item['season'] = module.season if locale == 'en' else module.season_ar
            if not item['season']: continue
        for identifier in refs[module.pk]:
            if identifier not in rows: continue
            event={**rows[identifier]}; prices=event.pop('currencies').get(module.currency,{})
            amount=prices.get('minimum_price')
            event['currency']=module.currency; event['minimum_price']=amount
            for field in ('ticket_count','listing_count','vip_ticket_count','away_ticket_count'):
                event[field]=prices.get(field) or None
            event['amount_text']=f'{Decimal(amount):,.2f} {module.currency}' if amount else ''
            vip=prices.get('vip_minimum')
            event['vip_price_text']=f'{Decimal(vip):,.2f} {module.currency}' if vip else ''
            minima=prices.get('category_minima',{})
            event['cheapest_category']=text(min(minima,key=lambda k:Decimal(minima[k]))) if minima else ''
            event['resolved_body']=resolve_copy(body,event,module.season if locale=='en' else module.season_ar) if body else ''
            event['price_text']=f"{labels['from']} {Decimal(amount):,.2f} {module.currency}" if amount else ''
            event['categories']=[{'label':text(k),'amount':v,'price_text':f'{Decimal(v):,.2f} {module.currency}'}
                for k,v in prices.get('category_minima',{}).items() if text(k)]
            item['events'].append(event)
        if module.kind not in ('season','update_log') and not item['events']: continue
        if module.kind == 'category_prices' and not any(e['categories'] for e in item['events']): continue
        if module.kind == 'time_to_event' and not any(e['days'] is not None and e['state'] not in ('cancelled','postponed','ended') for e in item['events']): continue
        if module.kind == 'ticket_card' and page.page_type == SitePage.TYPE_ENTITY_DETAIL and (page.extra or {}).get('entity_kind') == 'event':
            from cms.seo import site_url
            nodes=[]
            page_event_id=str((page.extra or {}).get('catalog_id') or (page.extra or {}).get('entity_id') or (page.extra or {}).get('event_id') or '')
            for e in item['events']:
                if e['id'] != page_event_id: continue
                if not e['date'] or not e['venue']: continue
                node={'@type':'Event', '@id':site_url().rstrip('/')+e['href']+'#live-event', 'name':e['title'],
                      'startDate':e['date'], 'url':site_url().rstrip('/')+e['href'],
                      'location':{'@type':'Place','name':e['venue']},
                      'eventStatus':'https://schema.org/'+{'cancelled':'EventCancelled','postponed':'EventPostponed',
                          'rescheduled':'EventRescheduled'}.get(e['event_status'],'EventScheduled')}
                if e['end']: node['endDate']=e['end']
                if e['previous_start'] and e['event_status']=='rescheduled': node['previousStartDate']=e['previous_start']
                if e['state']=='live' and e['minimum_price']:
                    node['offers']={'@type':'Offer','name':labels['buy'],'price':e['minimum_price'],
                        'priceCurrency':e['currency'],'availability':'https://schema.org/InStock','url':node['url']}
                nodes.append(node)
            if nodes: item['schema']={'@context':'https://schema.org','@graph':nodes}
        if module.kind == 'data_faq':
            faq=[{'question':f"{labels['question']} {e['title']}", 'answer':(e['resolved_body'] if body else e['price_text'] or e['state_label']) or labels['check']} for e in item['events']]
            item['faq']=faq
            item['schema']={'@context':'https://schema.org','@type':'FAQPage','mainEntity':[
                {'@type':'Question','name':r['question'],'acceptedAnswer':{'@type':'Answer','text':r['answer']}} for r in faq]}
        output.append(item)
    # Content-address the complete rendered module response, not just inventory IDs.
    # A verifier uses this exact evidence so a later price change cannot cause a false mismatch.
    payload={'page_id':page.pk,'locale':locale,'modules':output}
    snapshot_key=sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    payload['snapshot_key']=snapshot_key
    if output and not preview_state:
        cache.add('cms:module-evidence:'+snapshot_key,payload,3600)
    return payload


@transaction.atomic
def connect_article(post_id,actor):
    """Explicitly connect an existing article; never scrape or seed article content."""
    authorise(actor)
    from cms.models import BlogPost
    post=BlogPost.objects.select_for_update().get(pk=post_id)
    page,created=SitePage.objects.get_or_create(slug='article-modules-'+post.pk.hex,defaults={
        'title':post.title,'page_type':SitePage.TYPE_CONTENT,'is_published':True,
        'extra':{'blog_id':str(post.pk),'seo_only':True,'seo':{'index':False,'include_in_sitemap':False}}})
    if created:
        audit_module(page.pk,actor,'article_connection',None,{'blog_id':str(post.pk)})
        transaction.on_commit(bump_public_cache)
    return page


def module_payload(page,locale='en'):
    """One shared response for SEO metadata and visible modules during the cache window."""
    from cms.public_cache import content_cache_version, INVENTORY_WIRE_KEY
    if not page or not page.is_published:return {'locale':locale,'modules':[]}
    key=f'cms:shared-modules:v2:{content_cache_version()}:{cache.get(INVENTORY_WIRE_KEY, 0)}:{page.pk}:{locale}'
    payload=cache.get(key)
    if payload is None:
        payload=render_modules(page,locale)
        cache.set(key,payload,15)
    return payload
