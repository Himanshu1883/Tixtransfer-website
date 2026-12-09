from django import forms
from dashboard.cms.forms import _style
from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods
from cms.editorial import EditorialError
from cms.indexnow import configured, enqueue
from cms.models import IndexNowSubmission
from dashboard.auth import admin_required
from dashboard.query import paginate, querystring
from dashboard.views import _base_context

class SubmissionForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)

    urls = forms.CharField(max_length=205000, widget=forms.Textarea(attrs={'rows':6}), help_text='One canonical storefront URL per line, up to 100. Existing indexing exclusions are respected.')

@admin_required
@require_http_methods(['GET','POST'])
def indexnow(request):
    form = SubmissionForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        try:
            enqueue([line.strip() for line in form.cleaned_data['urls'].splitlines() if line.strip()], request.dashboard_user)
            messages.success(request, 'Submission queued for the editorial worker.')
            return redirect('dashboard:indexnow')
        except EditorialError as exc:
            form.add_error(None, str(exc))
    page_obj = paginate(request, IndexNowSubmission.objects.all(), 25)
    return render(request,'dashboard/cms/indexnow.html',_base_context(request,
        title='IndexNow',active='indexnow',workspace=True,form=form,configured=configured(),
        page_obj=page_obj,querystring=querystring(request)))
