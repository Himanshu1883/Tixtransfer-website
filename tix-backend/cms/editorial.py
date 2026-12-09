"""Draft and bulk publication over existing CMS rows. No commerce writes."""
from copy import deepcopy
from hashlib import sha256
import csv
import io
import json
import re
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from api.models import User
from cms.models import (EditorialRevision, SitePage, PageSection, SectionItem,
                        NavMenu, NavItem, SEOChange, TranslationReview)
from cms.public_cache import bump_public_cache
from cms.rich_text import sanitize_blog_html

MODELS = {'page': SitePage, 'section': PageSection, 'item': SectionItem, 'menu': NavMenu, 'nav_item': NavItem}
IMMUTABLE = {'id', 'created_at', 'updated_at', 'page_type', 'slug', 'key'}
CSV_COLUMNS = ['page_id', 'locale', 'base_revision', 'object_type', 'object_id', 'field', 'value_json']
CLEAR = '__CLEAR__'


class EditorialError(ValueError):
    pass


def authorise(actor):
    current = User.objects.filter(pk=getattr(actor, "pk", None), is_active=True,
                                  role__in=(User.ROLE_ADMIN, User.ROLE_MARKETING)).first()
    if current is None:
        raise EditorialError('Your current role cannot publish CMS changes.')
    return current


def page_rows(page, lock=False):
    queries = {
        'section': PageSection.objects.filter(page=page),
        'item': SectionItem.objects.filter(section__page=page).select_related('section'),
        'menu': NavMenu.objects.filter(page=page),
        'nav_item': NavItem.objects.filter(menu__page=page),
    }
    rows = {('page', str(page.pk)): page}
    for kind, query in queries.items():
        query = query.order_by('pk')
        if lock:
            query = query.select_for_update()
        rows.update({(kind, str(row.pk)): row for row in query})
    return rows


def fingerprint(rows):
    state = [[kind, pk, {f.attname: getattr(row, f.attname) for f in row._meta.concrete_fields}]
             for (kind, pk), row in sorted(rows.items())]
    return sha256(json.dumps(state, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def editable_fields(row):
    return [field.name for field in row._meta.concrete_fields
            if not field.is_relation and not field.primary_key and field.name not in IMMUTABLE]


def validate_value(value):
    if isinstance(value, dict):
        for child in value.values():
            validate_value(child)
    elif isinstance(value, list):
        for child in value:
            validate_value(child)
    elif isinstance(value, str):
        if re.search(r'<\s*(script|iframe|object|embed)|\son\w+\s*=|(?:javascript|vbscript)\s*:', value, re.I):
            raise EditorialError('Executable HTML or unsafe links are not permitted.')
        if re.search(r'\{\{[^}]+\}\}|\{%.*?%\}', value):
            raise EditorialError('Unresolved template tokens must be resolved before publication.')


def prepare_changes(rows, changes):
    if not isinstance(changes, list) or not changes or len(changes) > 5000:
        raise EditorialError('Provide between 1 and 5,000 field changes.')
    copies = {key: deepcopy(row) for key, row in rows.items()}
    seen, output, warnings = set(), [], []
    for change in changes:
        if not isinstance(change, dict):
            raise EditorialError('Each change must be an object.')
        kind, pk, field = change.get('object_type'), str(change.get('object_id', '')), change.get('field')
        row = copies.get((kind, pk))
        if row is None or field not in editable_fields(row):
            raise EditorialError('Unknown, foreign or protected field. Route identifiers use the existing route editor.')
        identity = (kind, pk, field)
        if identity in seen:
            raise EditorialError('A field may appear only once in a revision.')
        seen.add(identity)
        value = change.get('value')
        validate_value(value)
        model_field = row._meta.get_field(field)
        if model_field.get_internal_type() == 'BooleanField' and not isinstance(value, bool):
            raise EditorialError(f'{field} must be a JSON boolean.')
        if field == 'extra' and not isinstance(value, dict):
            raise EditorialError('Extra content must be a JSON object.')
        if isinstance(value, str) and field in ('body', 'content_html') and '<' in value:
            safe = sanitize_blog_html(value)
            if safe != value:
                warnings.append(f'{kind}:{pk}.{field}: unsupported HTML was sanitised; review the saved draft.')
            value = safe
        from cms.content_health import current_copy
        if isinstance(value, str) and re.search(r'[£€$]\s*\d|\b(?:GBP|EUR|USD|AED)\s*\d|\b20\d{2}[/-]\d{2,4}\b', current_copy(value)):
            warnings.append(f'{kind}:{pk}.{field}: review literal price or season; use catalogue modules for current values.')
        before = deepcopy(getattr(rows[(kind, pk)], field))
        try:
            value = model_field.clean(value, row)
        except ValidationError as exc:
            raise EditorialError('; '.join(exc.messages)) from exc
        setattr(row, field, value)
        if before != value:
            output.append({'object_type': kind, 'object_id': pk, 'field': field,
                           'before': before, 'value': value})
    page = next(row for (kind, _), row in copies.items() if kind == 'page')
    if page.is_published and not (page.seo_title or page.title).strip():
        raise EditorialError('Published pages need a title.')
    touched_keys = {(c['object_type'], c['object_id']) for c in output}
    for (kind, pk), row in copies.items():
        if (kind, pk) in touched_keys:
            try:
                row.full_clean()
            except ValidationError as exc:
                raise EditorialError('; '.join(exc.messages)) from exc
    return output, list(dict.fromkeys(warnings))


@transaction.atomic
def create_revision(page_id, actor, base_revision, changes, reason, locale='en', *, skip_unchanged=False):
    authorise(actor)
    if locale != 'en':
        raise EditorialError('Use translation review for non-English content; source identifiers and URLs stay unchanged.')
    if not reason or not str(reason).strip():
        raise EditorialError('Describe the reason for this change.')
    page = SitePage.objects.select_for_update().get(pk=page_id)
    rows = page_rows(page, lock=True)
    if base_revision != fingerprint(rows):
        raise EditorialError('Content changed after export. Reload and review the current version.')
    prepared, warnings = prepare_changes(rows, changes)
    if not prepared:
        if skip_unchanged:
            return None
        raise EditorialError('No changed fields were supplied.')
    revision = EditorialRevision.objects.create(page=page, locale=locale, actor_id=str(actor.pk),
        base_revision=base_revision, changes=prepared, reason=str(reason)[:500],
        validation={'errors': [], 'warnings': warnings, 'validator_version': 'editorial-v1'})
    audit(revision, actor, 'draft_created')
    return revision


def audit(revision, actor, action):
    SEOChange.objects.create(page_id=revision.page_id, actor_id=str(actor.pk),
        before_revision=revision.base_revision, after_revision=revision.base_revision,
        source=f'editorial:{action}', changes=[{'field': 'revision', 'before': None,
            'after': {'id': revision.pk, 'state': revision.status, 'reason': revision.reason}}])


@transaction.atomic
def publish_revisions(ids, actor, accept_warnings=False, auto_restore=True):
    authorise(actor)
    if not ids or len(ids) > 5000:
        raise EditorialError('Select between 1 and 5,000 revisions.')
    revisions = list(EditorialRevision.objects.select_for_update().filter(pk__in=ids).order_by('page_id', 'pk'))
    if len(revisions) != len(set(ids)):
        raise EditorialError('A revision is missing.')
    active = [r for r in revisions if r.status not in ('published', 'verified')]
    if len({r.page_id for r in active}) != len(active):
        raise EditorialError('A batch can publish only one revision for each page.')
    prepared = []
    for revision in active:
        if revision.status not in ('draft', 'scheduled'):
            raise EditorialError(f'Revision {revision.pk} cannot be published in its current state.')
        page = SitePage.objects.select_for_update().get(pk=revision.page_id)
        rows = page_rows(page, lock=True)
        if fingerprint(rows) != revision.base_revision:
            raise EditorialError(f'Revision {revision.pk} conflicts with a newer edit. Nothing was published.')
        changes, warnings = prepare_changes(rows, revision.changes)
        if warnings and not accept_warnings:
            raise EditorialError('Review and explicitly accept the recorded warnings before publishing.')
        prepared.append((revision, rows, changes))
    for revision, rows, changes in prepared:
        touched = {}
        for change in changes:
            key = (change['object_type'], change['object_id'])
            setattr(rows[key], change['field'], deepcopy(change['value']))
            touched.setdefault(key, []).append(change['field'])
        for key, fields in touched.items():
            rows[key].save(update_fields=[*fields, 'updated_at'])
        revision.status = 'published'
        revision.published_at = timezone.now()
        revision.published_by = str(actor.pk)
        revision.validation = {**revision.validation, 'accepted_warnings': bool(accept_warnings),
                           'scheduled_by': str(actor.pk)}
        revision.save(update_fields=['status', 'published_at', 'published_by', 'validation', 'updated_at'])
        from cms.delivery import queue_delivery_check
        queue_delivery_check(revision, fingerprint(rows), auto_restore=auto_restore)
        SEOChange.objects.create(page_id=revision.page_id, actor_id=str(actor.pk),
            before_revision=revision.base_revision, after_revision=fingerprint(rows), source=f'publish:{revision.pk}',
            changes=[{'field': f"{c['object_type']}.{c['object_id']}.{c['field']}",
                      'before': c['before'], 'after': c['value']} for c in changes])
        from cms.content_dates import substantive_changes
        from cms.translation_review import queue_translation, FIELDS
        content_changes = substantive_changes(changes)
        if revision.locale == 'en' and any(c['field'] in FIELDS or c['field']=='extra' for c in content_changes):
            TranslationReview.objects.filter(page_id=revision.page_id, status='published').update(status='stale')
            from cms.models import PageLocaleRelease
            PageLocaleRelease.objects.filter(page_id=revision.page_id).update(status='stale')
            queue_translation(revision.page_id,actor)
        elif not content_changes:
            from cms.models import PageLocaleRelease
            PageLocaleRelease.objects.filter(page_id=revision.page_id, status='published',
                source_revision=revision.base_revision).update(source_revision=fingerprint(rows))
    if prepared:
        transaction.on_commit(bump_public_cache)
    return revisions


@transaction.atomic
def restore_revision(revision_id, actor):
    authorise(actor)
    revision = EditorialRevision.objects.select_for_update().get(pk=revision_id)
    if revision.status not in ('published', 'verified'):
        raise EditorialError('Only published revisions can be restored.')
    page = SitePage.objects.select_for_update().get(pk=revision.page_id)
    rows = page_rows(page, lock=True)
    changes = []
    for change in revision.changes:
        row = rows.get((change['object_type'], change['object_id']))
        if row is None or getattr(row, change['field']) != change['value']:
            raise EditorialError('A later edit conflicts with this restoration. Nothing was changed.')
        changes.append({**change, 'value': change['before']})
    restored = create_revision(page.pk, actor, fingerprint(rows), changes, f'Restore fields before revision {revision.pk}')
    publish_revisions([restored.pk], actor, accept_warnings=True, auto_restore=False)
    restored.refresh_from_db()
    revision.status = 'restored'
    revision.save(update_fields=['status', 'updated_at'])
    audit(revision, actor, 'restored')
    return restored


@transaction.atomic
def schedule_revision(revision_id, actor, when, accept_warnings=False):
    authorise(actor)
    revision = EditorialRevision.objects.select_for_update().get(pk=revision_id)
    if revision.status != 'draft' or timezone.is_naive(when) or when <= timezone.now():
        raise EditorialError('Schedule an unpublished draft at a future time with an explicit timezone.')
    if revision.validation.get('warnings') and not accept_warnings:
        raise EditorialError('Review and accept warnings before scheduling.')
    revision.validation = {**revision.validation, 'accepted_warnings': bool(accept_warnings),
                           'scheduled_by': str(actor.pk)}
    revision.status = 'scheduled'
    revision.scheduled_at = when
    revision.save(update_fields=['status', 'scheduled_at', 'validation', 'updated_at'])
    audit(revision, actor, 'scheduled')
    return revision


@transaction.atomic
def cancel_revision(revision_id, actor):
    authorise(actor)
    revision = EditorialRevision.objects.select_for_update().get(pk=revision_id)
    if revision.status not in ('draft', 'scheduled', 'blocked', 'paused'):
        raise EditorialError('Only pending publication can be cancelled.')
    revision.status = 'cancelled'
    revision.save(update_fields=['status', 'updated_at'])
    audit(revision, actor, 'cancelled')
    return revision


def export_rows(page):
    rows = page_rows(page)
    base = fingerprint(rows)
    for (kind, pk), row in rows.items():
        for field in editable_fields(row):
            yield [page.pk, 'en', base, kind, pk, field, json.dumps(getattr(row, field), ensure_ascii=False)]


@transaction.atomic
def import_csv(content, actor, reason):
    authorise(actor)
    reader = csv.DictReader(io.StringIO(content.lstrip('\ufeff')))
    if reader.fieldnames != CSV_COLUMNS:
        raise EditorialError('CSV columns must match the exported template exactly.')
    grouped = {}
    for index, row in enumerate(reader, 1):
        if index > 5000:
            raise EditorialError('Limit each import to 5,000 fields.')
        if row['value_json'] == '':
            continue
        try:
            page_id = int(row['page_id'])
            value = '' if row['value_json'] == CLEAR else json.loads(row['value_json'])
        except (ValueError, TypeError) as exc:
            raise EditorialError(f'Row {index} has an invalid ID or JSON value.') from exc
        key = (page_id, row['locale'], row['base_revision'])
        grouped.setdefault(key, []).append({'object_type': row['object_type'], 'object_id': row['object_id'],
                                           'field': row['field'], 'value': value})
    if len({key[0] for key in grouped}) != len(grouped):
        raise EditorialError('Each page must use one exported revision and locale.')
    revisions = []
    for (page_id, locale, base), changes in sorted(grouped.items()):
        revision = create_revision(page_id, actor, base, changes, reason, locale, skip_unchanged=True)
        if revision is not None:
            revisions.append(revision)
    return revisions


REPLACE_FIELDS={'title','seo_title','seo_description','heading','subheading','body','label','description','cta_label','href','cta_href'}

def preview_replace(page_ids, actor, needle, replacement, fields):
    authorise(actor)
    if not needle or len(needle)>2000 or len(replacement)>5000:
        raise EditorialError('Enter search text up to 2,000 characters and replacement text up to 5,000.')
    if not fields or not set(fields)<=REPLACE_FIELDS:raise EditorialError('Choose supported text fields.')
    ids=list(dict.fromkeys(page_ids))
    if not ids or len(ids)>50:raise EditorialError('Select between 1 and 50 pages for a reviewed batch.')
    pages=list(SitePage.objects.filter(pk__in=ids).order_by('pk'))
    if len(pages)!=len(ids):raise EditorialError('A selected page no longer exists.')
    result=[]
    for page in pages:
        rows=page_rows(page);changes=[]
        for (kind,pk),row in rows.items():
            for field in fields:
                value=getattr(row,field,None)
                if isinstance(value,str) and needle in value:
                    changes.append({'object_type':kind,'object_id':pk,'field':field,'value':value.replace(needle,replacement)})
        if changes:
            prepared,warnings=prepare_changes(rows,changes)
            result.append({'page_id':page.pk,'title':page.title,'base_revision':fingerprint(rows),'changes':prepared,'warnings':warnings})
    return result

@transaction.atomic
def apply_replace_preview(preview,actor,reason):
    authorise(actor)
    if not isinstance(preview,list) or not preview or len(preview)>50:raise EditorialError('Preview a non-empty batch first.')
    return [create_revision(row['page_id'],actor,row['base_revision'],row['changes'],reason)
            for row in sorted(preview,key=lambda r:r['page_id'])]

@transaction.atomic
def restore_revisions(ids,actor):
    authorise(actor)
    if not ids or len(ids)>5000:raise EditorialError('Choose up to 5,000 revisions.')
    rows=list(EditorialRevision.objects.select_for_update().filter(pk__in=ids).order_by('page_id','pk'))
    if len(rows)!=len(set(ids)) or len({row.page_id for row in rows})!=len(rows):
        raise EditorialError('Select one existing revision per page.')
    # Match the normal publisher lock order. Any conflict aborts the whole batch.
    list(SitePage.objects.select_for_update().filter(pk__in=[r.page_id for r in rows]).order_by('pk'))
    return [restore_revision(row.pk,actor) for row in rows]


@transaction.atomic
def pause_revision(revision_id,actor):
    authorise(actor)
    revision=EditorialRevision.objects.select_for_update().get(pk=revision_id)
    if revision.status!='scheduled':raise EditorialError('Only scheduled revisions can be paused.')
    revision.status='paused';revision.save(update_fields=['status','updated_at']);audit(revision,actor,'paused')
    return revision

@transaction.atomic
def resume_revision(revision_id,actor):
    authorise(actor)
    revision=EditorialRevision.objects.select_for_update().get(pk=revision_id)
    if revision.status!='paused':raise EditorialError('Only paused revisions can be resumed.')
    page=SitePage.objects.select_for_update().get(pk=revision.page_id)
    if fingerprint(page_rows(page,lock=True))!=revision.base_revision:
        raise EditorialError('Content changed while paused. Review a new draft before scheduling.')
    revision.status='scheduled'
    revision.validation={**revision.validation,'scheduled_by':str(actor.pk)}
    revision.save(update_fields=['status','validation','updated_at']);audit(revision,actor,'resumed')
    return revision
