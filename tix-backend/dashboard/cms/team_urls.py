from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import render, redirect
from cms.models import SitePage
from cms.pages.team_url_suffix import update_team_url_suffix
from dashboard.views import admin_required, _base_context

class TeamUrlSuffixForm(forms.Form):
    scope = forms.ChoiceField(choices=[('selected','Selected teams'),('all','All team CMS pages')])
    teams = forms.ModelMultipleChoiceField(queryset=SitePage.objects.none(), required=False, widget=forms.SelectMultiple(attrs={'size':12}))
    action = forms.ChoiceField(choices=[('add','Add suffix'),('remove','Remove suffix')])
    suffix = forms.CharField(initial='-tickets', help_text='For example: -tickets. Adding twice does not duplicate it. Removing affects only the end of the URL.')

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['teams'].queryset = SitePage.objects.filter(page_type='entity_detail',extra__entity_kind='team').order_by('title')
        from dashboard.cms.forms import _style
        _style(self)

    def clean(self):
        data=super().clean()
        if data.get('scope') == 'selected' and not data.get('teams'):
            raise forms.ValidationError('Choose at least one team.')
        return data

@admin_required
def team_url_suffix_editor(request):
    initial={'teams':[request.GET['page']]} if request.GET.get('page','').isdigit() else {}
    form=TeamUrlSuffixForm(request.POST if request.method=='POST' else None,initial=initial)
    if request.method=='POST' and form.is_valid():
        pages=form.fields['teams'].queryset if form.cleaned_data['scope']=='all' else form.cleaned_data['teams']
        try:
            count=update_team_url_suffix(pages,form.cleaned_data['suffix'],form.cleaned_data['action'])
        except ValidationError as error:
            form.add_error(None,error)
        else:
            messages.success(request,f'Updated {count} team URLs. Previous URLs remain accessible.')
            return redirect('dashboard:team-pages')
    return render(request,'dashboard/form.html',_base_context(request,form=form,title='Team URL suffixes',active='team-pages',cancel_url='/admin/team-pages/'))
