from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Q, F, Value, Case, When, CharField, IntegerField, DateTimeField, DurationField, ExpressionWrapper
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils.dateparse import parse_datetime
from api.models import Event, Tournament, Category
from cms.models import EventLifecycle, CompetitionEdition, EditionEvent, PageEdition, CMSWriteAudit, SEOIssue, SitePage
from cms.editorial import authorise, EditorialError
from cms.event_lifecycle import set_lifecycle, public_state, revision, state_for, review_ending
from cms.editions import save_edition, activate_edition, bind_page
from dashboard.auth import admin_required
from dashboard.query import paginate, querystring, integer_filter_value
from dashboard.views import _base_context

class LifecycleForm(forms.Form):
    status = forms.ChoiceField(choices=EventLifecycle._meta.get_field('status').choices)
    start = forms.CharField(required=False, label='New confirmed start (rescheduling only)', widget=forms.DateTimeInput(attrs={'type':'datetime-local'}))
    end = forms.CharField(required=False, label='Confirmed end (optional)', widget=forms.DateTimeInput(attrs={'type':'datetime-local'}))
    timezone = forms.CharField(initial='UTC', label='Timezone (for example Europe/London)')
    grace_minutes = forms.IntegerField(min_value=0,max_value=1440,initial=240,label='End fallback: minutes after start')
    notice = forms.CharField(required=False,max_length=500,label='Public notice · English',widget=forms.Textarea(attrs={'rows':2}))
    notice_ar = forms.CharField(required=False,max_length=500,label='Public notice · Arabic',widget=forms.Textarea(attrs={'rows':2,'dir':'rtl','lang':'ar'}))
    reason = forms.CharField(max_length=500,label='Internal reason',widget=forms.Textarea(attrs={'rows':2}))
    expected_revision = forms.CharField(widget=forms.HiddenInput)
    def clean(self):
        data=super().clean()
        try:zone=ZoneInfo(data.get('timezone',''))
        except (ZoneInfoNotFoundError,ValueError):self.add_error('timezone','Enter a valid IANA timezone.');return data
        for key in ('start','end'):
            value=data.get(key)
            if not value:data[key]=None;continue
            try:parsed=parse_datetime(value)
            except ValueError:parsed=None
            if not parsed:self.add_error(key,'Enter a valid date and time.');continue
            if parsed.tzinfo is None:
                # Ambiguous/nonexistent daylight-saving times need an explicit offset.
                a=parsed.replace(tzinfo=zone,fold=0);b=parsed.replace(tzinfo=zone,fold=1)
                if a.utcoffset()!=b.utcoffset():self.add_error(key,'This local time crosses a daylight-saving change. Enter an ISO time with an explicit offset.');continue
                parsed=a
            data[key]=parsed
        return data

class EndingForm(forms.Form):
    decision=forms.ChoiceField(choices=EventLifecycle._meta.get_field('ending').choices[1:])
    destination=forms.CharField(required=False,label='Equivalent destination path (redirect only)')
    equivalent=forms.BooleanField(required=False,label='I checked that the destination is genuinely equivalent')
    reason=forms.CharField(max_length=500,widget=forms.Textarea(attrs={'rows':2}))

class EditionForm(forms.ModelForm):
    event_ids=forms.CharField(required=False,widget=forms.Textarea(attrs={'rows':3}),label='Catalogue event IDs (one per line; adds occurrences without removing history)')
    class Meta:
        model=CompetitionEdition
        fields=['tournament_id','key','name','name_ar','stage','stage_ar','starts_on','ends_on']
        widgets={'starts_on':forms.DateInput(attrs={'type':'date'}),'ends_on':forms.DateInput(attrs={'type':'date'}),'name_ar':forms.TextInput(attrs={'dir':'rtl','lang':'ar'}),'stage_ar':forms.TextInput(attrs={'dir':'rtl','lang':'ar'})}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['tournament_id']=forms.ChoiceField(label='Competition',choices=list(Tournament.objects.order_by('tournament_name').values_list('pk','tournament_name')))

@admin_required
def lifecycle_workspace(request):
    authorise(request.dashboard_user)
    selected=request.GET.get('event_id','')
    event=get_object_or_404(Event.objects.select_related('seo_lifecycle'),pk=selected) if selected else None
    state=state_for(event) if event else None
    initial={'status':state.status if state else 'scheduled','timezone':'UTC','grace_minutes':state.grace_minutes if state else 240,
             'notice':state.notice if state else '', 'notice_ar':state.notice_ar if state else '', 'expected_revision':revision(event) if event else ''}
    form=LifecycleForm(request.POST if request.method=='POST' and request.POST.get('action')=='save' else None,initial=initial)
    ending=EndingForm(request.POST if request.method=='POST' and request.POST.get('action')=='ending' else None)
    if request.method=='POST' and event:
        active=ending if request.POST.get('action')=='ending' else form
        if active.is_valid():
            try:
                if active is ending:review_ending(event.pk,request.dashboard_user,**active.cleaned_data)
                else:
                    data=dict(form.cleaned_data);data.pop('timezone',None)
                    set_lifecycle(event.pk,request.dashboard_user,**data)
            except (EditorialError,ValidationError) as exc:active.add_error(None,str(exc))
            else:
                messages.success(request,'Event lifecycle saved. Public offers and dates use the reviewed state. Existing orders are retained.')
                return redirect(request.get_full_path())
    q=request.GET.get('q','').strip()
    now = timezone.now()
    rows = Event.objects.select_related('seo_lifecycle', 'category__parent').annotate(
        reviewed_start=Coalesce('seo_lifecycle__start', 'match_date'),
        reviewed_status=Coalesce('seo_lifecycle__status', Value('scheduled')),
        reviewed_grace=ExpressionWrapper(Coalesce('seo_lifecycle__grace_minutes', Value(240), output_field=IntegerField()) * Value(60_000_000), output_field=DurationField()),
    ).annotate(reviewed_cutoff=Coalesce('seo_lifecycle__end',
        ExpressionWrapper(F('reviewed_start') + F('reviewed_grace'), output_field=DateTimeField()))
    ).annotate(display_status=Case(
        When(reviewed_status__in=['cancelled', 'postponed', 'ended'], then=F('reviewed_status')),
        When(reviewed_cutoff__lte=now, then=Value('ended')),
        default=F('reviewed_status'), output_field=CharField()))
    if q: rows=rows.filter(Q(match_name__icontains=q)|Q(pk=q))
    state_filter = request.GET.get('state', '')
    if state_filter in dict(EventLifecycle._meta.get_field('status').choices):
        rows = rows.filter(display_status=state_filter)
    period = request.GET.get('period', '')
    if period == 'upcoming': rows = rows.filter(reviewed_start__gte=now)
    elif period == 'past': rows = rows.filter(reviewed_start__lt=now)
    elif period == 'undated': rows = rows.filter(reviewed_start__isnull=True)
    categories = list(Category.objects.select_related('parent').order_by('name', 'pk'))
    category_id = integer_filter_value(request, 'category')
    if request.GET.get('category'):
        if category_id and any(row.pk == category_id for row in categories):
            selected_ids = {category_id}
            while True:
                children = {row.pk for row in categories if row.parent_id in selected_ids} - selected_ids
                if not children: break
                selected_ids.update(children)
            rows = rows.filter(category_id__in=selected_ids)
        else: rows = rows.none()
    page=paginate(request,rows.order_by('reviewed_start','pk'),25)
    context_query = querystring(request, exclude=('page', 'event_id'))
    entries=[{'event':row,'state':public_state(row, now=now),'url':reverse('dashboard:event-lifecycle')+'?'+
              (context_query+'&' if context_query else '')+'event_id='+str(row.pk)} for row in page.object_list]
    return render(request,'dashboard/cms/lifecycle.html',_base_context(request,active='event-lifecycle',event=event,
        event_state=public_state(event) if event else None,form=form,ending_form=ending,entries=entries,q=q,page_obj=page,
        result_count=page.paginator.count,querystring=querystring(request),page_numbers=page.paginator.get_elided_page_range(page.number),
        history=CMSWriteAudit.objects.filter(object_type='api.event.lifecycle',object_id=selected)[:30] if event else [],
        states=EventLifecycle._meta.get_field('status').choices, categories=categories, selected_category=category_id, period=period))

@admin_required
def editions_workspace(request):
    authorise(request.dashboard_user)
    identifier=request.GET.get('edition_id','')
    edition=get_object_or_404(CompetitionEdition,pk=identifier) if identifier.isdigit() else None
    form=EditionForm(request.POST if request.method=='POST' and request.POST.get('action')=='save' else None,instance=edition)
    if request.method=='POST':
        try:
            action=request.POST.get('action')
            if action=='save':
                if not form.is_valid():raise EditorialError('Correct the highlighted edition fields.')
                row=save_edition(request.dashboard_user,form.cleaned_data,form.cleaned_data['event_ids'].split(),edition.pk if edition else None)
                return redirect(reverse('dashboard:competition-editions')+'?edition_id='+str(row.pk))
            if edition is None:raise EditorialError('Select an edition first.')
            if action=='activate':
                _,count=activate_edition(edition.pk,request.dashboard_user)
                messages.success(request,f'Edition activated; {count} pages/articles queued for review. Titles and page edition bindings remain unchanged.')
            elif action=='bind':
                bind_page(request.POST.get('page_id'),edition.pk,request.dashboard_user,request.POST.get('reason',''))
                messages.success(request,'Page edition switched after review. Review title/body drafts separately before publishing.')
            elif action=='draft':
                from cms.season_rollover import prepare_season_draft
                draft=prepare_season_draft(request.POST.get('page_id'),request.dashboard_user,request.POST.get('previous',''),edition.name)
                return redirect(reverse('dashboard:editorial-workspace')+'?page_id='+str(draft.page_id))
            else:raise EditorialError('Choose a supported action.')
            return redirect(request.get_full_path())
        except (EditorialError,ValidationError,ValueError,SitePage.DoesNotExist,Tournament.DoesNotExist) as exc:form.add_error(None,str(exc))
    issues=SEOIssue.objects.filter(Q(kind__startswith='season_rollover:')|Q(kind__startswith='season_blog:')).exclude(state='resolved')
    if edition:issues=issues.filter(Q(kind=f'season_rollover:{edition.pk}')|Q(kind__startswith=f'season_blog:{edition.pk}:'))
    issue_page=paginate(request,issues.select_related('page').order_by('-updated_at'),25)
    return render(request,'dashboard/cms/editions.html',_base_context(request,active='competition-editions',form=form,edition=edition,
        editions=CompetitionEdition.objects.all(),memberships=EditionEvent.objects.filter(edition=edition) if edition else [],
        bindings=PageEdition.objects.filter(edition=edition).select_related('page') if edition else [],issues=issue_page,
        page_obj=issue_page,result_count=issue_page.paginator.count,querystring=querystring(request),page_numbers=issue_page.paginator.get_elided_page_range(issue_page.number)))
