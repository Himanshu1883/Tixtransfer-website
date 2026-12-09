"""Bilingual CMS editing over existing source rows and LocaleString records."""
from copy import deepcopy
from hashlib import sha256
import json
import re

from django import forms
from django.db import transaction
from cms.editorial import (EditorialError, authorise, page_rows, fingerprint,
    create_revision, publish_revisions, validate_value)
from cms.i18n import (CMS_TEXT_FIELDS, PAGE_EXTRA_FIELDS, SECTION_EXTRA_FIELDS,
    fetch_translation_maps, fetch_catalog_name_map, resolve_catalog_name, locale_block)
from cms.models import LocaleString, SitePage, SEOChange, PageLocaleRelease
from cms.translation_review import OBJECT_TYPES, TOKEN, ProtectedHTML
from cms.public_cache import bump_public_cache
from cms.arabic_display import is_protected, is_form_field_name, is_table_text

DISPLAY_FIELDS = CMS_TEXT_FIELDS | PAGE_EXTRA_FIELDS | SECTION_EXTRA_FIELDS | {
    'seo_title', 'seo_description', 'alt', 'image_alt', 'placeholder', 'question', 'answer', 'text',
    'og_title', 'og_description', 'twitter_title', 'twitter_description', 'og_image_alt',
    'excerpt', 'content_html', 'body_html', 'html',
    'intro', 'footer', 'business_heading', 'individual_heading', 'body_secondary', 'image_badge', 'privacy_notice',
    'alt_text', 'empty_heading', 'empty_body', 'empty_message', 'success_message', 'error_message', 'helper_text', 'caption', 'tooltip',
}
# Never descend into identifiers, commerce data, schema or translation storage.
PROTECTED = {'i18n', 'schema', 'structured_data', 'event_display', 'fixture_pricing',
    'id', 'key', 'slug', 'url', 'href', 'image_url', 'customer_name', 'booking_reference',
    'price', 'amount', 'currency', 'source', 'entity_id', 'entity_type'}
LABEL_CONTAINERS = {'facts', 'bullets', 'highlights', 'labels', 'ui_labels', 'mega_column_labels', 'messages', 'placeholders', 'ui', 'columns', 'headers', 'cells', 'tabs'}
EXTRA_TRANSLATION = 'display_extra'
EMPTY_FIELDS = 'empty_fields'


def display_paths(value, path=(), labels=False):
    """Only explicit display text; never expose arbitrary JSON to the editor."""
    if isinstance(value, dict):
        for key, child in value.items():
            if key in PROTECTED or is_form_field_name(value, key) or is_protected(key) or key.endswith(('_id', '_url', '_href', '_slug')):
                continue
            current = (*path, key)
            if isinstance(child, str) and (labels or key in DISPLAY_FIELDS or key.endswith(('_label', '_placeholder', '_message'))):
                yield current, child
            elif isinstance(child, (dict, list)):
                yield from display_paths(child, current, labels or key in LABEL_CONTAINERS or is_table_text(value, key) or (value.get('type') in {'table', 'list'} and key in {'rows', 'items'}))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            if isinstance(child, (dict, list)):
                yield from display_paths(child, (*path, index), labels)
            elif isinstance(child, str) and labels:
                yield (*path, index), child


def path_key(path):
    return json.dumps(path, ensure_ascii=False, separators=(',', ':'))


def set_path(value, path, text):
    node = value
    for part in path[:-1]: node = node[part]
    node[path[-1]] = text


def get_path(value, path):
    try:
        for part in path: value = value[part]
        return value if isinstance(value, str) else None
    except (KeyError, IndexError, TypeError): return None


def decode_extra(value):
    if not value: return {}
    try:
        result = json.loads(value or '{}')
        return result if isinstance(result, dict) else {}
    except (ValueError, TypeError): return {}


def cleared_fields(translations, object_type, object_id):
    raw = (translations or {}).get((object_type, str(object_id), EMPTY_FIELDS))
    if not raw: return set()
    try:
        value = json.loads(raw)
        return {field for field in value if isinstance(field, str)} if isinstance(value, list) else set()
    except (TypeError, ValueError): return set()


def apply_display_extra(extra, translated):
    if not translated: return extra
    result = deepcopy(extra)
    for path, _ in display_paths(extra):
        text = translated.get(path_key(path))
        if isinstance(text, str): set_path(result, path, text)
    return result


def translation_state(rows):
    specs = {}
    for kind, pk in rows: specs.setdefault(OBJECT_TYPES[kind], []).append(pk)
    return fetch_translation_maps(specs, 'ar')


def version(rows, translations):
    values = sorted((list(key), value) for key, value in translations.items())
    return sha256((fingerprint(rows) + json.dumps(values, ensure_ascii=False)).encode()).hexdigest()


def editable_extra(row):
    extra = deepcopy(getattr(row, 'extra', {}) or {})
    if isinstance(row, SitePage):
        from cms.services import _with_default_ui_labels
        extra = _with_default_ui_labels(row, extra)
    return extra


def fields_for(kind, row, translations, names):
    object_type = OBJECT_TYPES[kind]
    pk = str(row.pk)
    extra = editable_extra(row)
    legacy = locale_block(extra, 'ar')
    nested = decode_extra(translations.get((object_type, pk, EXTRA_TRANSLATION)))
    output = []
    def add(field, english, arabic, origin, path=None):
        from cms.public_arabic_audit import needs_arabic
        missing = bool(english.strip() and not (arabic or '').strip() and needs_arabic(english))
        output.append({'field': field, 'path': path, 'english': english, 'arabic': arabic or '',
                       'missing_arabic': missing,
                       'origin': origin if arabic else ('Missing Arabic' if missing else 'Shared text' if english.strip() else 'Optional'),
                       'label': ' / '.join(str(p).replace('_', ' ').capitalize() for p in path) if path else field.replace('_', ' ').capitalize()})
    for field in row._meta.concrete_fields:
        if field.name not in DISPLAY_FIELDS or not isinstance(getattr(row, field.name), str): continue
        en = getattr(row, field.name)
        direct = translations.get((object_type, pk, field.name))
        ar = direct if (direct and direct.strip()) or field.name in cleared_fields(translations, object_type, pk) else legacy.get(field.name) or resolve_catalog_name(en, names)
        add(field.name, en, ar, 'Saved Arabic' if direct else 'Existing Arabic')
    for path, en in display_paths(extra):
        direct = nested.get(path_key(path))
        legacy_ar = get_path(legacy, path)
        if len(path) == 1:
            direct = direct if direct is not None else translations.get((object_type, pk, str(path[0])))
        add('extra', en, direct if direct is not None else legacy_ar or resolve_catalog_name(en, names),
            'Saved Arabic' if direct else 'Existing Arabic', path)
    return output


class BilingualForm(forms.Form):
    revision = forms.CharField(widget=forms.HiddenInput)
    reason = forms.CharField(max_length=500, label='Reason for change', widget=forms.TextInput(attrs={'class': 'input'}))
    accept_warnings = forms.BooleanField(required=False, label='I reviewed the content, including any literal prices or seasons.')

    def __init__(self, *args, entries, revision, **kwargs):
        super().__init__(*args, **kwargs)
        self.entries = entries
        self.initial['revision'] = revision
        self.pairs = []
        for index, entry in enumerate(entries):
            for language, value in [('en', entry['english']), ('ar', entry['arabic'])]:
                name = f'{language}_{index}'
                self.fields[name] = forms.CharField(required=False, strip=False,
                    label=f"{entry['label']} ({language.upper()})",
                    widget=forms.Textarea(attrs={'class': 'input', 'rows': 3 if len(value) < 150 else 6,
                                                 'lang': language, 'dir': 'rtl' if language == 'ar' else 'ltr'}))
                self.initial[name] = value
            self.pairs.append({**entry, 'en': self[f'en_{index}'], 'ar': self[f'ar_{index}']})

    def clean(self):
        cleaned = super().clean()
        for index, entry in enumerate(self.entries):
            en, ar = cleaned.get(f'en_{index}', ''), cleaned.get(f'ar_{index}', '')
            for language, value, original in [('en', en, entry['english']), ('ar', ar, entry['arabic'])]:
                if value == original: continue
                try: validate_value(TOKEN.sub('', value))
                except EditorialError as exc: self.add_error(f'{language}_{index}', str(exc))
            if ar and (ar != entry['arabic'] or en != entry['english']):
                if sorted(TOKEN.findall(en)) != sorted(TOKEN.findall(ar)):
                    self.add_error(f'ar_{index}', 'Keep the same placeholders as English.')
                urls = r"https?://[^\s<>\"']+"
                if sorted(re.findall(urls, en)) != sorted(re.findall(urls, ar)):
                    self.add_error(f'ar_{index}', 'Keep the same URLs as English.')
                old, new = ProtectedHTML(), ProtectedHTML()
                old.feed(en); new.feed(ar)
                if old.protected != new.protected:
                    self.add_error(f'ar_{index}', 'Keep the same HTML structure, links and image references as English.')
        return cleaned


@transaction.atomic
def save_bilingual(page_id, object_key, actor, form, *, invalidate_cache=True):
    authorise(actor)
    page = SitePage.objects.select_for_update().get(pk=page_id)
    rows = page_rows(page, lock=True)
    translations = translation_state(rows)
    if version(rows, translations) != form.cleaned_data['revision']:
        raise EditorialError('Content changed while you were editing. Reload this page before saving; your submitted text is shown below.')
    row = rows.get(object_key)
    if row is None: raise EditorialError('This content no longer belongs to the selected page.')
    kind, pk = object_key
    object_type = OBJECT_TYPES[kind]
    original_extra = editable_extra(row)
    extra = deepcopy(original_extra)
    nested = decode_extra(translations.get((object_type, pk, EXTRA_TRANSLATION)))
    empty_fields = cleared_fields(translations, object_type, pk)
    changes, arabic_changes = [], []
    for index, entry in enumerate(form.entries):
        en, ar = form.cleaned_data[f'en_{index}'], form.cleaned_data[f'ar_{index}']
        if en != entry['english']:
            if entry['path'] is not None: set_path(extra, entry['path'], en)
            else: changes.append({'object_type': kind, 'object_id': pk, 'field': entry['field'], 'value': en})
        if ar != entry['arabic']:
            # An explicitly cleared translation suppresses legacy fallbacks for this field.
            if entry['path'] is not None:
                nested[path_key(entry['path'])] = ar
            else:
                if not ar: empty_fields.add(entry['field'])
                else: empty_fields.discard(entry['field'])
                LocaleString.objects.update_or_create(object_type=object_type, object_id=pk,
                    field_name=entry['field'], locale='ar', defaults={'value': ar})
            arabic_changes.append({'field': entry['label'], 'before': entry['arabic'], 'after': ar})
    if extra != original_extra: changes.append({'object_type': kind, 'object_id': pk, 'field': 'extra', 'value': extra})
    if changes:
        revision = create_revision(page_id, actor, fingerprint(rows), changes, form.cleaned_data['reason'])
        publish_revisions([revision.pk], actor, accept_warnings=form.cleaned_data['accept_warnings'])
    if arabic_changes:
        literals = literal_arabic_pairs(change['after'] for change in arabic_changes)
        if literals:
            save_arabic_seed_shared(actor, literals)
        LocaleString.objects.update_or_create(object_type=object_type, object_id=pk,
            field_name=EMPTY_FIELDS, locale='ar', defaults={'value': json.dumps(sorted(empty_fields))})
        LocaleString.objects.update_or_create(object_type=object_type, object_id=pk,
            field_name=EXTRA_TRANSLATION, locale='ar', defaults={'value': json.dumps(nested, ensure_ascii=False)})
        PageLocaleRelease.objects.filter(page_id=page_id, locale='ar').update(status='stale')
        SEOChange.objects.create(page_id=page_id, actor_id=str(actor.pk), source='bilingual-editor',
            before_revision=form.cleaned_data['revision'], after_revision='', changes=arabic_changes)
        if invalidate_cache:
            from cms.cache_invalidation import storefront_page_scope
            scope = storefront_page_scope(page)
            transaction.on_commit(lambda: bump_public_cache(scope))
    return bool(changes or arabic_changes)


@transaction.atomic
def save_arabic_seed_page(page_id, actor, revision, forms, *, repair_incomplete=False, source_pairs=None):
    """Persist validated Arabic-only forms with one lock/read/write batch per page.

    Existing editor saves use the same page lock. The fingerprint prevents importing
    stale source text. Complete translations and explicit blanks are never overwritten;
    repairing Latin prose requires an explicit option and a complete replacement.
    """
    from django.db.models import Q
    from django.utils import timezone
    from cms.models import CMSWriteAudit
    from cms.write_audit import snapshot

    authorise(actor)
    page = SitePage.objects.select_for_update().get(pk=page_id)
    rows = page_rows(page, lock=True)
    predicate = Q(pk__in=[])
    grouped_ids = {}
    for kind, pk in rows:
        grouped_ids.setdefault(OBJECT_TYPES[kind], []).append(pk)
    for object_type, ids in grouped_ids.items():
        predicate |= Q(object_type=object_type, object_id__in=ids)
    records = {(r.object_type, r.object_id, r.field_name): r for r in
               LocaleString.objects.select_for_update().filter(predicate, locale='ar')}
    translations = {key: r.value for key, r in records.items()}
    if version(rows, translations) != revision:
        raise EditorialError('Content changed during the import. Rerun to use the latest source.')
    pending, changes = {}, []
    for object_key, form in forms:
        if object_key not in rows or not form.is_valid():
            raise EditorialError('Invalid Arabic import form.')
        kind, pk = object_key
        object_type = OBJECT_TYPES[kind]
        nested = decode_extra(translations.get((object_type, pk, EXTRA_TRANSLATION)))
        nested_changed = False
        for index, entry in enumerate(form.entries):
            english, arabic = form.cleaned_data[f'en_{index}'], form.cleaned_data[f'ar_{index}']
            if english != entry['english']:
                raise EditorialError('The Arabic seed cannot modify English content.')
            if arabic == entry['arabic']:
                continue
            from cms.public_arabic_audit import needs_arabic, is_bracket_slot
            restoring_identifier = is_bracket_slot(english) and arabic == english
            repairing = repair_incomplete and (
                (needs_arabic(entry['arabic']) and not needs_arabic(arabic)) or restoring_identifier)
            from cms.management.commands.import_legacy_arabic import normalize_copy
            restoring_source = bool(source_pairs and source_pairs.get(normalize_copy(english)) == arabic)
            if (entry['arabic'].strip() and not repairing and not restoring_source) or not arabic.strip():
                raise EditorialError('The Arabic seed only fills missing translations unless repairing incomplete Arabic.')
            from cms.translation_review import translation_qa
            source = {'object_type': object_type, 'object_id': str(pk), 'field': entry['field'], 'value': english}
            if translation_qa([source], [{**source, 'value': arabic}])['errors']:
                raise EditorialError('Arabic seed failed structural validation.')
            if entry['path'] is None:
                if entry['field'] in cleared_fields(translations, object_type, pk):
                    raise EditorialError('The Arabic seed cannot replace an intentionally blank field.')
                pending[(object_type, pk, entry['field'])] = arabic
            else:
                key = path_key(entry['path'])
                if key in nested and nested[key] == '':
                    raise EditorialError('The Arabic seed cannot replace an intentionally blank field.')
                nested[key] = arabic
                nested_changed = True
            changes.append({'object_type': object_type, 'object_id': pk,
                            'field': entry['field'], 'path': entry['path'],
                            'before': entry['arabic'], 'after': arabic})
        if nested_changed:
            pending[(object_type, pk, EXTRA_TRANSLATION)] = json.dumps(nested, ensure_ascii=False)
    if not changes:
        return 0
    created, updated, audit = [], [], []
    now = timezone.now()
    for key, value in pending.items():
        record = records.get(key)
        before = snapshot(record) if record else {}
        if record is None:
            record = LocaleString(object_type=key[0], object_id=key[1], field_name=key[2], locale='ar', value=value)
            created.append(record)
        else:
            record.value = value
            record.updated_at = now
            updated.append(record)
        # Logical identity remains available even on MySQL versions without RETURNING.
        audit.append((key, before, record))
    LocaleString.objects.bulk_create(created, batch_size=500)
    LocaleString.objects.bulk_update(updated, ['value', 'updated_at'], batch_size=500)
    ids = {
        (kind, pk, field): record_id for kind, pk, field, record_id in
        LocaleString.objects.filter(predicate, locale='ar').values_list('object_type', 'object_id', 'field_name', 'pk')}
    journals = []
    for key, before, record in audit:
        record.pk = ids[key]
        after = snapshot(record)
        journals.append(CMSWriteAudit(object_type='cms.localestring', object_id=str(record.pk),
            actor_id=str(actor.pk), source='fill_missing_arabic', action='update' if before else 'create',
            changes=[{'field': field, 'before': before.get(field), 'after': after.get(field)}
                     for field in sorted(before.keys() | after.keys()) if before.get(field) != after.get(field)]))
    CMSWriteAudit.objects.bulk_create(journals, batch_size=500)
    PageLocaleRelease.objects.filter(page_id=page_id, locale='ar').update(status='stale')
    SEOChange.objects.create(page_id=page_id, actor_id=str(actor.pk), source='bilingual-editor',
        before_revision=revision, after_revision='', changes=changes)
    literals = literal_arabic_pairs(change['after'] for change in changes)
    if literals:
        save_arabic_seed_shared(actor, literals)
    return len(changes)


def literal_arabic_pairs(values):
    """Mark explicitly saved mixed-script Arabic as authoritative display copy."""
    values = set(values)
    from cms.arabic_display import translate_html_text
    for value in list(values):
        if re.search(r'<[A-Za-z][^>]*>', value):
            translate_html_text(value, lambda text: (values.add(text), text)[1])
    return [(('cms.arabic_literal', sha256(value.encode()).hexdigest()), '1')
            for value in values if re.search('[A-Za-z]', value) and re.search('[\u0600-\u06ff]', value)]


@transaction.atomic
def save_arabic_seed_shared(actor, values, *, repair_incomplete=False, overwrite_verified=False, progress=None):
    """Insert portable display/name translations; optionally repair incomplete Arabic."""
    from cms.models import CMSWriteAudit
    from cms.write_audit import snapshot
    authorise(actor)
    applied = 0
    values = list(values)
    for start in range(0, len(values), 500):
        batch = values[start:start + 500]
        with transaction.atomic():
            from django.db.models import Q
            predicate = Q(pk__in=[])
            for kind in {key[0] for key, value in batch}:
                predicate |= Q(object_type=kind, object_id__in=[key[1] for key, value in batch if key[0] == kind])
            existing = {(row.object_type, row.object_id): row for row in
                        LocaleString.objects.select_for_update().filter(predicate, locale='ar', field_name='label')}
            rows = [LocaleString(object_type=key[0], object_id=key[1], field_name='label', locale='ar', value=value)
                    for key, value in batch if key not in existing]
            repaired = {}
            if repair_incomplete or overwrite_verified:
                from cms.public_arabic_audit import needs_arabic
                from django.utils import timezone
                for key, value in batch:
                    record = existing.get(key)
                    if record and record.value.strip() and record.value != value and (overwrite_verified or (needs_arabic(record.value) and not needs_arabic(value))):
                        repaired[key] = snapshot(record)
                        record.value = value
                        record.updated_at = timezone.now()
                LocaleString.objects.bulk_update([existing[key] for key in repaired], ['value', 'updated_at'], batch_size=500)
            LocaleString.objects.bulk_create(rows, batch_size=500)
            created = {(row.object_type, row.object_id) for row in rows}
            saved = LocaleString.objects.filter(predicate, locale='ar', field_name='label')
            journals = []
            for row in saved:
                key = (row.object_type, row.object_id)
                if key not in created and key not in repaired:
                    continue
                before = repaired.get(key, {})
                journals.append(CMSWriteAudit(object_type='cms.localestring', object_id=str(row.pk),
                    actor_id=str(actor.pk), source='fill_missing_arabic', action='update' if key in repaired else 'create',
                    changes=[{'field': field, 'before': before.get(field), 'after': value}
                             for field, value in snapshot(row).items() if before.get(field) != value]))
            CMSWriteAudit.objects.bulk_create(journals, batch_size=500)
            applied += len(rows) + len(repaired)
        if progress:
            progress(min(start + 500, len(values)), len(values))
    return applied
