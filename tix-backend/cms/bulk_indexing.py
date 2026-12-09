"""Reviewed, atomic SEO settings changes across a frozen set of CMS pages."""
from copy import deepcopy

from django.core import signing
from django import forms
from django.db import transaction
from django.utils import timezone

from cms.editorial import EditorialError, authorise, fingerprint
from cms.models import CMSWriteAudit, SEOChange, SitePage
from cms.public_cache import bump_public_cache
from cms.seo import PAGE_DEFAULTS, seo_settings
from cms.seo_routes import PUBLIC_TYPES

SALT = 'cms.bulk-seo.actions.v2'
PREVIEW_SECONDS = 15 * 60
SOURCE = 'dashboard.seo.bulk_noindex'


# One server-side registry drives the UI, validation, previews and writes.
ACTIONS = {
    'disable_indexing': ('Indexing', 'Disable indexing', {'index': False}, 'Returns noindex and excludes these pages from the CMS sitemap.'),
    'enable_indexing': ('Indexing', 'Approve indexing', {'index': True}, 'Allows indexing for published pages with an available locale. Other eligibility rules still apply.'),
    'disable_following': ('Indexing', 'Disable following links', {'follow': False}, 'Adds nofollow to the page robots metadata.'),
    'enable_following': ('Indexing', 'Enable following links', {'follow': True}, 'Sets follow in the page robots metadata.'),
    'disable_image_indexing': ('Indexing', 'Exclude images from indexing', {'noimageindex': True}, 'Adds noimageindex to the page robots metadata.'),
    'enable_image_indexing': ('Indexing', 'Allow image indexing', {'noimageindex': False}, 'Removes the page-level noimageindex directive.'),
    'disable_search_previews': ('Search previews', 'Disable all text and video search previews', {'nosnippet': True}, 'Adds nosnippet. Existing preview limits are preserved for later use.'),
    'enable_search_previews': ('Search previews', 'Enable text and video search previews', {'nosnippet': False, 'max_snippet': -1, 'max_video_preview': -1}, 'Removes nosnippet and resets text and video limits to unlimited.'),
    'text_preview_limit': ('Search previews', 'Set maximum text snippet length', {}, 'Characters: -1 means unlimited; 0 disables text snippets. Clears nosnippet so the chosen limit takes effect.'),
    'video_preview_limit': ('Search previews', 'Set maximum video preview length', {}, 'Seconds: -1 means unlimited; 0 allows a static image only. Clears nosnippet so the chosen limit takes effect.'),
    'image_preview_none': ('Search previews', 'Disable image search previews', {'max_image_preview': 'none'}, 'Sets max-image-preview:none.'),
    'image_preview_standard': ('Search previews', 'Use standard image search previews', {'max_image_preview': 'standard'}, 'Sets max-image-preview:standard.'),
    'image_preview_large': ('Search previews', 'Allow large image search previews', {'max_image_preview': 'large'}, 'Sets max-image-preview:large.'),
    'reset_preview_limits': ('Search previews', 'Reset all search preview limits', {'nosnippet': False, 'max_snippet': -1, 'max_video_preview': -1, 'max_image_preview': 'large'}, 'Allows text and video previews without a length limit and large image previews.'),
    'include_in_sitemap': ('Sitemap', 'Include in sitemap', {'include_in_sitemap': True}, 'Includes eligible published, indexable pages in the CMS sitemap output. Does not enable indexing or publish drafts.'),
    'exclude_from_sitemap': ('Sitemap', 'Exclude from sitemap', {'include_in_sitemap': False}, 'Excludes these pages from the CMS sitemap output. This does not set noindex.'),
    'enable_schema': ('Structured data', 'Enable structured data', {'schema_enabled': True}, 'Enables CMS-generated structured data from eligible page content.'),
    'disable_schema': ('Structured data', 'Disable structured data', {'schema_enabled': False}, 'Disables the page SEO structured-data graph in the CMS response.'),
    'social_card_large': ('Social sharing', 'Use large image social cards', {'twitter_card': 'summary_large_image'}, 'Sets the X / Twitter card type to summary_large_image.'),
    'social_card_summary': ('Social sharing', 'Use summary social cards', {'twitter_card': 'summary'}, 'Sets the X / Twitter card type to summary.'),
}
VALUE_ACTIONS = {'text_preview_limit': ('max_snippet', 'Maximum characters'),
                 'video_preview_limit': ('max_video_preview', 'Maximum seconds')}
FIELD_LABELS = {'index': 'Allow search indexing', 'follow': 'Allow following links',
    'noimageindex': 'Exclude images from indexing', 'nosnippet': 'Disable text and video previews',
    'max_snippet': 'Maximum snippet characters', 'max_video_preview': 'Maximum video seconds',
    'max_image_preview': 'Image preview size', 'include_in_sitemap': 'Include in sitemap',
    'schema_enabled': 'Generate structured data', 'twitter_card': 'Social card type'}


def action_groups():
    groups = {}
    for key, (group, label, updates, description) in ACTIONS.items():
        groups.setdefault(group, []).append({'key': key, 'label': label, 'description': description,
            'value_label': VALUE_ACTIONS.get(key, ('', ''))[1]})
    return [{'label': group, 'actions': actions} for group, actions in groups.items()]


def action_updates(operation, value=None):
    if operation not in ACTIONS:
        raise EditorialError('Choose a supported bulk SEO action.')
    updates = dict(ACTIONS[operation][2])
    if operation in VALUE_ACTIONS:
        try:
            number = forms.IntegerField(min_value=-1, max_value=2147483647).clean(value)
        except forms.ValidationError as exc:
            raise EditorialError('Enter a whole number from -1 to 2147483647 for the preview limit.') from exc
        updates.update({VALUE_ACTIONS[operation][0]: number, 'nosnippet': False})
    return updates


def indexing_settings(page):
    config = seo_settings(page.extra, PAGE_DEFAULTS)
    if not page.search_index_approved:
        config['index'] = False
    return config


def display_value(value):
    if type(value) is bool:
        return 'Yes' if value else 'No'
    if value == -1:
        return 'Unlimited (-1)'
    return str(value)


def page_revision(pages):
    return fingerprint({('page', str(page.pk)): page for page in pages})


def preview_bulk_seo(actor, pages, operation, value=None):
    authorise(actor)
    updates = action_updates(operation, value)
    pages = sorted(pages, key=lambda page: page.pk)
    if not pages or len(pages) > 5000:
        raise EditorialError('Select at least one matching page, up to 5,000 pages.')
    for page in pages:
        if not isinstance(page.extra, dict) or not isinstance(page.extra.get('seo') or {}, dict):
            raise EditorialError(f'Page {page.pk} has invalid SEO settings. Repair it before applying a bulk change.')
    changing = []
    for page in pages:
        config = indexing_settings(page)
        page.bulk_changes = [{'label': FIELD_LABELS[key], 'before': display_value(config[key]),
            'after': display_value(value)} for key, value in updates.items() if config[key] != value]
        if page.bulk_changes:
            changing.append(page)
    payload = {'actor_id': str(actor.pk), 'page_ids': [page.pk for page in pages],
               'revision': page_revision(pages), 'operation': operation,
               'value': updates.get(VALUE_ACTIONS.get(operation, ('', ''))[0])}
    return {'token': signing.dumps(payload, salt=SALT, compress=True),
            'label': ACTIONS[operation][1], 'description': ACTIONS[operation][3],
            'operation': operation,
            'total': len(pages), 'changing': len(changing), 'unchanged': len(pages) - len(changing),
            'published': sum(page.is_published for page in changing),
            'sample': changing[:25], 'has_more': len(changing) > 25}


@transaction.atomic
def apply_bulk_seo(actor, token, reason, confirmed):
    authorise(actor)
    if not confirmed:
        raise EditorialError('Confirm that you want to apply this SEO action to the reviewed pages.')
    reason = str(reason or '').strip()
    if not reason or len(reason) > 500:
        raise EditorialError('Enter a reason of 1–500 characters for the audit log.')
    try:
        payload = signing.loads(token, salt=SALT, max_age=PREVIEW_SECONDS)
    except signing.BadSignature as exc:
        raise EditorialError('The preview has expired or is invalid. Preview the selection again.') from exc
    if payload['actor_id'] != str(actor.pk):
        raise EditorialError('This preview belongs to a different user. Preview your selection again.')
    operation = payload.get('operation')
    updates = action_updates(operation, payload.get('value'))
    source = SOURCE if operation == 'disable_indexing' else 'dashboard.seo.bulk_settings'
    pages = list(SitePage.objects.select_for_update().filter(
        pk__in=payload['page_ids'], page_type__in=PUBLIC_TYPES).order_by('pk'))
    if len(pages) != len(payload['page_ids']) or page_revision(pages) != payload['revision']:
        raise EditorialError('A selected page changed or was removed. Nothing was applied. Preview the selection again.')

    changed, seo_history, audit = [], [], []
    now = timezone.now()
    for page in pages:
        config = indexing_settings(page)
        applicable = {key: value for key, value in updates.items() if config[key] != value}
        if not applicable:
            continue
        before_revision = page_revision([page])
        extra = deepcopy(page.extra or {})
        seo = extra.get('seo') or {}
        changes = [{'field': 'page.seo.' + key, 'before': seo.get(key), 'after': value,
                    'reason': reason, 'operation': operation} for key, value in applicable.items()]
        seo.update(applicable)
        extra['seo'] = seo
        page.extra = extra
        if 'index' in applicable:
            page.search_index_approved = applicable['index']
        page.updated_at = now
        changed.append(page)
        seo_history.append(SEOChange(page_id=page.pk, actor_id=str(actor.pk), source=source,
            before_revision=before_revision, after_revision=page_revision([page]), changes=changes))
        audit.append(CMSWriteAudit(object_type='cms.sitepage', object_id=str(page.pk),
            actor_id=str(actor.pk), source=source, action='update',
            changes=[{**change, 'field': change['field'].replace('page.seo.', 'extra.seo.', 1)} for change in changes]))
    if changed:
        # Batch writes avoid thousands of save callbacks. Both existing audit journals
        # are written explicitly in this transaction. These configuration changes do not change
        # editorial copy dates or invalidate approved Arabic translations.
        SitePage.objects.bulk_update(changed, ['extra', 'search_index_approved', 'updated_at'], batch_size=100)
        SEOChange.objects.bulk_create(seo_history, batch_size=100)
        CMSWriteAudit.objects.bulk_create(audit, batch_size=100)
        transaction.on_commit(bump_public_cache)
    return len(changed)


# Compatibility for existing callers of the original indexing-only service.
def preview_disable_indexing(actor, pages):
    return preview_bulk_seo(actor, pages, 'disable_indexing')


def apply_disable_indexing(actor, token, reason, confirmed):
    return apply_bulk_seo(actor, token, reason, confirmed)


@transaction.atomic
def queue_bulk_seo(actor, token, reason, confirmed):
    """Freeze a reviewed selection cheaply; the worker validates/writes one page at a time."""
    from hashlib import sha256
    from cms.models import EditorialBulkJob
    from cms.bulk_jobs import journal
    from api.models import User
    authorise(actor)
    if not confirmed or not str(reason or '').strip() or len(str(reason)) > 500:
        raise EditorialError('Confirm the selection and enter a reason of 1–500 characters.')
    try:
        payload = signing.loads(token, salt=SALT, max_age=PREVIEW_SECONDS)
    except signing.BadSignature as exc:
        raise EditorialError('The preview expired. Review the selection again.') from exc
    if payload.get('actor_id') != str(actor.pk):
        raise EditorialError('Review the selection using your own account.')
    ids = payload.get('page_ids', [])
    if not ids or len(ids) > 5000:
        raise EditorialError('Select at least one matching page, up to 5,000 pages.')
    updates = action_updates(payload.get('operation'), payload.get('value'))
    # Serialize duplicate submissions for this user, without relying on process memory.
    User.objects.select_for_update().get(pk=actor.pk)
    request_key = sha256(token.encode()).hexdigest()
    existing = EditorialBulkJob.objects.filter(request_key=request_key).first()
    if existing:
        return existing
    pages = list(SitePage.objects.select_for_update().filter(pk__in=ids, page_type__in=PUBLIC_TYPES).order_by('pk'))
    if len(pages) != len(ids) or page_revision(pages) != payload.get('revision'):
        raise EditorialError('A selected page changed. Review the selection again; nothing was queued.')
    targets = [{'page_id': p.pk, 'revision': page_revision([p])} for p in pages
               if any(indexing_settings(p)[key] != value for key, value in updates.items())]
    job = EditorialBulkJob.objects.create(actor_id=str(actor.pk), reason=str(reason).strip(),
        operation='seo', state='queued' if targets else 'completed', request_key=request_key,
        plan={'operation': payload['operation'], 'updates': updates, 'targets': targets})
    journal(job, actor, 'queue', None, {'operation': payload['operation'], 'pages': len(targets), 'reason': reason})
    return job


def publish_seo_target(job, actor, target):
    """Reuse normal revisions, live verification and restoration without erasing unrelated fields."""
    from cms.editorial import create_revision, page_rows, publish_revisions
    page = SitePage.objects.select_for_update().get(pk=target['page_id'])
    if page_revision([page]) != target['revision']:
        raise EditorialError(f'Page {page.pk} changed after preview. Later edits were preserved.')
    before = indexing_settings(page)
    extra = deepcopy(page.extra or {})
    extra['seo'] = {**(extra.get('seo') or {}), **job.plan['updates']}
    rows = page_rows(page, lock=True)
    changes = [{'object_type': 'page', 'object_id': str(page.pk), 'field': 'extra', 'value': extra}]
    if 'index' in job.plan['updates']:
        changes.append({'object_type': 'page', 'object_id': str(page.pk), 'field': 'search_index_approved', 'value': job.plan['updates']['index']})
    revision = create_revision(page.pk, actor, fingerprint(rows), changes, job.reason)
    publish_revisions([revision.pk], actor, accept_warnings=True)
    operation = job.plan['operation']
    source = SOURCE if operation == 'disable_indexing' else 'dashboard.seo.bulk_settings'
    changes = [{'field': 'page.seo.' + key, 'before': before.get(key), 'after': value,
                'reason': job.reason, 'operation': operation} for key, value in job.plan['updates'].items()]
    SEOChange.objects.create(page_id=page.pk, actor_id=str(actor.pk), source=source,
        before_revision=target['revision'], after_revision=page_revision([SitePage.objects.get(pk=page.pk)]), changes=changes)
    CMSWriteAudit.objects.create(object_type='cms.sitepage', object_id=str(page.pk), actor_id=str(actor.pk),
        source=source, action='update', changes=changes)
    return revision
