from dashboard.query import paginate
from django.shortcuts import render
from api.models import ContactEnquiry
from dashboard.views import admin_required, _base_context


@admin_required
def contact_enquiries(request):
    rows = paginate(request, ContactEnquiry.objects.all(), per_page=25)
    return render(request, 'dashboard/contact_enquiries.html', _base_context(request, rows=rows))
