from collections import defaultdict
import json

from django.contrib import messages
from django.db import transaction
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse

from cms.models import PageSection, SectionItem, SitePage, SEOChange
from cms.seo_history import editor_revision, seo_snapshot, record_change, restore_change
from cms.seo import attach_homepage_seo, canonical_url
from cms.seo_readiness import homepage_readiness
from dashboard.cms.manager import SECTION_META
from dashboard.cms.seo_forms import HomepageSEOForm, ItemSEOFormSet, SectionSEOFormSet
from dashboard.views import _base_context


FIELD_GROUPS = [
    ('search', 'Search appearance', 'Help people understand this page before they visit.',
     ['seo_title', 'seo_description', 'canonical_url', 'seo_image_url', 'language', 'public_path']),
    ('social', 'Social sharing', 'Control how page links appear on social platforms.',
     ['og_title', 'og_description', 'og_image_url', 'og_image_alt', 'og_locale', 'twitter_card', 'twitter_site',
      'twitter_title', 'twitter_description', 'twitter_image_url']),
    ('indexing', 'Indexing & previews', 'Set page-level indexing and search preview preferences.',
     ['index', 'follow', 'noimageindex', 'nosnippet', 'max_snippet', 'max_image_preview', 'max_video_preview']),
    ('identity', 'Identity & structured data', 'Use consistent organization details and markup based on visible content.',
     ['schema_enabled', 'legal_name', 'company_number', 'company_address', 'company_phone', 'company_email', 'company_hours', 'site_name', 'organization_name', 'organization_url', 'organization_logo', 'same_as']),
    ('languages', 'Languages & sitemap', 'Connect translated pages and supply sitemap information.',
     ['alternate_urls', 'include_in_sitemap', 'sitemap_url']),
    ('ai', 'AI crawler access', 'Site-wide crawler preferences for the storefront robots.txt file.',
     ['oai_search_bot', 'gpt_bot', 'google_extended']),
    ('verification', 'Site verification', 'Verify site ownership with search engine webmaster tools.',
     ['google_verification', 'bing_verification']),
    ('page', 'Page settings', 'Manage the page publication status and CMS identity.',
     ['title', 'slug', 'is_published']),
]


@transaction.atomic
def homepage_seo_settings(request, page, *, editor_url=None, advanced_url=None):
    """Called only through the existing admin_required page-settings view."""
    if request.method == 'GET' and request.GET.get('export') == 'history':
        import csv
        from django.http import StreamingHttpResponse
        class Echo:
            def write(self, value):
                return value
        def cell(value):
            text = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list, bool)) else str(value if value is not None else '')
            return "'" + text if text.lstrip().startswith(('=', '+', '-', '@', '\t', '\r')) else text
        def rows():
            writer = csv.writer(Echo())
            yield writer.writerow(['change_id', 'page_id', 'actor_id', 'created_at_utc', 'source', 'field', 'before', 'after'])
            for entry in SEOChange.objects.filter(page_id=page.pk).iterator(chunk_size=200):
                for change in entry.changes:
                    yield writer.writerow([cell(v) for v in [entry.pk, page.pk, entry.actor_id,
                        entry.created_at.isoformat(), entry.source, change['field'], change['before'], change['after']]])
        response = StreamingHttpResponse(rows(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="seo-history-{page.pk}.csv"'
        response['Cache-Control'] = 'private, no-store'
        return response
    settings_url = request.path
    editor_url = editor_url or reverse('dashboard:homepage')
    section_query = PageSection.objects.filter(page=page).order_by('sort_order', 'pk')
    item_query = SectionItem.objects.filter(section__page=page).select_related('section').order_by('section__sort_order', 'sort_order', 'pk')
    if request.method == 'POST':
        page = SitePage.objects.select_for_update().get(pk=page.pk)
        # Lock the content rows before validation and merge only this editor's keys.
        section_query = section_query.select_for_update()
        item_query = item_query.select_for_update()
    # Evaluate while locks are held and before ModelForms mutate their instances.
    section_rows_before = list(section_query)
    item_rows_before = list(item_query)
    base_revision = editor_revision(page, section_rows_before, item_rows_before)
    before = seo_snapshot(page, section_rows_before, item_rows_before)
    conflict = False
    if request.method == 'POST' and request.POST.get('restore_change'):
        identifier = request.POST.get('restore_change', '')
        entry = SEOChange.objects.filter(page_id=page.pk, pk=identifier).first() if identifier.isdigit() else None
        if request.POST.get('page-base_revision') != base_revision or entry is None:
            messages.error(request, 'The page changed or the revision is unavailable. Reload and review the current settings.')
            return redirect(settings_url)
        try:
            restore_change(page, request.dashboard_user, entry, section_rows_before, item_rows_before)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect(settings_url)
        from cms.public_cache import bump_public_cache
        transaction.on_commit(bump_public_cache)
        messages.success(request, 'SEO fields restored and recorded as a new change. Verify the public page after cache refresh.')
        return redirect(settings_url)
    from cms.editorial import page_rows, fingerprint, editable_fields, create_revision, EditorialError
    if request.method == 'POST' and request.POST.get('publication_action') == 'draft':
        editorial_rows = page_rows(page)
        editorial_base = fingerprint(editorial_rows)
        editorial_before = {(kind, pk, name): getattr(row, name)
                            for (kind, pk), row in editorial_rows.items() for name in editable_fields(row)}
    data = request.POST if request.method == 'POST' else None
    form = HomepageSEOForm(data, instance=page, prefix='page', initial={'base_revision': base_revision})
    sections = SectionSEOFormSet(data, queryset=section_query, prefix='sections')
    items = ItemSEOFormSet(data, queryset=item_query, prefix='items')
    if request.method == 'POST':
        valid = [form.is_valid(), sections.is_valid(), items.is_valid()]
        if data.get('page-base_revision') != base_revision:
            conflict = True
            form.add_error(None, 'This page or its sections changed after you opened it. Reload the page and review the latest content before saving.')
            valid[0] = False
        if request.GET.get('action') == 'score':
            if not all(valid):
                errors = [f'{field.label}: {error}' for field in form for error in field.errors]
                errors += list(form.non_field_errors()) + list(sections.non_form_errors()) + list(items.non_form_errors())
                for formset in (sections, items):
                    errors += [f'{field.label}: {error}' for row in formset for field in row for error in field.errors]
                return JsonResponse({'errors': errors or ['Fix the highlighted form errors before recalculating.']}, status=400)
            form.apply_to(page, save=False)
            for section_form in sections:
                section_form.apply_to(section_form.instance, save=False)
            for item_form in items:
                item_form.apply_to(item_form.instance, save=False)
            return JsonResponse(homepage_readiness(page, [row.instance for row in sections], [row.instance for row in items]))
        if all(valid) and request.POST.get('publication_action') == 'draft':
            form.apply_to(page, save=False)
            for row_form in [*sections, *items]:
                row_form.apply_to(row_form.instance, save=False)
            candidates = [('page', page), *[('section', row.instance) for row in sections],
                          *[('item', row.instance) for row in items]]
            changes = [{'object_type': kind, 'object_id': str(row.pk), 'field': name, 'value': getattr(row, name)}
                       for kind, row in candidates for name in editable_fields(row)
                       if getattr(row, name) != editorial_before[(kind, str(row.pk), name)]]
            try:
                if form._original_slug != page.slug:
                    raise EditorialError('Route changes must use the route editor, not a content draft.')
                revision = create_revision(page.pk, request.dashboard_user, editorial_base, changes, 'SEO editor draft')
            except EditorialError as exc:
                form.add_error(None, str(exc))
            else:
                messages.success(request, f'Draft #{revision.pk} saved. Published settings are unchanged.')
                return redirect(reverse('dashboard:editorial-workspace') + f'?page_id={page.pk}')
        elif all(valid):
            try:
                with transaction.atomic():
                    form.apply_to(page)
                    if form._original_slug != page.slug:
                        # The rename service already rewrote stored links. Form instances
                        # were loaded before that write; retain the new links when merging SEO.
                        section_extras = dict(PageSection.objects.filter(page=page).values_list('pk', 'extra'))
                        item_extras = dict(SectionItem.objects.filter(section__page=page).values_list('pk', 'extra'))
                        for row_form in sections:
                            row_form.instance.extra = section_extras[row_form.instance.pk]
                        for row_form in items:
                            row_form.instance.extra = item_extras[row_form.instance.pk]
                    for section_form in sections:
                        section_form.apply_to(section_form.instance)
                    for item_form in items:
                        item_form.apply_to(item_form.instance)
                    after_sections = list(PageSection.objects.filter(page=page).order_by('sort_order', 'pk'))
                    after_items = list(SectionItem.objects.filter(section__page=page).order_by('section__sort_order', 'sort_order', 'pk'))
                    record_change(page, request.dashboard_user, before, seo_snapshot(page, after_sections, after_items),
                                  base_revision, editor_revision(page, after_sections, after_items))
                    from cms.public_cache import bump_public_cache

                    transaction.on_commit(bump_public_cache)
                    messages.success(request, 'Page and section SEO settings saved. The storefront reads these settings on its next metadata request.')
                    if form._original_slug != page.slug:
                        settings_url = settings_url.replace('/' + form._original_slug + '/', '/' + page.slug + '/')
                    return redirect(settings_url)
            except (ValidationError, EditorialError) as exc:
                form.add_error(None, str(exc))

    # ModelForm validation mutates instances even on invalid POSTs; score saved rows.
    saved_page = SitePage.objects.get(pk=page.pk) if request.method == 'POST' else page
    saved_sections = list(PageSection.objects.filter(page=page)) if request.method == 'POST' else list(section_query)
    saved_items = list(SectionItem.objects.filter(section__page=page)) if request.method == 'POST' else list(item_query)
    readiness = homepage_readiness(saved_page, saved_sections, saved_items)

    item_forms = defaultdict(list)
    for item_form in items:
        item_forms[item_form.instance.section_id].append(item_form)
    rows = []
    for section_form in sections:
        section = section_form.instance
        rows.append({'section': section, 'form': section_form,
                     'label': SECTION_META.get(section.key, {}).get('title') or section.heading or section.key,
                     'items': item_forms[section.pk]})
    # This preview is of saved head metadata; the public API also builds catalog lists.
    saved = attach_homepage_seo(saved_page, {
        'seo': {'title': saved_page.seo_title or saved_page.title, 'description': saved_page.seo_description, 'image_url': saved_page.seo_image_url},
        'sections': [],
    })['seo']
    return render(request, 'dashboard/cms/homepage_seo.html', _base_context(
        request, title=f'{page.title} — SEO settings', active='blog-settings' if page.page_type == SitePage.TYPE_CONTENT and page.slug == 'blog' else 'seo-manager', homepage_seo=True,
        editor_url=editor_url, advanced_url=advanced_url, is_homepage=page.page_type == SitePage.TYPE_HOMEPAGE,
        api_url=f'/api/cms/pages/{page.slug}/',
        cms_page=page, form=form, section_formset=sections, item_formset=items, section_rows=rows,
        groups=[{'key': key, 'title': title, 'description': description, 'fields': [form[name] for name in names]}
                for key, title, description, names in FIELD_GROUPS],
        section_count=len(rows), visible_count=sum(row['section'].is_visible for row in rows),
        canonical_fallback=canonical_url({}, page), saved_seo=saved,
        readiness=readiness, seo_history=SEOChange.objects.filter(page_id=page.pk)[:20],
        metadata_json=json.dumps({'meta_tags': saved['meta_tags'], 'link_tags': saved['link_tags'],
                                  'sitemap': saved['sitemap']}, indent=2, ensure_ascii=False),
        settings_url=settings_url,
    ), status=409 if conflict else 200)
