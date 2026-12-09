from django import forms
from django.contrib import messages
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from api.models import SellerApplication, SellerApplicationReview
from api.services.seller_applications import deliver_application_notifications, send_decision
from dashboard.auth import admin_only_required
from dashboard.query import apply_search, paginate, querystring
from dashboard.views import _base_context
from notifications.models import EmailMessage


class SellerReviewForm(forms.Form):
    status = forms.ChoiceField(choices=SellerApplication.STATUS_CHOICES)
    note = forms.CharField(required=False, max_length=10000, widget=forms.Textarea(attrs={'rows': 5}), label='Internal review note')
    revision = forms.IntegerField(widget=forms.HiddenInput, min_value=0)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'input'


@never_cache
@admin_only_required
def seller_applications(request):
    rows = SellerApplication.objects.all()
    term = request.GET.get('q', '').strip()
    if term.isdigit():
        rows = rows.filter(pk=term)
    else:
        rows = apply_search(rows, request, ['first_name', 'last_name', 'email', 'phone', 'country', 'city'])
    status = request.GET.get('status', '')
    if status in dict(SellerApplication.STATUS_CHOICES):
        rows = rows.filter(status=status)
    if request.GET.get('seller_type') in ('individual', 'business'):
        rows = rows.filter(seller_type=request.GET['seller_type'])
    page = paginate(request, rows.order_by('-created_at', '-pk'), per_page=25)
    counts = dict(SellerApplication.objects.values('status').annotate(total=Count('pk')).values_list('status', 'total'))
    return render(request, 'dashboard/sellers/list.html', _base_context(request,
        title='Seller applications', active='seller-applications', workspace=True, page_obj=page,
        querystring=querystring(request), search=request.GET.get('q', ''), status=status,
        seller_type=request.GET.get('seller_type', ''), statuses=SellerApplication.STATUS_CHOICES,
        total=sum(counts.values()), pending=counts.get('pending', 0), reviewing=counts.get('reviewing', 0)))


@never_cache
@admin_only_required
def seller_application_detail(request, pk):
    app = get_object_or_404(SellerApplication, pk=pk)
    revision = app.reviews.order_by('-pk').values_list('pk', flat=True).first() or 0
    form = SellerReviewForm(initial={'status': app.status, 'revision': revision})
    if request.method == 'POST':
        if request.POST.get('action') == 'retry-email':
            deliver_application_notifications(app.pk)
            pending = app.emails.exclude(status__in=(EmailMessage.STATUS_SENT, EmailMessage.STATUS_CANCELLED)).exists()
            (messages.warning if pending else messages.success)(request,
                'Some emails still need attention. Check delivery details below.' if pending else 'All application emails have been accepted by the email backend.')
            return redirect('dashboard:seller-application-detail', pk=pk)
        form = SellerReviewForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                app = SellerApplication.objects.select_for_update().get(pk=pk)
                latest = app.reviews.order_by('-pk').values_list('pk', flat=True).first() or 0
                if latest != form.cleaned_data['revision']:
                    form.add_error(None, 'Another admin updated this application. Reload before saving your review.')
                else:
                    SellerApplicationReview.objects.create(application=app,
                        actor_id=str(request.dashboard_user.pk), actor_email=request.dashboard_user.email,
                        previous_status=app.status, status=form.cleaned_data['status'], note=form.cleaned_data['note'])
                    previous, app.status = app.status, form.cleaned_data['status']
                    app.save(update_fields=['status'])
                    if app.status != previous:
                        send_decision(app)  # approved / not approved, after commit
                    messages.success(request, 'Review saved.')
                    return redirect('dashboard:seller-application-detail', pk=pk)
    return render(request, 'dashboard/sellers/detail.html', _base_context(request,
        title=f'Seller application #{app.pk}', active='seller-applications', workspace=True,
        application=app, form=form, reviews=app.reviews.all(), notifications=app.emails.order_by('created_at', 'pk')))
