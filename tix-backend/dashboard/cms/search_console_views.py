from django.conf import settings
from django.db.models import Q
from django.shortcuts import render, redirect
from django.contrib import messages
from django import forms
from dashboard.cms.forms import _style
from django.views.decorators.http import require_http_methods
from cms.models import SearchConsoleSnapshot, SitePage
from cms.search_console import configured, queue_refresh, SearchConsoleError
from dashboard.auth import admin_required
from dashboard.query import paginate,querystring
from dashboard.views import _base_context

class RefreshForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)

    page = forms.ModelChoiceField(queryset=SitePage.objects.none())
    locale = forms.ChoiceField(choices=[('en','English'),('ar','Arabic')])

@admin_required
@require_http_methods(['GET','POST'])
def search_console(request):
    search=request.GET.get('q','').strip()
    locale=request.GET.get('locale','')
    choices=SitePage.objects.filter(is_published=True)
    if search:choices=choices.filter(Q(title__icontains=search)|Q(slug__icontains=search))
    form=RefreshForm(request.POST or None)
    posted_id=request.POST.get('page','')
    form.fields['page'].queryset=(choices.order_by('title')[:50] if request.method=='GET' else
        SitePage.objects.filter(is_published=True,pk=int(posted_id)) if posted_id.isascii() and posted_id.isdigit() and len(posted_id)<=18 else SitePage.objects.none())
    if request.method=='POST' and form.is_valid():
        try:
            queue_refresh(form.cleaned_data['page'],form.cleaned_data['locale'],request.dashboard_user)
            messages.success(request,'Report refresh queued for the editorial worker.')
            return redirect('dashboard:search-console')
        except SearchConsoleError as exc:form.add_error(None,str(exc))
    rows=SearchConsoleSnapshot.objects.select_related('page').order_by('-performance_checked_at','pk')
    if search:rows=rows.filter(Q(page__title__icontains=search)|Q(url__icontains=search))
    if locale in ('en','ar'):rows=rows.filter(locale=locale)
    page_obj=paginate(request,rows,25)
    return render(request,'dashboard/cms/search_console.html',_base_context(request,
        title='Search Console',active='search-console',workspace=True,
        refresh_form=form,configured=configured(),property_name=getattr(settings,'GSC_PROPERTY',''),
        page_obj=page_obj,rows=page_obj,querystring=querystring(request),search=search,locale=locale))
