"""Bilingual workbook values use the existing bilingual editor's validation and writes."""
from copy import deepcopy
from django.db import transaction
from cms.bilingual import BilingualForm, fields_for, translation_state, version, save_bilingual
from cms.editorial import page_rows, EditorialError, fingerprint, create_revision, publish_revisions
from cms.models import SitePage
from cms.seo import seo_settings, PAGE_DEFAULTS


def metadata(page):
    rows = page_rows(page)
    translations = translation_state(rows)
    result = {}
    for key, obj in rows.items():
        if key[0] == 'page' or (key[0] == 'section' and obj.key == 'hero'):
            entries = fields_for(key[0], obj, translations, {})
            wanted = ('seo_title', 'seo_description') if key[0] == 'page' else ('heading',)
            result[key] = [e for e in entries if e['field'] in wanted and e['path'] is None]
    return rows, translations, result


def prepare(page, values, *, context=None):
    rows, translations, groups = context if context is not None else metadata(page)
    revision = version(rows, translations)  # unchanged by this function; computed once
    forms = []
    for key, entries in groups.items():
        entries = deepcopy(entries)
        data = {'revision': revision, 'reason': 'Meta bulk import', 'accept_warnings': True}
        for i, entry in enumerate(entries):
            index = {'seo_title': 2, 'seo_description': 3, 'heading': 4}[entry['field']]
            en, ar = values[index] or entry['english'], values[index+6] or entry['arabic']
            if entry['field'] in ('seo_title', 'heading') and (len(en) > 255 or len(ar) > 255):
                raise EditorialError('Meta title and H1 must be at most 255 characters.')
            data[f'en_{i}'], data[f'ar_{i}'] = en, ar
            entry['new_english'], entry['new_arabic'] = en, ar
        form = BilingualForm(data, entries=entries, revision=data['revision'])
        if not form.is_valid():
            raise EditorialError(str(form.errors.as_text()))
        if any(data[f'{lang}_{i}'] != entry['english' if lang == 'en' else 'arabic'] for i, entry in enumerate(entries) for lang in ('en','ar')):
            forms.append({'key': list(key), 'entries': entries, 'data': data})
    if (values[4] or values[10]) and len([k for k in groups if k[0]=='section']) != 1:
        raise EditorialError('H1 requires exactly one hero section.')
    extra = deepcopy(page.extra or {})
    for index, field in ((5,'index'), (6,'follow'), (11,'index'), (12,'follow')):
        if values[index]:
            if values[index] not in ('0','1'):
                raise EditorialError('Index and follow must be 0 or 1.')
            if index >= 7:
                existing = (page.extra or {}).get('seo_locale', {}).get('ar', {})
                effective = existing.get(field, seo_settings(extra, PAGE_DEFAULTS)[field])
                if field not in existing and effective == (values[index] == '1'):
                    continue
            target = extra.setdefault('seo', {}) if index < 7 else extra.setdefault('seo_locale', {}).setdefault('ar', {})
            target[field] = values[index]=='1'
    # Avoid drafts solely to materialize an unchanged default.
    base = seo_settings(page.extra, PAGE_DEFAULTS)
    for field in ('index','follow'):
        if values[5 if field=='index' else 6] and base[field] == (values[5 if field=='index' else 6]=='1'):
            if field not in (page.extra or {}).get('seo', {}):
                extra.get('seo', {}).pop(field, None)
    if extra.get('seo') == {} and 'seo' not in (page.extra or {}): extra.pop('seo', None)
    return dict(page_id=page.pk, title=page.title, base=revision, forms=forms,
                extra=extra if extra != page.extra else None)


@transaction.atomic
def publish_batch(batch, actor, reason, accept_warnings):
    if batch.status != 'ready':
        raise EditorialError('This batch is not ready or has already been published.')
    if not reason.strip() or not accept_warnings:
        raise EditorialError('Enter a reason and confirm that you reviewed both languages and indexing controls.')
    from cms.seo_routes import all_page_paths
    # Only new pages need the occupied-URL check; skip loading every page path otherwise.
    occupied = set(all_page_paths().values()) if any(item.get('creation') for item in batch.preview) else set()
    for item in batch.preview:
        if item.get('creation'):
            path = item['creation']['path']
            if path in occupied:
                raise EditorialError(f'{path} now exists. Upload again before publishing.')
            occupied.add(path)
        if 'forms' not in item:
            raise EditorialError('This preview predates bilingual support. Upload the original workbook again.')
        if item.get('creation'):
            continue
        page = SitePage.objects.select_for_update().get(pk=item['page_id'])
        rows = page_rows(page, lock=True)
        if version(rows, translation_state(rows)) != item['base']:
            raise EditorialError('English or Arabic changed after preview. Upload again before publishing.')
    for item in batch.preview:
        new_page = None
        if item.get('creation'):
            from dashboard.cms.meta_resolution import create_page
            new_page = create_page(item['creation'], check_route=False)
            item = prepare(new_page, item['creation']['values'])
        for spec in item['forms']:
            page = SitePage.objects.get(pk=item['page_id'])
            rows = page_rows(page)
            revision = version(rows, translation_state(rows))
            data = {**spec['data'], 'revision': revision, 'reason': reason, 'accept_warnings': accept_warnings}
            form = BilingualForm(data, entries=spec['entries'], revision=revision)
            if not form.is_valid(): raise EditorialError(form.errors.as_text())
            save_bilingual(page.pk, tuple(spec['key']), actor, form)
        if item['extra'] is not None:
            page = SitePage.objects.get(pk=item['page_id'])
            rows = page_rows(page)
            revision = create_revision(page.pk, actor, fingerprint(rows), [dict(object_type='page',object_id=str(page.pk),field='extra',value=item['extra'])], reason)
            publish_revisions([revision.pk], actor, accept_warnings=True)
        if new_page:
            new_page.refresh_from_db()
            new_page.is_published = True
            new_page.save(update_fields=['is_published', 'updated_at'])
    batch.status = 'published'
    batch.save(update_fields=['status','updated_at'])
