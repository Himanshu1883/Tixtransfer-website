from collections import defaultdict
import csv
import io
from django import forms
from dashboard.cms.forms import _style
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import render, redirect
from django.views.decorators.http import require_http_methods
from cms.editorial import EditorialError
from cms.models import SEOEvidenceReport
from cms.seo_reports import SCHEMAS, LABELS, import_report, insights
from dashboard.auth import admin_required
from dashboard.query import paginate, querystring
from dashboard.views import _base_context


class EvidenceImportForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)

    source = forms.CharField(max_length=200, help_text='Provider/export name; never enter credentials.')
    start_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    end_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    file = forms.FileField(help_text='UTF-8 CSV, maximum 2 MB and 2,000 rows.')


@admin_required
@require_http_methods(['GET', 'POST'])
def seo_reports(request):
    kind = request.GET.get('kind', 'keywords')
    if kind not in SCHEMAS:
        return HttpResponse('Unknown report type', status=400)
    if request.method == 'GET' and request.GET.get('template') == '1':
        body = io.StringIO(); csv.writer(body).writerow(SCHEMAS[kind])
        response = HttpResponse(body.getvalue(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="seo-{kind}-template.csv"'
        return response
    form = EvidenceImportForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        try:
            data = form.cleaned_data
            report = import_report(kind, data['file'], data['source'], data['start_date'], data['end_date'], request.dashboard_user)
            messages.success(request, f'Imported {len(report.rows)} rows. Page content and indexing settings are unchanged.')
            return redirect(request.path + f'?kind={kind}&report={report.pk}')
        except EditorialError as exc:
            form.add_error(None, str(exc))
    reports = SEOEvidenceReport.objects.filter(kind=kind)
    report_id = request.GET.get('report', '')
    selected = reports.filter(pk=int(report_id)).first() if report_id.isascii() and report_id.isdigit() and len(report_id) <= 18 else reports.first()
    rows = selected.rows if selected else []
    report_filter = request.GET.get('filter', '')
    if kind == 'keywords' and report_filter == 'opportunities':
        rows = [row for row in rows if 10 < row['position'] <= 20]
    elif kind == 'keywords' and report_filter == 'multiple':
        destinations = defaultdict(set)
        for row in rows: destinations[row['query'].casefold()].add(row['url'])
        rows = [row for row in rows if len(destinations[row['query'].casefold()]) > 1]
    elif kind == 'vitals' and report_filter == 'attention':
        rows = [row for row in rows if row['lcp_ms'] > 2500 or row['inp_ms'] > 200 or row['cls'] > .1]
    elif kind == 'crawl' and report_filter == 'errors':
        rows = [row for row in rows if row['status'] >= 400]
    search = request.GET.get('q', '').strip()[:200]
    if search:
        rows = [row for row in rows if search.casefold() in ' '.join(str(v) for v in row.values()).casefold()]
    page_obj = paginate(request, rows, 25)
    table_rows = [[row.get(key, '') for key in SCHEMAS[kind]] for row in page_obj]
    return render(request, 'dashboard/cms/seo_reports.html', _base_context(request,
        title=LABELS[kind], active='seo-reports', workspace=True, kind=kind,
        tabs=LABELS.items(), form=form, reports=reports.defer('rows')[:50], selected=selected,
        columns=SCHEMAS[kind], table_rows=table_rows, page_obj=page_obj,
        querystring=querystring(request), search=search, report_filter=report_filter, stats=insights(selected) if selected else []))
