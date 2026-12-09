"""Atomic permanent redirects for explicit CMS slug changes."""
from django.db import transaction
from django.core.exceptions import ValidationError
from cms.models import SEORouteRule, SEOChange, SitePage
from cms.routing import route_path
from cms.public_cache import bump_public_cache


def record_slug_redirects(page, old_path, new_path):
    if not old_path or not new_path or old_path==new_path or not page.is_published:
        return
    old_path=route_path(old_path);new_path=route_path(new_path)
    # Share the routing editor's lock so rename and manually edited rules serialize.
    SitePage.objects.select_for_update().order_by('pk').first()
    rules=list(SEORouteRule.objects.select_for_update().all())
    old_paths={prefix+old_path:prefix+new_path for prefix in ('','/en','/ar')}
    new_paths=set(old_paths.values())
    before={row.source_path:{'destination':row.destination_path,'status':row.status_code,'enabled':row.enabled} for row in rules}
    # Renaming back to a former slug may legitimately reclaim our old redirect.
    # Do not silently overwrite a manual removal or another destination.
    for row in rules:
        if row.enabled and row.source_path in new_paths:
            if row.status_code not in (301,302,307,308) or row.destination_path not in old_paths:
                raise ValidationError('The new URL already has a routing rule. Review that rule before renaming this page.')
            row.enabled=False;row.save(update_fields=['enabled','updated_at'])
    from cms.write_audit import request_context
    request=request_context.get()
    actor=getattr(request,'dashboard_user',None) if request else None
    actor_id=str(actor.pk) if actor else 'system'
    changes=[]
    for row in rules:
        if row.enabled and row.destination_path in old_paths and row.source_path not in new_paths:
            row.destination_path=old_paths[row.destination_path];row.status_code=301;row.actor_id=actor_id
            row.save(update_fields=['destination_path','status_code','actor_id','updated_at'])
            changes.append({'field':row.source_path,'before':before[row.source_path],'after':{'destination':row.destination_path,'status':301,'enabled':True}})
        elif row.source_path in new_paths and before[row.source_path]['enabled'] and not row.enabled:
            changes.append({'field':row.source_path,'before':before[row.source_path],'after':{'enabled':False}})
    for source,destination in old_paths.items():
        SEORouteRule.objects.update_or_create(source_path=source,defaults={'destination_path':destination,'status_code':301,
            'reason':f'CMS page {page.pk} slug changed: {old_path} → {new_path}', 'actor_id':actor_id,'enabled':True})
        changes.append({'field':source,'before':before.get(source),'after':{'destination':destination,'status':301,'enabled':True}})
    SEOChange.objects.create(page_id=page.pk,actor_id=actor_id,source='slug-redirect',before_revision='',after_revision='',changes=changes)
    transaction.on_commit(bump_public_cache)
