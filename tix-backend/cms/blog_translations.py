"""Editable Arabic blog fields in the same LocaleString table used by the CMS."""
from functools import lru_cache
from cms.models import LocaleString

OBJECT_TYPE = 'cms.blog_post'
FIELDS = ('title', 'excerpt', 'content_html', 'category_label', 'topic_label', 'author_name',
          'author_bio', 'seo_title', 'seo_description')

ARABIC_CATEGORIES = {
    'Ticket Buying Guides': 'أدلة شراء التذاكر', 'Fan Guides': 'أدلة المشجعين',
    'Football World Cup': 'كأس العالم لكرة القدم', 'English Premier League': 'الدوري الإنجليزي الممتاز',
    'Stadiums & Venues': 'الملاعب وأماكن الفعاليات',
}


@lru_cache(maxsize=4096)
def blog_field_needs_arabic(value):
    from html.parser import HTMLParser
    from cms.public_arabic_audit import needs_arabic
    if needs_arabic(value):
        return True
    labels = []
    class AccessibleLabels(HTMLParser):
        def handle_starttag(self, tag, attrs):
            labels.extend(text for key, text in attrs if key in {'alt', 'title', 'aria-label', 'placeholder'} and text)
    AccessibleLabels().feed(value)
    return any(needs_arabic(text) for text in labels)


def blog_locale_values(post, locale='ar'):
    saved = dict(LocaleString.objects.filter(object_type=OBJECT_TYPE, object_id=str(post.pk),
        locale=locale).values_list('field_name', 'value')) if locale != 'en' else {}
    return {field: saved.get(field, getattr(post, field)) for field in FIELDS}


def import_blog_source_pairs(pairs, actor=None, *, apply=False, overwrite=False):
    import re
    from django.db import transaction
    from cms.models import BlogPost, CMSWriteAudit
    from cms.management.commands.import_legacy_arabic import normalized_pairs, normalize_copy
    from cms.arabic_display import translate_html_text
    from cms.locale_import import upsert_locale_fields
    from cms.translation_review import translation_qa
    from cms.write_audit import snapshot
    if apply:
        from cms.editorial import authorise
        authorise(actor)
    normalized = normalized_pairs(pairs)
    result = {'posts': 0, 'matched': 0, 'applied': 0, 'missing': [], 'rejected': []}
    for initial in BlogPost.objects.all().iterator(chunk_size=100):
        with transaction.atomic():
            post = BlogPost.objects.select_for_update().get(pk=initial.pk) if apply else initial
            records = {r.field_name: r for r in LocaleString.objects.filter(object_type=OBJECT_TYPE,
                object_id=str(post.pk), locale='ar')}
            result['posts'] += 1
            for field in FIELDS:
                english = getattr(post, field)
                if not english.strip():
                    continue
                existing = records.get(field)
                if existing and (not overwrite or not existing.value.strip()):
                    continue  # Preserve editor translations and intentional blanks.
                target = normalized.get(normalize_copy(english))
                if not target and field == 'content_html':
                    missing, matched = [], []
                    def translate(text):
                        translated = normalized.get(normalize_copy(text))
                        if translated:
                            matched.append(text)
                            return translated
                        if re.search('[A-Za-z]', text) and not re.fullmatch(r'\s*(?:1BoxOffice|VIP|UEFA|FIFA|PDF|GBP|EUR|USD)\s*', text):
                            missing.append(text)
                        return text
                    candidate = translate_html_text(english, translate)
                    if matched and not missing:
                        target = candidate
                if not target:
                    result['missing'].append({'slug': post.slug, 'field': field, 'english': english, 'reason': 'No complete verified source match'})
                    continue
                source = {'object_type': OBJECT_TYPE, 'object_id': str(post.pk), 'field': field, 'value': english}
                qa = translation_qa([source], [{**source, 'value': target}])
                if qa['errors']:
                    result['rejected'].append({'slug': post.slug, 'field': field, 'english': english, 'errors': qa['errors']})
                    continue
                result['matched'] += 1
                if apply and (not existing or existing.value != target):
                    before = snapshot(existing) if existing else {}
                    upsert_locale_fields(OBJECT_TYPE, post.pk, 'ar', {field: target})
                    saved = LocaleString.objects.get(object_type=OBJECT_TYPE, object_id=str(post.pk), locale='ar', field_name=field)
                    after = snapshot(saved)
                    CMSWriteAudit.objects.create(object_type='cms.localestring', object_id=str(saved.pk),
                        actor_id=str(actor.pk), source='storefront-arabic', action='update' if existing else 'create',
                        changes=[{'field': key, 'before': before.get(key), 'after': value}
                                 for key, value in after.items() if before.get(key) != value])
                    from cms.bilingual import literal_arabic_pairs, save_arabic_seed_shared
                    literals = literal_arabic_pairs([target])
                    if literals:
                        save_arabic_seed_shared(actor, literals)
                    result['applied'] += 1
    return result


def blog_arabic_issues(post, saved=None):
    """Do not announce an Arabic article that silently falls back to English."""
    from cms.public_arabic_audit import needs_arabic
    if saved is None:
        saved = dict(LocaleString.objects.filter(object_type=OBJECT_TYPE, object_id=str(post.pk),
            locale='ar').values_list('field_name', 'value'))
    issues = []
    for field in ('title', 'content_html', 'excerpt', 'category_label', 'topic_label', 'author_bio', 'seo_title', 'seo_description'):
        english = getattr(post, field, '')
        value = saved.get(field, english)
        if (field in ('title', 'content_html') and not saved.get(field)) or (value and blog_field_needs_arabic(value)):
            issues.append(field)
    return issues


_UNSET = object()


def blog_alternates(post, *, carrier=_UNSET, saved=None, config=None):
    from types import SimpleNamespace
    from cms.internal_links import published_alternates
    path = '/blog/' + post.slug
    from cms.models import SitePage
    from cms.seo import page_config
    if carrier is _UNSET:
        carrier = SitePage.objects.filter(extra__blog_id=str(post.pk)).first()
    page = carrier or SimpleNamespace(is_published=post.is_published, extra={})
    if not post.is_published:
        return []
    return published_alternates(page, config if config is not None else page_config(carrier) if carrier else {}, approved=not blog_arabic_issues(post, saved), path=path)
