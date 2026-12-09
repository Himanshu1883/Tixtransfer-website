"""Reviewed Arabic editorial fields; inventory and identifiers are never served from the saved payload."""
from html.parser import HTMLParser
from hashlib import sha256
import json
import re
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from cms.editorial import authorise, EditorialError, fingerprint, page_rows
from cms.models import SitePage, PageLocaleRelease, SEOChange
from cms.public_cache import bump_public_cache

TEXT_FIELDS = {'title','heading','subheading','body','label','description','subtitle','badge','cta_label',
               'question','answer','image_alt','alt','placeholder','name','text','seo_title','seo_description'}
ALLOWED = re.compile(r'\b(?:1BoxOffice|1BOX\s*OFFICE|UEFA|FIFA|VIP|GBP|EUR|USD|AED|NFL|F1|ATP|WTA)\b',re.I)

class TextOnly(HTMLParser):
    def __init__(self): super().__init__(); self.parts=[]
    def handle_data(self,data): self.parts.append(data)


def coverage_issues(payload):
    # Use the same public-field and protected-value rules as the API audit/seed.
    # Customer names, URLs, machine codes and template tokens are never copy gaps.
    from cms.public_arabic_audit import findings
    return [{'field': re.sub(r'\[(\d+)\]', r'.\1', row['path'].replace('$', 'data', 1)),
             'reason': 'English text needs Arabic review', 'text': row['text']} for row in findings(payload)]


@transaction.atomic
def publish_arabic_release(page_id,actor,expected_revision=None):
    authorise(actor)
    page=SitePage.objects.select_for_update().get(pk=page_id)
    # Serializers can enrich the in-memory page.extra while building catalog
    # projections. Revision identity must describe stored English records.
    base=fingerprint(page_rows(page))
    from cms.services import serialize_page
    approved=arabic_editorial_candidate(page)
    candidate_revision=sha256(json.dumps(approved,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    if expected_revision is not None and expected_revision!=candidate_revision:
        raise EditorialError('Arabic copy changed after preview. Reload and review the latest copy before publishing.')
    for row in approved:
        from cms.arabic_articles import FIELD as ARTICLE_FIELD
        if row['field'] == ARTICLE_FIELD:
            continue  # The full native article is validated in the rendered candidate below.
        from cms.bilingual import EXTRA_TRANSLATION, decode_extra
        values = decode_extra(row['value']).values() if row['field'] == EXTRA_TRANSLATION else [row['value']]
        if any(coverage_issues({'text': value}) for value in values):
            raise EditorialError(f"Arabic field needs review: {row['object_type']}:{row['object_id']}:{row['field']}")
    from cms.http import localize_response_display
    # The saved release keeps the stored copy; live Trustpilot figures are applied when it is served.
    candidate=localize_response_display(serialize_page(page,locale='ar',review_locale=True), 'ar', live_stats=False)
    issues=coverage_issues(candidate)
    if issues:
        error = EditorialError(f"Arabic release blocked: {len(issues)} fields need review. First: {issues[0]['field']}")
        error.issues = issues
        raise error
    candidate['_approved_fields']=approved
    # Blog/catalog projections can contain UUIDs and dates. Store the same JSON
    # representations used at the API boundary, rather than Python objects.
    candidate=json.loads(json.dumps(candidate,cls=DjangoJSONEncoder))
    old=PageLocaleRelease.objects.filter(page=page,locale='ar').first()
    release,_=PageLocaleRelease.objects.update_or_create(page=page,locale='ar',defaults={
        'payload':candidate,'source_revision':base,'reviewer_id':str(actor.pk),'status':'published'})
    SEOChange.objects.create(page_id=page.pk,actor_id=str(actor.pk),source='arabic-release',
        before_revision=old.source_revision if old else '',after_revision=base,
        changes=[{'field':'arabic_release','before':old.payload if old else None,'after':candidate}])
    transaction.on_commit(bump_public_cache)
    return release


def arabic_editorial_candidate(page):
    from cms.translation_review import source_fields,OBJECT_TYPES,FIELDS
    from cms.i18n import fetch_translation_maps,localized_field
    rows,source=source_fields(page)
    source=[row for row in source if not row['field'].startswith('extra:')]
    known = {(entry['object_type'], entry['object_id'], entry['field']) for entry in source}
    for (kind, pk), model in rows.items():
        for field in sorted(FIELDS):
            value = getattr(model, field, None)
            key = (OBJECT_TYPES[kind], pk, field)
            if isinstance(value, str) and key not in known:
                source.append({'object_type': key[0], 'object_id': pk, 'field': field, 'value': value})
    specs={}
    for kind, pk in rows: specs.setdefault(OBJECT_TYPES[kind], []).append(pk)
    translations=fetch_translation_maps(specs,'ar')
    from cms.arabic_articles import FIELD as ARTICLE_FIELD, article_covers_row, article_for
    article = article_for(page.pk, translations)
    by_object={(OBJECT_TYPES[kind],pk):row for (kind,pk),row in rows.items()}
    approved=[]
    for row in source:
        model=by_object[(row['object_type'],row['object_id'])]
        kind = next(kind for kind, object_type in OBJECT_TYPES.items() if object_type == row['object_type'])
        if article and article_covers_row(article, kind, model, row['field']):
            continue
        value=localized_field(row['value'],'ar',field=row['field'],extra=getattr(model,'extra',{}),
            translations=translations,object_type=row['object_type'],object_id=row['object_id'])
        approved.append({**row,'value':value})
    # Snapshot nested display text too, without snapshotting catalogue prices or IDs.
    from cms.bilingual import display_paths, path_key, EXTRA_TRANSLATION, editable_extra
    from cms.i18n import merge_localized_extra
    for (kind, pk), model in rows.items():
        if article and article_covers_row(article, kind, model, EXTRA_TRANSLATION) and kind != 'page':
            continue
        object_type = OBJECT_TYPES[kind]
        extra = editable_extra(model)
        localized = merge_localized_extra(extra, 'ar', frozenset(extra),
            translations=translations, object_type=object_type, object_id=pk)
        display = {path_key(path): value for path, value in display_paths(localized)
                   if not (article and article_covers_row(article, kind, model, EXTRA_TRANSLATION, path))}
        approved.append({'object_type': object_type, 'object_id': pk, 'field': EXTRA_TRANSLATION,
                         'value': json.dumps(display, ensure_ascii=False)})
    # When SEO title inherits page title, retain that inheritance in the approved layer.
    if not page.seo_title and not article:
        title=next((row['value'] for row in approved if row['object_type']=='cms.site_page' and row['field']=='title'),'')
        inherited = next((row for row in approved if row['object_type'] == 'cms.site_page' and row['field'] == 'seo_title'), None)
        if inherited is not None and not inherited['value']: inherited['value'] = title
    if article:
        approved.append({'object_type': 'cms.site_page', 'object_id': str(page.pk),
                         'field': ARTICLE_FIELD, 'value': translations[('cms.site_page', str(page.pk), ARTICLE_FIELD)]})
    return approved


def arabic_candidate_revision(page):
    return sha256(json.dumps(arabic_editorial_candidate(page),sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def published_arabic_available(page):
    """Blogs use their published article translations; CMS pages use reviewed releases."""
    blog_id = (page.extra or {}).get('blog_id')
    if blog_id:
        from cms.models import BlogPost
        from cms.blog_translations import blog_arabic_issues
        post = BlogPost.objects.filter(pk=blog_id, is_published=True).first()
        return bool(post and not blog_arabic_issues(post))
    return PageLocaleRelease.objects.filter(page=page, locale='ar', status__in=('published', 'stale')).exists()
