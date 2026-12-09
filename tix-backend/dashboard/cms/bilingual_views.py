from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.http import HttpResponseForbidden
from urllib.parse import urlencode
from django.views.decorators.http import require_http_methods
from cms.bilingual import BilingualForm, fields_for, save_bilingual, translation_state, version
from cms.editorial import EditorialError, authorise, page_rows
from cms.i18n import fetch_catalog_name_map
from cms.models import SitePage
from dashboard.auth import admin_required
from dashboard.query import paginate
from dashboard.views import _base_context


@admin_required
@require_http_methods(['GET', 'POST'])
def bilingual_editor(request):
    try: authorise(request.dashboard_user)
    except EditorialError: return HttpResponseForbidden('CMS editing requires Admin or Marketing access.')
    query = request.GET.get('q', '').strip()
    pages = SitePage.objects.all().order_by('title', 'pk')
    if query: pages = pages.filter(Q(title__icontains=query) | Q(slug__icontains=query))
    page_obj = paginate(request, pages, 20)
    page_id = request.GET.get('page_id', '')
    page = get_object_or_404(SitePage, pk=page_id) if page_id.isdigit() else None
    form, choices, selected, missing = None, [], '', 0
    if page:
        rows = page_rows(page)
        translations = translation_state(rows)
        selected = request.GET.get('object', f'page:{page.pk}')
        key = tuple(selected.split(':', 1))
        if key not in rows: return HttpResponseForbidden('Choose content belonging to this page.')
        for (kind, pk), row in rows.items():
            label = getattr(row, 'heading', '') or getattr(row, 'title', '') or getattr(row, 'label', '') or getattr(row, 'key', '')
            choices.append({'value': f'{kind}:{pk}', 'label': f'{kind.replace("_", " ").title()} · {label or pk}'})
        entries = fields_for(key[0], rows[key], translations, fetch_catalog_name_map('ar'))
        missing = sum(e['missing_arabic'] for e in entries)
        form = BilingualForm(request.POST if request.method == 'POST' else None,
                             entries=entries, revision=version(rows, translations))
        if request.method == 'POST' and form.is_valid():
            try:
                changed = save_bilingual(page.pk, key, request.dashboard_user, form)
                messages.success(request, 'Content saved. Review Arabic publication below.' if changed else 'No changes to save.')
                return redirect(request.get_full_path())
            except EditorialError as exc: form.add_error(None, str(exc))
    elif request.method == 'POST': return HttpResponseForbidden('Choose a page before editing.')
    response = render(request, 'dashboard/cms/bilingual_editor.html', _base_context(request,
        title='English & Arabic', active='cms-bilingual', cms_page=page, search=query,
        pages=page_obj, page_obj=page_obj, querystring=urlencode({'q': query}), form=form, choices=choices, selected=selected, missing=missing))
    response['Cache-Control'] = 'private, no-store'
    return response
