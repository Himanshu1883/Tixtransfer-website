"""Reviewed competition editions and season rollover queues."""
import re
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from api.models import Tournament, Event
from cms.models import CompetitionEdition, EditionEvent, PageEdition, SitePage, BlogPost, CMSWriteAudit
from cms.editorial import authorise, EditorialError, page_rows
from cms.public_cache import bump_public_cache


def audit(row, actor, action, before, after):
    CMSWriteAudit.objects.create(object_type='cms.competitionedition',object_id=str(row.pk),actor_id=str(actor.pk),
        source='cms.editions',action=action[:16],changes=[{'field':key,'before':before.get(key),'after':after.get(key)}
        for key in before.keys() | after.keys() if before.get(key)!=after.get(key)])


@transaction.atomic
def save_edition(actor, data, event_ids=(), edition_id=None):
    authorise(actor)
    competition=Tournament.objects.select_for_update().get(pk=data['tournament_id'])
    row=CompetitionEdition.objects.select_for_update().get(pk=edition_id) if edition_id else CompetitionEdition(tournament_id=str(competition.pk))
    if row.status=='archived':raise EditorialError('Archived editions are historical records. Create a new edition instead.')
    if row.tournament_id!=str(competition.pk):raise EditorialError('An edition cannot be moved to another competition.')
    fields=('key','name','name_ar','stage','stage_ar','starts_on','ends_on')
    before={f:str(getattr(row,f)) for f in fields} if row.pk else {}
    for field in fields:setattr(row,field,data.get(field,''))
    if row.ends_on<row.starts_on:raise EditorialError('Edition end must be on or after its start.')
    if not re.search(r'[\u0600-\u06ff]',row.name_ar):raise EditorialError('Enter the Arabic season/edition name.')
    ids=list(dict.fromkeys(str(v).strip() for v in event_ids if str(v).strip()))
    if len(ids)>5000:raise EditorialError('Assign at most 5000 occurrences per save.')
    from cms.catalog.event_filters import tournament_events_filter_q
    valid=set(Event.objects.filter(pk__in=ids).filter(tournament_events_filter_q([str(competition.pk)])).values_list('pk',flat=True))
    if valid!=set(ids):raise EditorialError('Every event ID must exist and belong to this competition.')
    assigned=EditionEvent.objects.filter(event_id__in=ids)
    if row.pk:assigned=assigned.exclude(edition=row)
    if assigned.exists():raise EditorialError('An occurrence already belongs to another edition. History must not be overwritten.')
    row.actor_id=str(actor.pk);row.full_clean();row.save()
    for event_id in ids:EditionEvent.objects.get_or_create(event_id=event_id,defaults={'edition':row})
    audit(row,actor,'edition_save',before,{**{f:str(getattr(row,f)) for f in fields},'assigned_event_ids':ids})
    transaction.on_commit(bump_public_cache)
    return row


def queue_rollover(edition, previous=None):
    from cms.seo_operations import report_issue
    from cms.content_health import current_copy
    labels=[x for x in (previous.name if previous else '',previous.name_ar if previous else '') if x]
    # Include literal season/year references in every CMS page, section and item.
    # Historical quoted passages are not rewritten or treated as current claims.
    candidates=SitePage.objects.prefetch_related('sections__items')
    count=0
    for page in candidates.iterator(chunk_size=100):
        findings=[]
        for kind, rows in [('page',[page]),('section',list(page.sections.all())),('item',[item for sec in page.sections.all() for item in sec.items.all()])]:
            for row in rows:
                for field in ('title','seo_title','seo_description','heading','subheading','body'):
                    value=getattr(row,field,'')
                    if not isinstance(value,str) or not value:continue
                    plain=current_copy(value)
                    matches=any(label in plain for label in labels) if labels else bool(re.search(r'\b20\d{2}(?:[/–-]\d{2,4})?\b',plain))
                    if matches:findings.append({'object_type':kind,'object_id':str(row.pk),'field':field,'value':value,'proposed':value.replace(previous.name,edition.name) if previous and field in ('title','seo_title','heading','subheading') else None})
        if findings:
            report_issue(f'season_rollover:{edition.pk}',page,{'edition_id':edition.pk,'previous':previous.name if previous else '',
                'upcoming':edition.name,'fields':findings,'instruction':'Review proposed headings, literal copy, dates and facts. Create a draft, then review and publish. URLs are unchanged.'})
            count+=1
    for post in BlogPost.objects.all().iterator(chunk_size=100):
        text=current_copy((post.title or '')+' '+(post.content_html or ''))
        if any(label in text for label in labels) if labels else bool(re.search(r'\b20\d{2}\b',text)):
            report_issue(f'season_blog:{edition.pk}:{post.pk}',None,{'edition_id':edition.pk,'blog_id':str(post.pk),'title':post.title,'instruction':'Review article season/year references and historical quotations.'})
            count+=1
    return count


@transaction.atomic
def activate_edition(edition_id, actor):
    authorise(actor)
    row=CompetitionEdition.objects.get(pk=edition_id)
    Tournament.objects.select_for_update().get(pk=row.tournament_id)
    row=CompetitionEdition.objects.select_for_update().get(pk=edition_id)
    if row.status=='archived':raise EditorialError('An archived season cannot become current again.')
    if row.status=='current':return row,0
    previous=CompetitionEdition.objects.filter(tournament_id=row.tournament_id,status='current').first()
    if previous:
        previous.status='archived';previous.save(update_fields=['status','updated_at'])
        audit(previous,actor,'edition_archive',{'status':'current'},{'status':'archived'})
    row.status='current';row.actor_id=str(actor.pk);row.save(update_fields=['status','actor_id','updated_at'])
    audit(row,actor,'edition_activate',{'status':'draft'},{'status':'current'})
    count=queue_rollover(row,previous)
    transaction.on_commit(bump_public_cache)
    return row,count


@transaction.atomic
def bind_page(page_id, edition_id, actor, reason):
    authorise(actor)
    if not reason.strip():raise EditorialError('Record what you reviewed before switching this page’s edition.')
    page=SitePage.objects.select_for_update().get(pk=page_id)
    edition=CompetitionEdition.objects.get(pk=edition_id)
    if edition.status=='draft':raise EditorialError('Activate the edition before connecting a public page.')
    extra=page.extra or {}
    if extra.get('entity_kind')=='tournament' and str(extra.get('catalog_id') or extra.get('entity_id'))!=edition.tournament_id:
        raise EditorialError('The page and edition must belong to the same competition.')
    old=PageEdition.objects.filter(page=page).first()
    before={'page_id':page.pk,'edition_id':old.edition_id if old else None}
    PageEdition.objects.update_or_create(page=page,defaults={'edition':edition,'reviewed_by':str(actor.pk),'reviewed_at':timezone.now()})
    audit(edition,actor,'edition_bind',before,{'page_id':page.pk,'edition_id':edition.pk,'reason':reason})
    transaction.on_commit(bump_public_cache)


def page_edition(page):
    if not getattr(page,'pk',None):return None
    try:return page.edition_binding.edition
    except PageEdition.DoesNotExist:return None


def edition_payload(edition,locale='en'):
    if not edition:return None
    return {'id':edition.pk,'key':edition.key,'tournament_id':edition.tournament_id,
        'name':edition.name_ar if locale=='ar' else edition.name,
        'stage':edition.stage_ar if locale=='ar' else edition.stage,
        'starts_on':edition.starts_on.isoformat(),'ends_on':edition.ends_on.isoformat(),'status':edition.status}
