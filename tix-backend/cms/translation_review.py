"""Reviewed Arabic imports. Runtime translation never calls external providers."""
from collections import Counter
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
import json
import re
import unicodedata

from django.db import transaction
from cms.editorial import authorise, page_rows, fingerprint, EditorialError, validate_value
from cms.i18n import CMS_TEXT_FIELDS
from cms.models import LocaleString, SitePage, TranslationReview, SEOChange
from cms.public_cache import bump_public_cache

OBJECT_TYPES = {'page': 'cms.site_page', 'section': 'cms.page_section', 'item': 'cms.section_item',
                'menu': 'cms.nav_menu', 'nav_item': 'cms.nav_item'}
FIELDS = CMS_TEXT_FIELDS | {'seo_title', 'seo_description'}
TOKEN = re.compile(r'\{\{.*?\}\}|\{[^{}]+\}|%\([^)]+\)[sd]|%[sd]')
NUMBERS = re.compile(r'\d+(?:[.,:/-]\d+)*')
ARABIC = re.compile(r'[\u0600-\u06ff]')


def numeric_equivalent(original, target):
    """Compare quantities, allowing digit scripts and English number words in Arabic copy."""
    def digits(value):
        return ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in unescape(value))
    if Counter(NUMBERS.findall(digits(original))) == Counter(NUMBERS.findall(digits(target))):
        return True
    def numbers(value):
        value = re.sub(r'1\s*Box\s*Office', '', unescape(value), flags=re.I)
        value = ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in value)
        return Counter(NUMBERS.findall(value))
    left, right = numbers(original), numbers(target)
    if left == right:
        return True
    if any(number not in {str(i) for i in range(11)} for number in (left - right)):
        return False
    # Source prose often spells e.g. eleven / sixteen while Arabic prints 11 / 16.
    # This never permits changing a digit already present in the English source.
    words = ('zero one two three four five six seven eight nine ten eleven twelve '
             'thirteen fourteen fifteen sixteen seventeen eighteen nineteen').split()
    available = Counter({str(i): len(re.findall(r'\b' + word + r'\b', original, re.I))
                         for i, word in enumerate(words)})
    # Arabic source dates sometimes spell a day (3 -> الثالث), and a two-day
    # pass can be written ليومين. Only borrow simple, explicit number words;
    # compound quantities remain review gaps rather than being misread as 3/13/33.
    arabic_available = Counter()
    normalized_target = re.sub(r'[\u064b-\u065f\u0670]', '', unicodedata.normalize('NFC', target))
    compound = re.search(r'عشر|ثلاث(?:ون|ين)|أربع(?:ون|ين)|خمس(?:ون|ين)|ست(?:ون|ين)|سبع(?:ون|ين)|ثمان(?:ون|ين)|تسع(?:ون|ين)|مئة|مائة|ألف|آلاف|مليون|ملايين|مليار', normalized_target)
    if left - right and not compound:
        forms = {
            '0': ('صفر',), '1': ('واحد', 'واحدة', 'الأول', 'الأولى'),
            '2': ('اثنان', 'اثنين', 'اثنتان', 'اثنتين', 'الثاني', 'الثانية', 'يومان', 'يومين', 'ليومين'),
            '3': ('ثلاث', 'ثلاثة', 'الثالث', 'الثالثة'), '4': ('أربع', 'أربعة', 'الرابع', 'الرابعة'),
            '5': ('خمس', 'خمسة', 'الخامس', 'الخامسة'), '6': ('ست', 'ستة', 'السادس', 'السادسة'),
            '7': ('سبع', 'سبعة', 'السابع', 'السابعة'), '8': ('ثمان', 'ثمانية', 'الثامن', 'الثامنة'),
            '9': ('تسع', 'تسعة', 'التاسع', 'التاسعة'), '10': ('العاشر', 'العاشرة'),
        }
        lookup = {word: number for number, variants in forms.items() for word in variants}
        for word in re.findall(r'[\u0621-\u064a]+', normalized_target):
            number = lookup.get(word) or (lookup.get(word[1:]) if word.startswith('و') else None)
            if number is not None:
                arabic_available[number] += 1
    return not ((right - left) - available) and not ((left - right) - arabic_available)


class ProtectedHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.protected = []
        self.text = []

    def handle_starttag(self, tag, attrs):
        self.protected.append((tag, tuple(sorted((key, value) for key, value in attrs
                              if key in ('href', 'src', 'id', 'class', 'cite', 'data-historical', 'data-source-date')))))

    def handle_data(self, data):
        self.text.append(data)


def source_fields(page):
    rows = page_rows(page)
    output = []
    for (kind, pk), row in rows.items():
        for name in sorted(FIELDS):
            value = getattr(row, name, None)
            if isinstance(value, str) and value.strip():
                output.append({'object_type': OBJECT_TYPES[kind], 'object_id': pk, 'field': name, 'value': value})
    from cms.bilingual import display_paths,path_key
    for (kind,pk),row in rows.items():
        for path,value in display_paths(getattr(row,'extra',{}) or {}):
            if value.strip():
                output.append({'object_type':OBJECT_TYPES[kind],'object_id':pk,
                    'field':'extra:'+path_key(path),'value':value})
    return rows, output


def translation_qa(source, translated):
    errors, warnings = [], []
    if not isinstance(translated, list) or len(translated) != len(source):
        return {'errors': ['Every source field must have exactly one translated field.'], 'warnings': [], 'version': 'ar-qa-v1'}
    expected = {(r['object_type'], r['object_id'], r['field']): r['value'] for r in source}
    seen = set()
    for row in translated:
        if not isinstance(row, dict):
            errors.append('Invalid translation row.'); continue
        key = (row.get('object_type'), str(row.get('object_id')), row.get('field'))
        target = row.get('value')
        label = ':'.join(str(part) for part in key)
        if key not in expected or key in seen or not isinstance(target, str) or not target.strip():
            errors.append(f'{label}: unknown, duplicate or empty field.'); continue
        seen.add(key)
        original = expected[key]
        try:
            # Placeholders are allowed in translation input but cannot be changed.
            validate_value(TOKEN.sub('', target))
        except EditorialError as exc:
            errors.append(f'{label}: {exc}')
        if re.findall(r'https?://[^\s<>\"\']+', original) != re.findall(r'https?://[^\s<>\"\']+', target):
            errors.append(f'{label}: URLs changed.')
        if TOKEN.findall(original) != TOKEN.findall(target):
            errors.append(f'{label}: placeholders changed or moved.')
        from cms.public_arabic_audit import BRACKET_SLOT, is_bracket_slot
        # A postal district such as L3 is not a tournament bracket slot.
        postcode = r'\b[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}\b'
        original_slots = BRACKET_SLOT.findall(re.sub(postcode, '', original))
        target_slots = BRACKET_SLOT.findall(re.sub(postcode, '', target))
        if Counter(original_slots) != Counter(target_slots):
            errors.append(f'{label}: tournament bracket identifiers changed.')
        unchanged_identifier = is_bracket_slot(original) and original.strip() == target.strip()
        if not numeric_equivalent(original, target):
            errors.append(f'{label}: numbers or dates changed.')
        old, new = ProtectedHTML(), ProtectedHTML()
        old.feed(original); new.feed(target)
        if old.protected != new.protected:
            errors.append(f'{label}: HTML structure, URLs, classes or identifiers changed.')
        text = ' '.join(new.text)
        if not ARABIC.search(text) and not unchanged_identifier:
            errors.append(f'{label}: Arabic translation is missing.')
        if original.strip() == target.strip() and not ARABIC.search(original) and not unchanged_identifier:
            errors.append(f'{label}: source text was copied without translation.')
        if len(target) / max(1, len(original)) < .6 or len(target) / max(1, len(original)) > 1.6:
            warnings.append(f'{label}: review translation length.')
        latin = re.findall('[A-Za-z]', text.replace('1BoxOffice', ''))
        if len(latin) > max(5, len(text) * .1):
            warnings.append(f'{label}: review remaining Latin text and approved names.')
    return {'errors': list(dict.fromkeys(errors)), 'warnings': list(dict.fromkeys(warnings)), 'version': 'ar-qa-v1'}


@transaction.atomic
def queue_translation(page_id, actor, tier='T1'):
    authorise(actor)
    if tier not in ('T1', 'T2', 'T3'):
        raise EditorialError('Choose T1, T2 or T3.')
    page = SitePage.objects.select_for_update().get(pk=page_id)
    rows, source = source_fields(page)
    base = fingerprint(rows)
    existing = TranslationReview.objects.filter(page=page, source_revision=base, locale='ar').exclude(status='rejected').first()
    if existing:
        return existing
    job = TranslationReview.objects.create(page=page, actor_id=str(actor.pk), tier=tier,
        source_revision=base, source=source)
    return job


@transaction.atomic
def import_translation(job_id, actor, translated):
    authorise(actor)
    job = TranslationReview.objects.select_for_update().get(pk=job_id)
    if job.status in ('published', 'stale'):
        raise EditorialError('Create a new translation revision before changing published Arabic.')
    previous = job.translated
    job.translated = translated
    job.qa = {**job.qa, **translation_qa(job.source, translated)}
    job.status = 'qa_failed' if job.qa['errors'] else 'review'
    job.reviewer_id = ''
    job.save(update_fields=['translated', 'qa', 'status', 'reviewer_id', 'updated_at'])
    if previous != translated:
        SEOChange.objects.create(page_id=job.page_id, actor_id=str(actor.pk), source='translation-correction',
            before_revision=job.source_revision, after_revision=job.source_revision,
            changes=[{'field':'translated', 'before':previous, 'after':translated, 'job_id':job.pk,
                      'model':job.model, 'prompt_version':job.prompt_version, 'glossary_version':job.glossary_version}])
    return job


@transaction.atomic
def publish_translation(job_id, actor, accept_warnings=False):
    authorise(actor)
    job = TranslationReview.objects.select_for_update().get(pk=job_id)
    if job.status == 'published':
        return job
    if job.status != 'review':
        raise EditorialError('Translation must pass QA before review and publication.')
    page = SitePage.objects.select_for_update().get(pk=job.page_id)
    rows, current_source = source_fields(page)
    if job.source_revision != fingerprint(rows):
        raise EditorialError('English content changed. Create a translation revision from the latest source.')
    qa = translation_qa(current_source, job.translated)
    if qa['errors'] or (qa['warnings'] and not accept_warnings):
        raise EditorialError('Resolve QA errors and explicitly accept review warnings.')
    from cms.internal_links import localize_editorial_links, published_targets
    targets=published_targets(job.locale)
    link_findings=[]
    changes = []
    nested = {}
    for source_row in job.translated:
        row=dict(source_row)
        if '<a' in row['value'].lower():
            row['value'], findings=localize_editorial_links(row['value'],job.locale,targets)
            link_findings.extend(findings)
        if row['field'].startswith('extra:'):
            nested.setdefault((row['object_type'],str(row['object_id'])),{})[row['field'][6:]]=row['value']
            continue
        key = dict(object_type=row['object_type'], object_id=str(row['object_id']), field_name=row['field'], locale=job.locale)
        previous = LocaleString.objects.filter(**key).first()
        changes.append({'field': f"{row['object_type']}:{row['object_id']}:{row['field']}",
                        'before': previous.value if previous else None, 'after': row['value']})
        LocaleString.objects.update_or_create(**key, defaults={'value': row['value']})
    from cms.bilingual import EXTRA_TRANSLATION,decode_extra
    for (kind,identifier),values in nested.items():
        key=dict(object_type=kind,object_id=identifier,field_name=EXTRA_TRANSLATION,locale=job.locale)
        previous=LocaleString.objects.filter(**key).first()
        merged={**decode_extra(previous.value if previous else ''),**values}
        value=json.dumps(merged,ensure_ascii=False,sort_keys=True)
        changes.append({'field':f'{kind}:{identifier}:{EXTRA_TRANSLATION}','before':previous.value if previous else None,'after':value})
        LocaleString.objects.update_or_create(**key,defaults={'value':value})
    job.status = 'published'
    job.reviewer_id = str(actor.pk)
    job.qa = {**job.qa, **qa, 'accepted_warnings': bool(accept_warnings), 'locale_link_findings':link_findings}
    job.save(update_fields=['status', 'reviewer_id', 'qa', 'updated_at'])
    SEOChange.objects.create(page_id=page.pk, actor_id=str(actor.pk), before_revision=job.source_revision,
        after_revision=sha256(json.dumps(job.translated, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
        source=f'translation:{job.pk}', changes=changes)
    if link_findings:
        from cms.seo_operations import report_issue
        report_issue('arabic_link_missing',page,{'links':link_findings})
    transaction.on_commit(bump_public_cache)
    return job


@transaction.atomic
def restore_translation(job_id, actor):
    authorise(actor)
    job = TranslationReview.objects.select_for_update().get(pk=job_id)
    if job.status not in ('published', 'stale'):
        raise EditorialError('Only published Arabic revisions can be restored.')
    history = SEOChange.objects.filter(page_id=job.page_id, source=f'translation:{job.pk}').first()
    if history is None or any(change['before'] is None for change in history.changes):
        raise EditorialError('No complete prior Arabic revision exists. Restoring would expose English fallbacks.')
    pending = []
    for change in history.changes:
        kind, object_id, field = change['field'].split(':', 2)
        row = LocaleString.objects.select_for_update().filter(object_type=kind, object_id=object_id,
            field_name=field, locale=job.locale).first()
        if row is None or row.value != change['after']:
            raise EditorialError('A later Arabic edit conflicts with this restoration.')
        pending.append((row, change))
    for row, change in pending:
        row.value = change['before']; row.save(update_fields=['value', 'updated_at'])
    from cms.models import PageLocaleRelease
    release=PageLocaleRelease.objects.select_for_update().filter(page=job.page,locale=job.locale).first()
    if release and isinstance(release.payload.get('_approved_fields'),list):
        replacements={change['field']:change for _,change in pending}
        payload=dict(release.payload);approved=[dict(row) for row in payload['_approved_fields']]
        for field in approved:
            key=f"{field['object_type']}:{field['object_id']}:{field['field']}"
            if key in replacements:
                change=replacements[key]
                if field['value'] not in (change['before'],change['after']):
                    raise EditorialError('A newer approved Arabic release conflicts with restoration.')
                field['value']=change['before']
        payload['_approved_fields']=approved;release.payload=payload
        release.save(update_fields=['payload','updated_at'])
    job.status = 'restored'; job.save(update_fields=['status', 'updated_at'])
    SEOChange.objects.create(page_id=job.page_id, actor_id=str(actor.pk), before_revision=history.after_revision,
        after_revision=history.before_revision, source=f'ar_restore:{job.pk}',
        changes=[{'field': c['field'], 'before': c['after'], 'after': c['before']} for _, c in pending])
    transaction.on_commit(bump_public_cache)
    return job


@transaction.atomic
def restore_translation_version(actor,model,prompt_version,glossary_version):
    """Restore a reviewed provider version as one transaction; later edits stop the batch."""
    authorise(actor)
    if not model or not prompt_version or not glossary_version:
        raise EditorialError('Choose the complete model, prompt and glossary version.')
    jobs=list(TranslationReview.objects.filter(model=model,prompt_version=prompt_version,
        glossary_version=glossary_version,status__in=('published','stale')).order_by('page_id','-pk')[:501])
    if not jobs or len(jobs)>500:raise EditorialError('Choose a version containing 1–500 published revisions.')
    list(SitePage.objects.select_for_update().filter(pk__in=[job.page_id for job in jobs]).order_by('pk'))
    restored=[restore_translation(job.pk,actor) for job in jobs]
    return restored
