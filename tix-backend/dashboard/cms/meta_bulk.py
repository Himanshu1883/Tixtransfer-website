"""Bounded XLSX ingestion into the existing, audited editorial draft workflow."""
import io
import zipfile
from copy import deepcopy
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from django.contrib import messages
from django.core import signing
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_http_methods
from cms.editorial import authorise, EditorialError, page_rows, fingerprint, prepare_changes, create_revision
from cms.models import SitePage, EditorialRevision, MetaImportBatch
from django.core.paginator import Paginator
from cms.seo import seo_settings, PAGE_DEFAULTS
from xml.sax.saxutils import escape
from cms.seo_routes import route_registry
from dashboard.auth import admin_required
from dashboard.views import _base_context

NS = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
HEADERS = ['source_url', 'en_language', 'en_meta_title', 'en_meta_description', 'en_h1_tag', 'en_page_index', 'en_page_follow', 'ar_language', 'ar_meta_title', 'ar_meta_description', 'ar_h1_tag', 'ar_page_index', 'ar_page_follow']


CATEGORIES = dict(team='Teams', tournament='Tournaments', event='Matches & events', country='Countries', city='Cities', venue='Stadiums & venues', artist='Artists', content='Static pages', other='Other CMS pages')


def category_for(page):
    kind = (page.extra or {}).get('entity_kind')
    if kind in CATEGORIES:
        return kind
    return 'content' if page.page_type == 'content' else 'other'


def same_record(pages, paths_by_pk=None):
    """True when every page is a copy of one catalogue record on one public URL.

    Distinct pages of one record (e.g. a venue's tickets page and its seating-plan page) have
    different URLs and are not copies.
    """
    from cms.seo_routes import all_page_paths
    pages = list(pages)
    ids = {str((page.extra or {}).get('catalog_id') or '') for page in pages}
    paths_by_pk = paths_by_pk if paths_by_pk is not None else all_page_paths(pages)
    paths = {paths_by_pk.get(page.pk, '') for page in pages}
    return (len(ids) == 1 and '' not in ids and len({category_for(page) for page in pages}) == 1
            and len(paths) == 1 and '' not in paths)


def workbook_bytes(rows):
    # Keep the established XLSX template package, replacing only its data sheet.
    from pathlib import Path
    output = io.BytesIO()
    with zipfile.ZipFile(Path(__file__).with_name('meta_bulk_template.xlsx')) as source, zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as target:
        sheet = ['<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews><sheetData>']
        for number, row in enumerate([HEADERS, *rows], 1):
            sheet.append(f'<row r="{number}">')
            for index, value in enumerate(row):
                sheet.append(f'<c r="{chr(65+index)}{number}" t="inlineStr"><is><t xml:space="preserve">{escape(str(value))}</t></is></c>')
            sheet.append('</row>')
        sheet.append('</sheetData></worksheet>')
        for item in source.infolist():
            target.writestr(item.filename, ''.join(sheet).encode() if item.filename == 'xl/worksheets/sheet1.xml' else source.read(item.filename))
    return output.getvalue()


def download(data, name):
    response = HttpResponse(data, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="{name}.xlsx"'
    response['Cache-Control'] = 'no-store'
    return response


def read_workbook(upload):
    if not upload.name.lower().endswith('.xlsx') or upload.size > 5 * 1024 * 1024:
        raise EditorialError('Choose an .xlsx file smaller than 5 MB.')
    try:
        with zipfile.ZipFile(upload) as archive:
            if sum(x.file_size for x in archive.infolist()) > 25 * 1024 * 1024:
                raise EditorialError('Expanded workbook exceeds 25 MB.')
            def xml(name):
                data = archive.read(name)
                if b'<!DOCTYPE' in data or b'<!ENTITY' in data:
                    raise EditorialError('Unsupported XML declarations.')
                return ET.fromstring(data)
            strings = []
            if 'xl/sharedStrings.xml' in archive.namelist():
                strings = [''.join(x.itertext()) for x in xml('xl/sharedStrings.xml')]
            result = []
            for row in xml('xl/worksheets/sheet1.xml').findall('s:sheetData/s:row', NS):
                values = [''] * 13
                for cell in row:
                    if cell.find('s:f', NS) is not None:
                        raise EditorialError('Formula cells are not accepted; paste values first.')
                    letters = ''.join(c for c in cell.get('r', '') if c.isalpha())
                    index = 0
                    for c in letters:
                        index = index * 26 + ord(c) - 64
                    value = cell.findtext('s:v', '', NS)
                    if cell.get('t') == 's':
                        value = strings[int(value)]
                    elif cell.get('t') == 'inlineStr':
                        value = ''.join(cell.find('s:is', NS).itertext())
                    if 1 <= index <= 13:
                        values[index - 1] = value.strip()
                    elif value:
                        raise EditorialError('Unexpected columns after column M.')
                if any(values):
                    result.append(values)
                if len(result) > 2001:
                    raise EditorialError('Upload at most 2,000 rows at a time.')
    except (zipfile.BadZipFile, KeyError, ET.ParseError, IndexError, ValueError) as exc:
        raise EditorialError('Invalid workbook. Use the downloadable template.') from exc
    if len(result) < 2:
        raise EditorialError('The workbook contains no data rows.')
    normalized = [v.lower().replace(' ', '_') for v in result[0]]
    legacy = ['source_url'] + ['language', 'meta_title', 'meta_description', 'h1_tag', 'page_index', 'page_follow'] * 2
    if normalized not in (HEADERS, legacy):
        raise EditorialError('Column headers must match the downloadable template.')
    return result[1:]


def preview_rows(data, category=None):
    from dashboard.cms.meta_resolution import source_path, catalog_lookup, creation, preview_creation
    from dashboard.cms.meta_bilingual import prepare
    from cms.seo_routes import all_page_paths
    exact, lookup, by_catalog = {}, {}, {}
    all_pages = list(SitePage.objects.all())
    page_paths = all_page_paths(all_pages)  # one catalogue load instead of a query per page
    for page in all_pages:
        path = page_paths[page.pk]
        if path: exact.setdefault(path, {})[page.pk] = page
        lookup.setdefault('/'+page.slug, {})[page.pk] = page
        extra = page.extra or {}
        if extra.get('catalog_id') and category_for(page) == category:
            by_catalog.setdefault(str(extra['catalog_id']), {})[page.pk] = page
    catalog = catalog_lookup(category)
    preview, seen, errors = [], {}, []
    seen_pages = {}
    numbered = list(enumerate(data,2))
    mapping_notes = {}
    if category == 'team':
        from dashboard.cms.meta_team_mapping import reconcile
        numbered, mapping_notes = reconcile(data, all_pages, exact)
    for number, values in numbered:
        try:
            key = source_path(values[0])
            if key in seen:
                if seen[key][1] == values:
                    continue
                raise EditorialError(f'Conflicting duplicate URL; compare with row {seen[key][0]}.')
            seen[key] = (number, values)
            if values[1] not in ('', 'en') or values[7] not in ('', 'ar'):
                raise EditorialError('Language columns must be en and ar.')
            matches = exact.get(key) or lookup.get(key, {})
            if not matches:
                candidates = catalog.get(key.strip('/'), {})
                if len(candidates) == 1:
                    matches = by_catalog.get(next(iter(candidates)), {})
            if len(matches) > 1 and not same_record(matches.values(), page_paths):
                raise EditorialError('Multiple existing CMS pages match this URL.')
            if not matches:
                spec = creation(values, category, catalog)
                if (number,'catalog') in mapping_notes:
                    spec['catalog'] = mapping_notes[(number,'catalog')]
                    spec['sport'] = mapping_notes.get((number,'sport'),'football')
                item = preview_creation(spec)
                item.update(creation=spec, resolution='New catalog page' if spec['catalog'] else 'New standalone page')
                item.update(row_number=number, source_url=values[0], mapping_note=mapping_notes.get(number,''))
                preview.append(item)
                continue
            # Copies of one catalogue record (e.g. duplicated team pages) are all updated: the storefront
            # reads meta from one copy and the H1/body from another, so every copy must carry the row.
            for page in sorted(matches.values(), key=lambda page: page.pk):
                if page.pk in seen_pages:
                    raise EditorialError(f'Another URL in row {seen_pages[page.pk]} targets this same CMS page.')
                seen_pages[page.pk] = number
                if category and category_for(page)!=category:
                    actual = CATEGORIES.get(category_for(page), category_for(page))
                    selected = CATEGORIES.get(category, category)
                    raise EditorialError(f'Uploaded under {selected}, but the matched page is {actual}. Select the correct content type before uploading.')
                item = prepare(page, values)
                item['resolution'] = 'Update existing page' if len(matches) == 1 else f'Update existing page (copy {page.pk} of {len(matches)})'
                item.update(row_number=number, source_url=values[0], mapping_note=mapping_notes.get(number,''))
                if item['forms'] or item['extra'] is not None: preview.append(item)
        except EditorialError as exc:
            errors.append(f'Row {number} · {values[0]}: {exc}')
    if errors:
        raise EditorialError('\n'.join(errors))
    return preview


@admin_required
@require_http_methods(['GET', 'POST'])
def meta_bulk(request):
    authorise(request.dashboard_user)
    category = request.POST.get('category', request.GET.get('category', 'team'))
    if category not in CATEGORIES:
        return HttpResponse('Unknown content type.', status=400)
    preview, token, batch, publish_now_error = [], '', None, False
    action = request.GET.get('download')
    if action == 'status':
        job = get_object_or_404(MetaImportBatch.objects.only('status','row_count'), pk=request.GET.get('id'))
        return JsonResponse({'status':job.status, 'rows':job.row_count})
    if action == 'errors':
        batch = get_object_or_404(MetaImportBatch, pk=request.GET.get('id'))
        response = HttpResponse(batch.error, content_type='text/plain; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="meta-import-{batch.pk}-errors.txt"'
        response['Cache-Control'] = 'no-store'
        return response
    if action == 'history':
        batch = get_object_or_404(MetaImportBatch, pk=request.GET.get('id'))
        return download(bytes(batch.workbook), f'meta-import-{batch.pk}')
    if action == 'template':
        return download(workbook_bytes([]), f'{category}-meta-template')
    paths = route_registry()['paths'] if request.method == 'GET' else {}
    pages = list(SitePage.objects.filter(pk__in=paths).order_by('pk')) if paths else []
    selected = [p for p in pages if category_for(p) == category]
    if action == 'current':
        data = []
        from cms.models import PageSection
        from cms.i18n import fetch_translation_maps, locale_block
        from cms.bilingual import cleared_fields
        heroes = {}
        sections = list(PageSection.objects.filter(page_id__in=[p.pk for p in selected], key='hero'))
        for section in sections:
            heroes.setdefault(section.page_id, []).append(section)
        translations = fetch_translation_maps({'cms.site_page':[str(p.pk) for p in selected], 'cms.page_section':[str(s.pk) for s in sections]}, 'ar')
        for page in selected:
            config = seo_settings(page.extra, PAGE_DEFAULTS)
            candidates = heroes.get(page.pk, [])
            hero = candidates[0] if len(candidates)==1 else None
            def arabic(obj, kind, field):
                if obj is None: return ''
                if field in cleared_fields(translations,kind,str(obj.pk)): return ''
                return translations.get((kind,str(obj.pk),field)) or locale_block(obj.extra,'ar').get(field,'')
            ar_config = (page.extra or {}).get('seo_locale', {}).get('ar', {})
            data.append([paths[page.pk], 'en', page.seo_title, page.seo_description, hero.heading if hero else '', int(config['index']), int(config['follow']), 'ar', arabic(page,'cms.site_page','seo_title'), arabic(page,'cms.site_page','seo_description'), arabic(hero,'cms.page_section','heading'), int(ar_config.get('index',config['index'])), int(ar_config.get('follow',config['follow']))])
        return download(workbook_bytes(data), f'{category}-current-meta')
    if request.method == 'POST':
        try:
            if request.POST.get('action') == 'preview':
                upload = request.FILES.get('file')
                if not upload or upload.size > 5 * 1024 * 1024:
                    raise EditorialError('Choose an XLSX workbook smaller than 5 MB.')
                options = {}
                if request.POST.get('publish_now') == 'on':
                    reason = request.POST.get('reason', '').strip()[:450]
                    if not reason or request.POST.get('confirm') != 'on':
                        publish_now_error = True
                        raise EditorialError('To publish on upload, enter a reason and tick the confirmation.')
                    options = {'reason': reason, 'confirm': True, 'auto_publish': True}
                batch = MetaImportBatch.objects.create(category=category, filename=upload.name[:255], actor_id=str(request.dashboard_user.pk), workbook=upload.read(), status='queued_preview', job_options=options)
                from cms.meta_import_jobs import wake_worker
                transaction.on_commit(wake_worker)
                return redirect(request.path + '?category=' + category + '&batch=' + str(batch.pk))
            elif request.POST.get('action') == 'apply':
                payload = signing.loads(request.POST.get('token', ''), salt='meta-bulk', max_age=1800)
                if payload['actor'] != str(request.dashboard_user.pk):
                    raise EditorialError('Preview belongs to another user.')
                reason = request.POST.get('reason', '').strip()
                if not reason:
                    raise EditorialError('Enter a reason for the import.')
                with transaction.atomic():
                    batch = get_object_or_404(MetaImportBatch.objects.select_for_update(), pk=payload['batch'], actor_id=str(request.dashboard_user.pk))
                    if batch.status != 'ready' or batch.category != category:
                        raise EditorialError('This import has already been applied or is not ready.')
                    if request.POST.get('confirm') != 'on':
                        raise EditorialError('Confirm the reviewed metadata before publishing.')
                    batch.status = 'queued_publish'
                    batch.job_options = {'reason':reason, 'confirm':True}
                    batch.save(update_fields=['status','job_options'])
                    from cms.meta_import_jobs import wake_worker
                    transaction.on_commit(wake_worker)
                return redirect(request.path + '?category=' + category + '&batch=' + str(batch.pk))
            else:
                raise EditorialError('Choose a valid action.')
        except (EditorialError, signing.BadSignature) as exc:
            if batch and request.POST.get('action') == 'preview':
                batch.status = 'rejected'
                batch.error = str(exc)
                batch.save()
            messages.error(request, str(exc))
    if request.GET.get('batch'):
        batch = get_object_or_404(MetaImportBatch.objects.defer('workbook'), pk=request.GET['batch'])
        if batch.status == 'ready' and batch.actor_id == str(request.dashboard_user.pk):
            preview = batch.preview
            token = signing.dumps({'actor':str(request.dashboard_user.pk),'batch':batch.pk},salt='meta-bulk')
        elif batch.status == 'published':
            messages.success(request,'English and Arabic metadata published successfully.')
    preview_count = len(preview)
    preview_page = Paginator(preview,25).get_page(request.GET.get('preview_page'))
    preview = list(preview_page.object_list)
    history = Paginator(MetaImportBatch.objects.defer('workbook', 'preview'), 20).get_page(request.GET.get('page'))
    categories = [dict(key=k, label=v, count=sum(category_for(p) == k for p in pages)) for k, v in CATEGORIES.items()]
    return render(request, 'dashboard/cms/meta_bulk.html', _base_context(request, title='Meta bulk import', active='meta-bulk', workspace=True, category=category, category_label=CATEGORIES[category], categories=categories, preview=preview, preview_count=preview_count, preview_page=preview_page, preview_token=token, history=history, active_batch=batch, publish_now_error=publish_now_error, row_errors=batch.error.splitlines() if batch and batch.error else []))
