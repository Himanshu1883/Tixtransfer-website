"""Read-only admin timeline over existing audit journals; no copied audit data."""
from datetime import datetime, time, timedelta
import json

from django import forms
from django.db.models import CharField, F, Func, Q, Value
from django.db.models.functions import Cast
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from api.models import User, SellerApplicationReview
from checkout.models import BookingEvent
from cms.models import CMSWriteAudit, SEOChange, SitePage
from dashboard.auth import admin_only_required
from dashboard.query import paginate, querystring
from dashboard.views import _base_context
from notifications.models import EmailAction, EmailTemplateVersion
from notifications.registry import label as email_label

KINDS = {'content': ('CMS & catalogue', CMSWriteAudit), 'seo': ('SEO & publishing', SEOChange),
         'seller': ('Seller reviews', SellerApplicationReview), 'order': ('Order history', BookingEvent),
         'email': ('Email actions', EmailAction), 'template': ('Email templates', EmailTemplateVersion)}
COLUMNS = ('log_pk', 'log_kind', 'created_at', 'actor_key', 'target', 'target_id', 'operation', 'origin')


class AuditFilters(forms.Form):
    q = forms.CharField(required=False, max_length=200, label='Search', widget=forms.TextInput(attrs={'placeholder':'Name, email, record ID or source'}))
    kind = forms.ChoiceField(required=False, choices=[('', 'All records'), *[(key, value[0]) for key, value in KINDS.items()]], label='Record type')
    actor = forms.CharField(required=False, max_length=100, label='User ID', widget=forms.TextInput(attrs={'placeholder':'User ID or system'}))
    action = forms.CharField(required=False, max_length=100, label='Action', widget=forms.TextInput(attrs={'placeholder':'create, update, delete, publish…'}))
    start = forms.DateField(required=False, label='From', widget=forms.DateInput(attrs={'type':'date'}))
    end = forms.DateField(required=False, label='To', widget=forms.DateInput(attrs={'type':'date'}))

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for field in self.fields.values(): field.widget.attrs['class']='input'

    def clean(self):
        data=super().clean()
        if data.get('end') and data['end'].year == 9999:
            self.add_error('end', 'Choose an end date before the year 9999.')
        if data.get('start') and data.get('end') and data['start']>data['end']:
            self.add_error('end','Choose an end date on or after the start date.')
        return data


class AuditText(Func):
    """Use one charset/collation for all MySQL UNION text expressions."""
    arity = 1
    output_field = CharField()
    template = '%(expressions)s'

    def as_mysql(self, compiler, connection, **extra_context):
        # COLLATE alone fails when a legacy column uses a different charset.
        return self.as_sql(
            compiler, connection,
            template='CONVERT(%(expressions)s USING utf8mb4) COLLATE utf8mb4_unicode_ci',
            **extra_context,
        )


def text(value): return Value(value,output_field=CharField())
def as_text(field): return Cast(field,output_field=CharField())


def audit_queries(filters):
    bases={
        'content': CMSWriteAudit.objects.annotate(actor_key=F('actor_id'),target=F('object_type'),target_id=F('object_id'),operation=F('action'),origin=F('source')),
        'seo': SEOChange.objects.annotate(actor_key=F('actor_id'),target=text('CMS page'),target_id=as_text('page_id'),operation=F('source'),origin=text('SEO & publishing')),
        'seller': SellerApplicationReview.objects.annotate(actor_key=F('actor_id'),target=text('Seller application'),target_id=as_text('application_id'),operation=F('status'),origin=text('Seller review')),
        # Order journals do not record an actor. Never substitute the booking customer.
        'order': BookingEvent.objects.annotate(actor_key=text(''),target=text('Order'),target_id=as_text('booking_id'),operation=F('kind'),origin=text('Order history')),
        'email': EmailAction.objects.annotate(actor_key=F('actor_id'),target=text('Email'),target_id=as_text('message_id'),operation=F('action'),origin=text('Emails')),
        'template': EmailTemplateVersion.objects.annotate(actor_key=F('actor_id'),target=text('Email template'),target_id=F('key'),operation=text('save'),origin=text('Email templates')),
    }
    query=filters.get('q')
    actors=User.objects.filter(Q(name__icontains=query)|Q(first_name__icontains=query)|Q(last_name__icontains=query)|Q(email__icontains=query)).annotate(key=AuditText(as_text('pk'))).values('key') if query else None
    output=[]
    for kind, qs in bases.items():
        if filters.get('kind') and filters['kind']!=kind: continue
        qs=qs.annotate(log_pk=F('pk'),log_kind=text(kind)).order_by()
        qs=qs.annotate(**{
            column: AuditText(F(column))
            for column in ('log_kind', 'actor_key', 'target', 'target_id', 'operation', 'origin')
        })
        if query:
            match=Q(actor_key__in=actors)|Q(actor_key__icontains=query)|Q(target__icontains=query)|Q(target_id__icontains=query)|Q(operation__icontains=query)|Q(origin__icontains=query)
            if kind in ('seller','email'): match|=Q(actor_email__icontains=query)
            if kind=='template': match|=Q(created_by__icontains=query)
            if kind=='order': match|=Q(booking__booking_no__icontains=query)
            qs=qs.filter(match)
        if filters.get('actor'): qs=qs.filter(actor_key=filters['actor'])
        if filters.get('action'): qs=qs.filter(operation__icontains=filters['action'])
        for name, lookup, offset in [('start','gte',0),('end','lt',1)]:
            if filters.get(name):
                boundary=timezone.make_aware(datetime.combine(filters[name]+timedelta(days=offset),time.min))
                qs=qs.filter(**{'created_at__'+lookup:boundary})
        output.append(qs.values(*COLUMNS))
    return output


def actor_info(actor_id, users, historical_email=''):
    user=users.get(str(actor_id))
    if user:
        return {'name': user.name or ' '.join(filter(None,[user.first_name,user.last_name])) or user.email,
                'email':user.email,'role':user.get_role_display(),'id':str(actor_id)}
    if actor_id=='system': return {'name':'System / background task','email':'','role':'','id':actor_id}
    return {'name': historical_email or (f'Unavailable user · {actor_id}' if actor_id else 'User not recorded'),
            'email':'','role':'','id':actor_id}


def users_by_id(ids):
    valid={int(value) for value in ids if str(value).isascii() and str(value).isdigit() and len(str(value))<19}
    return {str(user.pk):user for user in User.objects.filter(pk__in=valid)}


@never_cache
@admin_only_required
@require_GET
def audit_logs(request):
    form=AuditFilters(request.GET)
    rows=[]; page_obj=None
    if form.is_valid():
        queries=audit_queries(form.cleaned_data)
        combined=queries[0].union(*queries[1:],all=True) if len(queries)>1 else queries[0]
        page_obj=paginate(request,combined.order_by('-created_at','-log_kind','-log_pk'),25)
        rows=list(page_obj.object_list)
        users=users_by_id([row['actor_key'] for row in rows])
        for row in rows:
            row['actor']=actor_info(row['actor_key'],users)
            row['category']=KINDS[row['log_kind']][0]
            row['url']=reverse('dashboard:audit-log-detail',args=[row['log_kind'],row['log_pk']])
    return render(request,'dashboard/audit/list.html',_base_context(request,
        title='Audit logs',active='audit-logs',form=form,entries=rows,page_obj=page_obj,
        result_count=page_obj.paginator.count if page_obj else 0,querystring=querystring(request),
        page_numbers=page_obj.paginator.get_elided_page_range(page_obj.number,on_each_side=2,on_ends=1) if page_obj else [],
        timezone_name=timezone.get_current_timezone_name()))


SENSITIVE=('password','secret','token','api_key','apikey','authorization','cookie','card_number','cvv','cvc')
def redact(value):
    if isinstance(value,dict): return {key:'[redacted]' if any(word in str(key).lower() for word in SENSITIVE) else redact(child) for key,child in value.items()}
    if isinstance(value,list): return [redact(child) for child in value]
    return value


def display_changes(changes):
    result=[]
    for change in changes if isinstance(changes,list) else []:
        if not isinstance(change,dict): continue
        field=str(change.get('field','Change'))
        def display(value):
            if any(word in field.lower() for word in SENSITIVE): return '[redacted]'
            value=redact(value)
            return json.dumps(value,ensure_ascii=False,indent=2) if not isinstance(value,str) else value
        result.append({'field':field,'before':display(change.get('before')),'after':display(change.get('after'))})
    return result


@never_cache
@admin_only_required
@require_GET
def audit_log_detail(request,kind,pk):
    if kind not in KINDS: raise Http404
    entry=get_object_or_404(KINDS[kind][1],pk=pk)
    actor_id=getattr(entry,'actor_id','')
    actor=actor_info(actor_id,users_by_id([actor_id]),getattr(entry,'actor_email',''))
    destination=''; note=''; before_revision=''; after_revision=''
    if kind=='content':
        target=f'{entry.object_type} · {entry.object_id}'; action=entry.action; source=entry.source; changes=entry.changes
    elif kind=='seo':
        page=SitePage.objects.filter(pk=entry.page_id).only('title').first()
        target=f'{page.title if page else "Deleted CMS page"} · {entry.page_id}'
        action=entry.source; source='SEO & publishing';changes=entry.changes
        before_revision=entry.before_revision;after_revision=entry.after_revision
        if page: destination=reverse('dashboard:editorial-workspace')+f'?page_id={page.pk}'
    elif kind=='seller':
        target=f'Seller application · {entry.application_id}';action=entry.status;source='Seller review'
        changes=[{'field':'Status','before':entry.previous_status,'after':entry.status}];note=entry.note
        destination=reverse('dashboard:seller-application-detail',args=[entry.application_id])
    elif kind=='email':
        target=f'Email · {entry.message.type_name} · #{entry.message_id}';action=entry.get_action_display();source='Emails'
        changes=[];note=entry.note;destination=reverse('dashboard:email-detail',args=[entry.message_id])
    elif kind=='template':
        actor=actor_info(entry.actor_id,users_by_id([entry.actor_id]),entry.created_by)
        target=f'Email template · {email_label(entry.key)} · v{entry.version}'
        action='Reset to built-in' if entry.is_reset else 'Saved';source='Email templates';changes=[];note=entry.note
        destination=reverse('dashboard:email-template',args=[entry.key])
    else:
        target=f'Order · {entry.booking.booking_no}';action=entry.kind;source='Order history';changes=[];note=entry.message
        destination=reverse('dashboard:order-detail',args=[entry.booking_id])
    return render(request,'dashboard/audit/detail.html',_base_context(request,title='Audit record',active='audit-logs',
        entry=entry,category=KINDS[kind][0],actor=actor,target=target,action=action,source=source,
        changes=display_changes(changes),note=note,destination=destination,before_revision=before_revision,
        after_revision=after_revision,timezone_name=timezone.get_current_timezone_name()))
