"""Owned people and explicitly approved bilingual claims; never invented by a provider."""
from hashlib import sha256
import json
from django.db import transaction
from django.utils import timezone
from cms.editorial import authorise, EditorialError, validate_value
from cms.models import EditorialContributor, TrustContentBlock, CMSWriteAudit


def draft_fingerprint(block):
    return sha256(json.dumps([block.key, block.kind, block.draft_en, block.draft_ar,
                              block.version], ensure_ascii=False).encode()).hexdigest()


@transaction.atomic
def approve_block(identifier, actor, expected, reason):
    authorise(actor)
    block = TrustContentBlock.objects.select_for_update().get(pk=identifier)
    if not reason.strip() or len(reason) > 500:
        raise EditorialError('Enter the reason for approving this wording (up to 500 characters).')
    if draft_fingerprint(block) != expected:
        raise EditorialError('This wording changed after review. Reload and review both languages.')
    if not block.draft_en.strip() or not block.draft_ar.strip():
        raise EditorialError('English and Arabic wording are required before approval.')
    from cms.locale_release import coverage_issues
    if coverage_issues({'body': block.draft_ar}):
        raise EditorialError('Arabic wording contains untranslated text. Review it before approval.')
    validate_value(block.draft_en); validate_value(block.draft_ar)
    previous = dict(block.approved)
    block.approved = {'en': block.draft_en, 'ar': block.draft_ar}
    block.version += 1; block.approved_by = str(actor.pk); block.approved_at = timezone.now()
    block.save(update_fields=['approved', 'version', 'approved_by', 'approved_at', 'updated_at'])
    CMSWriteAudit.objects.create(object_type='cms.trustcontentblock', object_id=str(block.pk),
        actor_id=str(actor.pk), source='cms.trust_content', action='approve', changes=[
            {'field': 'approved', 'before': previous, 'after': block.approved,
             'version': block.version, 'reason': reason}])
    from cms.public_cache import bump_public_cache
    transaction.on_commit(bump_public_cache)
    return block


def page_trust(page, locale):
    """Opt-in references in page.extra.trust; never fall back to EN on Arabic output."""
    config = (page.extra or {}).get('trust') or {}
    if not isinstance(config, dict):
        return {}
    language = 'ar' if locale == 'ar' else 'en'
    result = {'author': None, 'reviewer': None, 'blocks': []}
    for role in ('author', 'reviewer'):
        identity = str(config.get(role + '_id') or '')
        person = EditorialContributor.objects.filter(pk=identity, is_active=True).first() if identity.isdigit() else None
        if person:
            bio = getattr(person, 'bio_' + language)
            if bio.strip():
                result[role] = {'id': person.pk, 'name': person.name, 'bio': bio, 'profile_url': person.profile_url}
    keys = config.get('blocks', [])
    if isinstance(keys, list):
        found = {row.key: row for row in TrustContentBlock.objects.filter(key__in=[str(key) for key in keys[:30]], version__gt=0)}
        for key in dict.fromkeys(str(key) for key in keys[:30]):
            block = found.get(key)
            if block and block.approved.get(language):
                result['blocks'].append({'key': key, 'kind': block.kind, 'version': block.version,
                    'body': block.approved[language], 'approved_at': block.approved_at.isoformat() if block.approved_at else None})
    return result


@transaction.atomic
def attach_page_trust(page_id, actor, expected_revision, keys, people):
    from cms.models import SitePage
    authorise(actor)
    page = SitePage.objects.select_for_update().get(pk=page_id)
    if page.updated_at.isoformat() != expected_revision:
        raise EditorialError('This page changed after review. Reload its references before saving.')
    if len(keys)>30 or TrustContentBlock.objects.filter(key__in=keys,version__gt=0).count()!=len(set(keys)):
        raise EditorialError('Select approved blocks only (up to 30).')
    references={'blocks':list(dict.fromkeys(keys))}
    for role in ('author','reviewer'):
        identifier=people.get(role)
        if identifier:
            person=EditorialContributor.objects.filter(pk=identifier,is_active=True).first()
            if not person: raise EditorialError('Choose an active contributor.')
            references[role+'_id']=person.pk
    page.extra={**(page.extra or {}),'trust':references}
    page.save(update_fields=['extra','updated_at'])
    return page
