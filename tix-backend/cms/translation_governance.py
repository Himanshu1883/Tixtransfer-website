"""Conservative local budget reservations, tier configuration and usage evidence."""
import json
import os
import re
from decimal import Decimal, InvalidOperation
from django.utils import timezone
from django.db import transaction
from cms.editorial import EditorialError
from cms.models import SEOChange, PageSection, SectionItem


def tier_model(tier, default):
    try:
        models = json.loads(os.getenv('CMS_TRANSLATION_TIER_MODELS_JSON', '{}'))
        model = models.get(tier, default)
    except (ValueError, AttributeError):
        raise EditorialError('Configure tier models as a JSON object.')
    if not isinstance(model, str) or not re.search(r'-\d{4}-\d{2}-\d{2}$', model):
        raise EditorialError('Use a dated model snapshot for every enabled translation tier.')
    return model


def daily_usage():
    reserved = used = 0
    costs = Decimal('0'); unpriced = 0
    for row in SEOChange.objects.filter(source__in=('translation-request','translation-usage'), created_at__date=timezone.now().date()).only('source','changes'):
        for entry in row.changes:
            if row.source == 'translation-request':
                reserved += int(entry.get('reserved_tokens', 0))
            else:
                used += int(entry.get('input_tokens', 0)) + int(entry.get('output_tokens', 0))
                if entry.get('estimated_cost_usd') is None: unpriced += 1
                else: costs += Decimal(str(entry['estimated_cost_usd']))
    try:
        limit = int(os.getenv('CMS_TRANSLATION_DAILY_TOKEN_LIMIT','100000'))
    except ValueError:
        raise EditorialError('Daily translation token limit must be a positive integer.')
    if not 1 <= limit <= 100_000_000:
        raise EditorialError('Daily translation token limit must be between 1 and 100000000.')
    return {'reserved_tokens':reserved,'reported_tokens':used,'token_limit':limit,
            'estimated_cost_usd':str(costs),'unpriced_requests':unpriced}


def reservation(source, instructions, schema):
    # UTF-8 bytes + overhead is intentionally conservative; do not infer tokens
    # from character counts. Failed requests retain the reservation for this day.
    amount = len(source.encode()) + len(instructions.encode()) + len(json.dumps(schema).encode()) + 16000 + 4096
    state = daily_usage()
    if state['reserved_tokens'] + amount > state['token_limit']:
        raise EditorialError('Daily translation token budget reached; this job remains queued.')
    return amount


def require_unprotected_source(job):
    protected = ('guarantee', 'delivery', 'legal', 'fees', 'privacy', 'terms-and-conditions', 'refund-policy')
    if any(term in job.page.slug.lower() for term in protected):
        raise EditorialError('Protected policy wording requires approved bilingual trust blocks or manual review; it is never sent to the model.')
    identities = {row['object_id'] for row in job.source if row['object_type'] == 'cms.page_section'}
    item_ids = [row['object_id'] for row in job.source if row['object_type'] == 'cms.section_item']
    identities.update(SectionItem.objects.filter(pk__in=item_ids).values_list('section_id', flat=True))
    for section in PageSection.objects.filter(pk__in=identities).only('key','extra'):
        if (section.extra or {}).get('trust_block_key') or any(term in section.key.lower() for term in protected):
            raise EditorialError('Protected policy wording requires approved bilingual trust blocks or manual review; it is never sent to the model.')


def usage_evidence(payload, model):
    usage = payload.get('usage') if isinstance(payload, dict) else None
    valid = isinstance(usage, dict) and all(type(usage.get(key)) is int and usage[key] >= 0 for key in ('input_tokens','output_tokens'))
    result = {'model':model, 'input_tokens':usage['input_tokens'] if valid else 0,
              'output_tokens':usage['output_tokens'] if valid else 0,
              'usage_reported':valid, 'estimated_cost_usd':None}
    if usage and not valid:
        result['usage_error'] = 'Provider usage was invalid; cost is unknown.'
    try:
        rates=json.loads(os.getenv('CMS_TRANSLATION_PRICES_JSON','{}')).get(model)
        if rates and valid:
            incoming,outgoing=Decimal(str(rates['input'])),Decimal(str(rates['output']))
            if not incoming.is_finite() or not outgoing.is_finite() or min(incoming,outgoing)<0: raise ValueError
            result['estimated_cost_usd']=str((incoming*result['input_tokens']+outgoing*result['output_tokens'])/Decimal(1000000))
    except (ValueError,KeyError,TypeError,AttributeError,InvalidOperation):
        # Never pretend that an unknown rate is free.
        result['pricing_error']='Configure valid per-million token prices for this model.'
    return result


@transaction.atomic
def approve_glossary(actor, terms, expected_version, reason):
    from django.db import transaction
    from cms.editorial import authorise, validate_value
    from cms.models import TranslationGlossary, CMSWriteAudit
    authorise(actor)
    if not isinstance(terms, dict) or not 1 <= len(terms) <= 2000:
        raise EditorialError('Provide 1–2000 English-to-Arabic terms as a JSON object.')
    if any(not isinstance(k, str) or not isinstance(v, str) or not k.strip() or not v.strip()
           or len(k) > 200 or len(v) > 500 for k, v in terms.items()):
        raise EditorialError('Terms must be non-empty strings (English up to 200, Arabic up to 500 characters).')
    validate_value(terms)
    if not reason.strip() or len(reason) > 500:
        raise EditorialError('Record the reason for this reviewed glossary version (up to 500 characters).')
    TranslationGlossary.objects.get_or_create(locale='ar')
    row = TranslationGlossary.objects.select_for_update().get(locale='ar')
    if str(row.version) != str(expected_version):
        raise EditorialError('The glossary changed. Reload and review the latest version.')
    before = row.terms
    row.terms = terms; row.version += 1; row.reviewer_id = str(actor.pk); row.reviewed_at = timezone.now()
    row.save()
    CMSWriteAudit.objects.create(object_type='cms.translationglossary', object_id='ar', actor_id=str(actor.pk),
        source='translation-glossary', action='approve', changes=[{'field':'terms', 'before':before,
        'after':terms, 'version':row.version, 'reason':reason}])
    return row


def glossary_configuration(fallback_terms, fallback_version):
    from cms.models import TranslationGlossary
    row = TranslationGlossary.objects.filter(locale='ar', version__gt=0).first()
    return (row.terms, 'approved-' + str(row.version)) if row else (fallback_terms, fallback_version)
