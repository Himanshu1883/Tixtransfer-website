"""ORM save/delete journal for public content only. No customer/payment models."""
from contextvars import ContextVar
import json
import sys
from django.db import transaction

request_context=ContextVar('cms_audit_request',default=None)
service_context=ContextVar('cms_audit_service',default=None)

from contextlib import contextmanager

@contextmanager
def audit_actor(actor, source):
    token=service_context.set((str(actor.pk), source))
    try:
        yield
    finally:
        service_context.reset(token)

class AuditContextMiddleware:
    def __init__(self,get_response):self.get_response=get_response
    def __call__(self,request):
        token=request_context.set(request)
        try:return self.get_response(request)
        finally:request_context.reset(token)


def snapshot(instance, fields=None):
    values={f.attname:getattr(instance,f.attname) for f in instance._meta.concrete_fields
            if f.name not in ('updated_at','synced_at','created_at')
            and (fields is None or f.name in fields or f.attname in fields)}
    return json.loads(json.dumps(values,default=str,ensure_ascii=False))


def before_save(sender,instance,raw=False,**kwargs):
    if raw:return
    fields = kwargs.get('update_fields')
    previous_query = sender.objects.filter(pk=instance.pk)
    if fields:
        previous_query = previous_query.only(*fields)
    previous = previous_query.first() if instance.pk else None
    instance._cms_audit_before = snapshot(previous, fields) if previous else {}


def write(sender,instance,deleted=False,raw=False,**kwargs):
    if raw:return
    old=snapshot(instance) if deleted else getattr(instance,'_cms_audit_before',{})
    new={} if deleted else snapshot(instance, kwargs.get('update_fields'))
    changes=[{'field':key,'before':old.get(key),'after':new.get(key)} for key in sorted(old.keys()|new.keys()) if old.get(key)!=new.get(key)]
    if not changes:return
    from cms.content_dates import record_content_change
    record_content_change(instance,changes,bool(old))
    request=request_context.get()
    actor=getattr(request,'dashboard_user',None) if request else None
    source=(getattr(getattr(request,'resolver_match',None),'view_name','http') or 'http') if request else 'service:'+ (sys.argv[1] if len(sys.argv)>1 else 'python')
    actor_id=str(actor.pk) if actor else 'system'
    if service_context.get():
        actor_id, source = service_context.get()
    object_id=str(instance.pk);object_type=sender._meta.label_lower
    def persist():
        from cms.models import CMSWriteAudit, PageLocaleRelease
        CMSWriteAudit.objects.create(object_type=object_type,object_id=object_id,actor_id=actor_id,
            source=source[:160],action='delete' if deleted else 'update' if old else 'create',changes=changes)
        from cms.content_dates import substantive_changes
        if not substantive_changes(changes):
            return
        if object_type=='cms.sitepage':PageLocaleRelease.objects.filter(page_id=instance.pk).update(status='stale')
        elif hasattr(instance,'page_id'):PageLocaleRelease.objects.filter(page_id=instance.page_id).update(status='stale')
        elif object_type=='cms.sectionitem':
            PageLocaleRelease.objects.filter(page__sections__pk=instance.section_id).update(status='stale')
    transaction.on_commit(persist)


def deleted(sender,instance,**kwargs):write(sender,instance,deleted=True,**kwargs)


def install():
    from django.db.models.signals import pre_save,post_save,post_delete
    from cms.models import SitePage,PageSection,SectionItem,NavMenu,NavItem,BlogPost,LocaleString,LiveContentModule,EventLifecycle,CmsMediaAsset,EditorialContributor,TrustContentBlock,UrlRedirect
    from api.models import Event,Venue,Performer,Tournament,Category,City,Country
    for model in (UrlRedirect,EditorialContributor,TrustContentBlock,CmsMediaAsset,SitePage,PageSection,SectionItem,NavMenu,NavItem,BlogPost,LocaleString,LiveContentModule,EventLifecycle,
                  Event,Venue,Performer,Tournament,Category,City,Country):
        name=model._meta.label_lower
        pre_save.connect(before_save,sender=model,weak=False,dispatch_uid='cms.audit.before.'+name)
        post_save.connect(write,sender=model,weak=False,dispatch_uid='cms.audit.after.'+name)
        post_delete.connect(deleted,sender=model,weak=False,dispatch_uid='cms.audit.delete.'+name)
