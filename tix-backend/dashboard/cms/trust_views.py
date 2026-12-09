from django import forms
from django.contrib import messages
from django.shortcuts import render, redirect, get_object_or_404
from cms.editorial import authorise, EditorialError
from cms.models import EditorialContributor, TrustContentBlock, SitePage
from cms.trust_content import approve_block, draft_fingerprint
from dashboard.auth import admin_required
from dashboard.views import _base_context


class ContributorForm(forms.ModelForm):
    class Meta:
        model = EditorialContributor
        fields = ('name', 'profile_url', 'bio_en', 'bio_ar', 'is_active')
        labels = {'bio_en': 'Biography · English', 'bio_ar': 'Biography · Arabic', 'is_active': 'Show on referenced pages'}
        widgets = {'bio_en': forms.Textarea(attrs={'rows': 3}), 'bio_ar': forms.Textarea(attrs={'rows': 3, 'dir': 'rtl', 'lang': 'ar'})}


class TrustBlockForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.version:
            self.fields['key'].disabled = True
            self.fields['kind'].disabled = True

    class Meta:
        model = TrustContentBlock
        fields = ('key', 'kind', 'draft_en', 'draft_ar')
        labels = {'draft_en': 'Wording · English', 'draft_ar': 'Wording · Arabic'}
        widgets = {'draft_en': forms.Textarea(attrs={'rows': 5}), 'draft_ar': forms.Textarea(attrs={'rows': 5, 'dir': 'rtl', 'lang': 'ar'})}

    def clean(self):
        data = super().clean()
        from cms.editorial import validate_value
        for name in ('draft_en', 'draft_ar'):
            try:
                validate_value(data.get(name, ''))
            except EditorialError as exc:
                self.add_error(name, str(exc))
        return data


@admin_required
def trust_content(request):
    authorise(request.dashboard_user)
    contributor = get_object_or_404(EditorialContributor, pk=request.GET['contributor']) if request.GET.get('contributor', '').isdigit() else None
    block = get_object_or_404(TrustContentBlock, pk=request.GET['block']) if request.GET.get('block', '').isdigit() else None
    action = request.POST.get('action') if request.method == 'POST' else None
    person_form = ContributorForm(request.POST if action == 'person' else None, instance=contributor)
    block_form = TrustBlockForm(request.POST if action == 'block' else None, instance=block)
    if request.method == 'POST':
        try:
            if action == 'person' and person_form.is_valid():
                person_form.save(); messages.success(request, 'Contributor saved.'); return redirect(request.path)
            elif action == 'block' and block_form.is_valid():
                saved = block_form.save(); messages.success(request, 'Draft saved. Approved wording remains live.')
                return redirect(request.path + '?block=' + str(saved.pk))
            elif action == 'approve':
                block = get_object_or_404(TrustContentBlock, pk=request.POST.get('block_id'))
                approve_block(block.pk, request.dashboard_user, request.POST.get('revision', ''), request.POST.get('reason', ''))
                messages.success(request, 'Reviewed bilingual wording published.'); return redirect(request.path)
            elif action == 'attach':
                from cms.trust_content import attach_page_trust
                attach_page_trust(request.POST.get('page_id'), request.dashboard_user, request.POST.get('page_revision',''),
                    request.POST.getlist('blocks'), {role:request.POST.get(role+'_id') for role in ('author','reviewer')})
                messages.success(request, 'Page references saved.')
                return redirect(request.path+'?page_id='+request.POST['page_id']+'#pages')
            elif action not in ('person', 'block'):
                raise EditorialError('Choose a supported action.')
        except (EditorialError, ValueError, SitePage.DoesNotExist) as exc:
            messages.error(request, str(exc))
    selected_page = get_object_or_404(SitePage,pk=request.GET['page_id']) if request.GET.get('page_id','').isdigit() else None
    references = (selected_page.extra or {}).get('trust',{}) if selected_page else {}
    pages = SitePage.objects.order_by('title')
    search = request.GET.get('q', '').strip()[:160]
    if search:
        from django.db.models import Q
        pages = pages.filter(Q(title__icontains=search) | Q(slug__icontains=search))
    return render(request, 'dashboard/cms/trust_content.html', _base_context(request,
        workspace=True, title='People & trust content', active='trust-content',
        person_form=person_form, block_form=block_form, trust_block=block,
        revision=draft_fingerprint(block) if block else '', contributors=EditorialContributor.objects.all(),
        blocks=TrustContentBlock.objects.all(), pages=pages[:250], search=search, selected_page=selected_page, references=references))
