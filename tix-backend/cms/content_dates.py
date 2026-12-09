"""Dates derived from substantive content changes, never a scrape/save/build timestamp."""
from django.utils import timezone
from cms.models import EditorialContentState

FIELDS={'title','heading','subheading','body','content_html','excerpt','seo_title','seo_description',
        'href','cta_href','cta_label','image_url','background_image_url','seo_image_url','is_visible','is_published'}

def record_content_change(instance, changes, existed):
    kind=instance._meta.label_lower
    changed={c['field'] for c in substantive_changes(changes)}
    if kind.startswith('api.'):
        if existed and changed - {'synced_at', 'inventory_checked_at'}:
            now = timezone.now()
            EditorialContentState.objects.update_or_create(object_type=kind, object_id=str(instance.pk), defaults={'modified_at': now, 'discovery_modified_at': now})
        return
    if kind not in ('cms.sitepage','cms.pagesection','cms.sectionitem','cms.blogpost','cms.livecontentmodule'):return
    if not changed.intersection(FIELDS|{'event_ids','entity_kind','entity_id','extra'}):return
    now=timezone.now()
    def touch(kind,pk,discovery_only=False):
        values={'discovery_modified_at':now}
        if not discovery_only:values['modified_at']=now
        EditorialContentState.objects.update_or_create(object_type=kind,object_id=str(pk),defaults=values)
    if kind=='cms.blogpost':
        if existed:touch(kind,instance.pk)
        return
    if kind=='cms.sitepage':
        if existed:touch(kind,instance.pk)
        return
    page_id=getattr(instance,'page_id',None)
    if kind=='cms.sectionitem':page_id=instance.section.page_id
    if page_id:
        touch('cms.sitepage',page_id)
        if kind=='cms.livecontentmodule' and changed.intersection({'event_ids','entity_kind','entity_id'}):
            blog_id=(instance.page.extra or {}).get('blog_id')
            if blog_id:touch('cms.blogpost',blog_id,True)


def content_date(kind,identifier,discovery=False):
    state=EditorialContentState.objects.filter(object_type=kind,object_id=str(identifier)).first()
    if not state:return None
    return state.discovery_modified_at if discovery else state.modified_at


# These controls change discovery, not reader-facing copy or its editorial date.
SEO_CONTROLS = {'index', 'follow', 'noimageindex', 'nosnippet', 'max_snippet',
                'max_image_preview', 'max_video_preview', 'include_in_sitemap',
                'schema_enabled', 'twitter_card', 'google_verification', 'bing_verification',
                'oai_search_bot', 'gpt_bot', 'google_extended'}


def substantive_changes(changes):
    from copy import deepcopy
    result = []
    for change in changes:
        if change['field'] == 'search_index_approved':
            continue
        if change['field'] == 'extra':
            def without_controls(value):
                value = deepcopy(value) if isinstance(value, dict) else {}
                if isinstance(value.get('seo'), dict):
                    value['seo'] = {k: v for k, v in value['seo'].items() if k not in SEO_CONTROLS}
                    if not value['seo']:
                        value.pop('seo')
                return value
            if without_controls(change.get('before')) == without_controls(change.get('after', change.get('value'))):
                continue
        result.append(change)
    return result


def entity_inventory_dates():
    """One bounded aggregation for event, club and tournament discovery timestamps."""
    from cms.public_cache import _request_memo
    memo = _request_memo.get()
    if memo is not None and 'entity_inventory_dates' in memo:
        return memo['entity_inventory_dates']
    from api.models import Event
    dates = dict(EditorialContentState.objects.filter(object_type='api.event_inventory').values_list('object_id', 'modified_at'))
    result = {}
    for row in Event.objects.filter(pk__in=dates).values('event_id', 'performer_a_id', 'performer_b_id', 'team_id_a', 'team_id_b', 'tournament_id', 'tournament_id_external'):
        stamp = dates.get(row['event_id'])
        if not stamp:
            continue
        keys = [('event',row['event_id'])] + [('team',row[k]) for k in ('performer_a_id','performer_b_id','team_id_a','team_id_b')] + [('tournament',row[k]) for k in ('tournament_id','tournament_id_external')]
        for kind, identity in keys:
            if identity:
                key = (kind, str(identity))
                result[key] = max(result.get(key, stamp), stamp)
    if memo is not None:
        memo['entity_inventory_dates'] = result
    return result


def page_inventory_date(page, dates=None):
    extra = page.extra or {}
    kind = extra.get('entity_kind')
    identity = str(extra.get('catalog_id') or extra.get('entity_id') or extra.get('event_id') or '')
    if kind not in ('team', 'tournament', 'event'):
        return None
    if dates is not None:
        return dates.get((kind, identity))
    from api.models import Event
    from django.db.models import Q, Max
    from cms.derived_cache import cached_event_projection

    def build():
        if kind == 'event':
            ids = [identity] if Event.objects.filter(pk=identity).exists() else []
        elif kind == 'team':
            ids = list(Event.objects.filter(Q(performer_a_id=identity) | Q(performer_b_id=identity) |
                Q(team_id_a=identity) | Q(team_id_b=identity)).values_list('pk', flat=True))
        else:
            ids = list(Event.objects.filter(Q(tournament_id=identity) |
                Q(tournament_id_external=identity)).values_list('pk', flat=True))
        value = EditorialContentState.objects.filter(object_type='api.event_inventory',
            object_id__in=ids).aggregate(value=Max('modified_at'))['value']
        return value, ids

    return cached_event_projection('inventory-date', [kind, identity], build)
