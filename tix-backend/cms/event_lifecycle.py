"""Occurrence status shared by CMS, catalogue, schema and checkout."""
from datetime import timedelta
from hashlib import sha256
import json

from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Coalesce
from django.utils import timezone
from api.models import Event
from cms.models import EventLifecycle, CMSWriteAudit, SitePage, LiveContentModule, SEOIssue
from cms.editorial import authorise, EditorialError
from cms.public_cache import bump_public_cache, clear_stable_catalog_blobs

def invalidate_lifecycle():
    clear_stable_catalog_blobs()
    bump_public_cache()

BLOCKED = {'cancelled', 'postponed', 'ended'}
LABELS = {
    'en': {'scheduled':'Scheduled','rescheduled':'Event rescheduled','postponed':'Event postponed — new date to be confirmed','cancelled':'Event cancelled','ended':'Event ended'},
    'ar': {'scheduled':'في الموعد المحدد','rescheduled':'تم تغيير موعد الفعالية','postponed':'تأجلت الفعالية — سيُعلن الموعد الجديد لاحقاً','cancelled':'أُلغيت الفعالية','ended':'انتهت الفعالية'},
}


def state_for(event):
    try: return event.seo_lifecycle
    except EventLifecycle.DoesNotExist: return None


def effective_start(event):
    state = state_for(event)
    return state.start if state and state.start else event.match_date


def public_state(event, locale='en', now=None):
    state = state_for(event)
    now = now or timezone.now()
    start = effective_start(event)
    end = state.end if state else None
    cutoff = end or (start + timedelta(minutes=state.grace_minutes if state else 240) if start else None)
    status = state.status if state else 'scheduled'
    if status not in BLOCKED and cutoff and cutoff <= now: status = 'ended'
    locale = 'ar' if locale == 'ar' else 'en'
    notice = (state.notice_ar if locale == 'ar' else state.notice) if state else ''
    return {
        'status': status, 'label': LABELS[locale][status], 'notice': notice or LABELS[locale][status],
        'notice_ar': state.notice_ar if state else '',
        'start': start.isoformat() if start else None, 'end': end.isoformat() if end else None,
        'previous_start': state.previous_start.isoformat() if state and state.previous_start else None,
        'can_purchase': status not in BLOCKED,
        'imminent': bool(start and now <= start <= now + timedelta(days=7) and status not in BLOCKED),
        'ending': state.ending if state and status in ('ended','cancelled') else 'pending',
    }


def upcoming_events(qs=None, now=None):
    qs = qs if qs is not None else Event.objects.all()
    return (qs.select_related('seo_lifecycle')
            .annotate(lifecycle_start=Coalesce('seo_lifecycle__start','match_date'))
            .exclude(seo_lifecycle__status__in=BLOCKED)
            .filter(Q(lifecycle_start__gte=now or timezone.now()) | Q(lifecycle_start__isnull=True)))



def current_and_future_events(qs, now=None):
    """Search eligibility using the same end/grace rules as public_state."""
    from django.db.models import DateTimeField, DurationField, ExpressionWrapper, F, Value
    grace = ExpressionWrapper(Coalesce('seo_lifecycle__grace_minutes', Value(240)) * Value(60_000_000), output_field=DurationField())
    return (qs.select_related('seo_lifecycle')
            .annotate(lifecycle_start=Coalesce('seo_lifecycle__start', 'match_date'))
            .annotate(lifecycle_cutoff=Coalesce('seo_lifecycle__end',
                ExpressionWrapper(F('lifecycle_start') + grace, output_field=DateTimeField())))
            .exclude(seo_lifecycle__status__in=BLOCKED)
            .filter(lifecycle_start__isnull=False, lifecycle_cutoff__gt=now or timezone.now()))


def apply_public_state(event, data, locale='en'):
    result = dict(data)
    state = public_state(event, locale)
    result['lifecycle'] = state
    result['event_status'] = state['status']
    result['can_purchase'] = state['can_purchase']
    result['match_date'] = state['start']
    if state_for(event) and state_for(event).start:
        from cms.module_copy import event_timezone
        start = effective_start(event)
        local = start.astimezone(event_timezone(event) or timezone.get_current_timezone())
        result.update(match_time=local.strftime('%H:%M'), event_date_formatted=local.strftime('%d/%m/%Y · %H:%M'),
                      event_date_utc=start.isoformat(), event_date_utc_formatted=start.isoformat())
    if not state['can_purchase']:
        result.update(price_start_from=None, price_with_symbol='', availability=state['status'])
    return result


def require_purchasable(event_id):
    event = Event.objects.select_related('seo_lifecycle').filter(pk=event_id).first()
    if event and not public_state(event)['can_purchase']:
        raise EditorialError('Tickets cannot be purchased for this event because it is cancelled, postponed or ended.')


def revision(event):
    state = state_for(event)
    data = {f.name: getattr(state, f.attname) for f in state._meta.fields} if state else {'date':event.match_date}
    return sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def journal(event_id, actor_id, before, after, action='lifecycle'):
    CMSWriteAudit.objects.create(object_type='api.event.lifecycle',object_id=str(event_id),actor_id=str(actor_id),
        source='cms.event_lifecycle',action=action,changes=[{'field':key,'before':before.get(key),'after':after.get(key)}
        for key in sorted(before.keys() | after.keys()) if before.get(key)!=after.get(key)])


def affected_pages(event):
    identities = {'event': {str(event.pk)}, 'team': {str(event.team_id_a),str(event.team_id_b)},
                  'venue': {str(event.venue_id),str(event.stadium_id)},
                  'tournament': {str(event.tournament_id),str(event.tournament_id_external)}}
    pages = {}
    for page in SitePage.objects.all().iterator(chunk_size=200):
        extra=page.extra or {}; kind=extra.get('entity_kind')
        if str(extra.get('catalog_id') or extra.get('entity_id') or extra.get('event_id') or '') in identities.get(kind,set()):
            pages[page.pk]=page
    for module in LiveContentModule.objects.select_related('page').iterator(chunk_size=200):
        if str(event.pk) in module.event_ids or module.entity_id in identities.get(module.entity_kind,set()):
            pages[module.page_id]=module.page
    return list(pages.values())


def queue_review(event, state):
    from cms.seo_operations import report_issue
    for page in affected_pages(event):
        report_issue('event_lifecycle_review:'+str(event.pk),page,{'event_id':str(event.pk),'status':state.status,
            'start':state.start.isoformat() if state.start else None,
            'instruction':'Review event dates and facts. Ended/cancelled occurrences need an explicit archive, equivalent redirect, 404 or 410 decision.'})


@transaction.atomic
def set_lifecycle(event_id, actor, status, reason, start=None, end=None, *, notice=None, notice_ar=None,
                  grace_minutes=None, expected_revision=None):
    authorise(actor)
    event = Event.objects.select_for_update().select_related('seo_lifecycle').get(pk=event_id)
    if expected_revision is not None and revision(event)!=expected_revision:
        raise EditorialError('This event changed while you were editing. Reload and review the latest state.')
    old=state_for(event); old_status=old.status if old else 'scheduled'; before=public_state(event)
    previous=effective_start(event)
    if status not in LABELS['en'] or not reason.strip() or len(reason)>500:
        raise EditorialError('Choose a status and provide a reason of up to 500 characters.')
    if start and timezone.is_naive(start) or end and timezone.is_naive(end):
        raise EditorialError('Dates must include a timezone.')
    if status=='rescheduled' and (not start or start==previous):
        raise EditorialError('Rescheduling requires a different confirmed start date and time.')
    if start and status!='rescheduled': raise EditorialError('Use Rescheduled to change the confirmed date.')
    new_start=start if status=='rescheduled' else previous
    if status in ('scheduled','rescheduled') and new_start and new_start<=timezone.now():
        raise EditorialError('A scheduled event must have a future start date; use Ended for a completed event.')
    new_end=end if end is not None else (old.end if old and status!='rescheduled' else None)
    if new_end and (not new_start or new_end<=new_start): raise EditorialError('End must be after start.')
    if grace_minutes is not None and not 0<=grace_minutes<=1440: raise EditorialError('Grace window must be between 0 and 1440 minutes.')
    if old and old.ending in ('redirect','not_found','gone') and status not in ('ended','cancelled'):
        raise EditorialError('Remove the reviewed URL routing rules before reopening this event, then reset its ending to archive.')
    row=old or EventLifecycle(event=event)
    row.status=status;row.reason=reason;row.actor_id=str(actor.pk);row.start=new_start;row.end=new_end
    if status=='rescheduled': row.previous_start=previous
    if grace_minutes is not None:row.grace_minutes=grace_minutes
    for field,value in [('notice',notice),('notice_ar',notice_ar)]:
        if value is not None:
            from cms.editorial import validate_value
            validate_value(value)
            if '<' in value or '>' in value:raise EditorialError('Public notices must be plain text.')
            setattr(row,field,value)
    if old and old_status!=status:
        row.ending='pending';row.ending_reviewed_at=None;row.ending_reviewed_by='';row.ending_reason=''
    row.full_clean();row.save()
    event._state.fields_cache['seo_lifecycle']=row
    after=public_state(event);after['reason']=reason
    journal(event.pk,actor.pk,before,after)
    queue_review(event,row)
    transaction.on_commit(invalidate_lifecycle)
    return row


@transaction.atomic
def review_ending(event_id, actor, decision, reason, destination='', equivalent=False):
    authorise(actor)
    event=Event.objects.select_for_update().select_related('seo_lifecycle').get(pk=event_id)
    if public_state(event)['status'] not in ('ended','cancelled'):
        raise EditorialError('Only ended or cancelled events can receive an ending decision.')
    if decision not in ('archive','redirect','not_found','gone') or not reason.strip():
        raise EditorialError('Choose an ending and record the review reason.')
    pages=[p for p in affected_pages(event) if (p.extra or {}).get('entity_kind')=='event']
    from cms.seo_routes import page_path
    from cms.routing import save_route
    from cms.models import SEORouteRule
    if decision=='redirect' and not equivalent:raise EditorialError('Confirm that the destination is genuinely equivalent, not just the next fixture or season.')
    from cms.seo_routes import normalize_path
    paths=list(dict.fromkeys(path for p in pages if page_path(p) for path in (page_path(p), '/en'+page_path(p), '/ar'+page_path(p))))
    destination=normalize_path(destination) if destination else ''
    if decision=='archive' and SEORouteRule.objects.filter(source_path__in=paths,enabled=True).exists():
        raise EditorialError('Disable the existing routing rules before restoring this historical page.')
    if decision!='archive' and not paths:raise EditorialError('Create/register the event CMS page before reviewing its URL ending.')
    for path in paths:
        if decision!='archive':
            locale=path.split('/')[1]
            target=('/'+locale+destination if locale in ('en','ar') else destination) if destination else ''
            save_route(actor,path,target,{'redirect':301,'not_found':404,'gone':410}[decision],reason)
    row=state_for(event) or EventLifecycle(event=event,status='ended',start=event.match_date,reason=reason,actor_id=str(actor.pk))
    before={'ending':row.ending};row.ending=decision;row.ending_reason=reason;row.ending_reviewed_by=str(actor.pk);row.ending_reviewed_at=timezone.now()
    row.full_clean();row.save()
    journal(event.pk,actor.pk,before,{'ending':decision,'reason':reason,'destination':destination},'ending_review')
    # Resolve only this occurrence's direct-page ending issues. Related articles
    # still need a writer to review stale facts.
    SEOIssue.objects.filter(page_id__in=[p.pk for p in pages],kind='event_lifecycle_review:'+str(event.pk)).update(state='resolved')
    transaction.on_commit(invalidate_lifecycle)
    return row


def refresh_ended_events(limit=200, after=''):
    result={'checked':0,'ended':0,'next_after':after}
    events=Event.objects.select_related('seo_lifecycle').filter(pk__gt=after).order_by('pk')[:max(1,min(limit,1000))]
    for candidate in events:
        result['checked']+=1;result['next_after']=candidate.pk
        if public_state(candidate)['status']!='ended' or (state_for(candidate) and state_for(candidate).status in BLOCKED):continue
        with transaction.atomic():
            event=Event.objects.select_for_update().select_related('seo_lifecycle').get(pk=candidate.pk)
            if public_state(event)['status']!='ended' or (state_for(event) and state_for(event).status in BLOCKED):continue
            row=state_for(event) or EventLifecycle(event=event,start=event.match_date)
            before={'status':row.status};row.status='ended';row.actor_id='system';row.reason='Confirmed start plus grace window has elapsed.';row.save()
            journal(event.pk,'system',before,{'status':'ended','reason':row.reason})
            queue_review(event,row);transaction.on_commit(invalidate_lifecycle);result['ended']+=1
    return result


def localize_lifecycle_payload(value, locale):
    if isinstance(value,list):return [localize_lifecycle_payload(child,locale) for child in value]
    if not isinstance(value,dict):return value
    result={key:localize_lifecycle_payload(child,locale) for key,child in value.items()}
    if isinstance(result.get('lifecycle'),dict):
        state=result['lifecycle'];status=state.get('status')
        if locale=='ar' and status in LABELS['ar']:
            state['label']=LABELS['ar'][status]
            state['notice']=state.get('notice_ar') or state['label']
        state.pop('notice_ar',None)
    return result
