"""Native Arabic source articles, independent of the English article's section shape.

Only editorial text is stored here. Live fixtures, prices and catalog identifiers
continue to come from the normal serializers, never from a source snapshot.
"""
from __future__ import annotations

from copy import deepcopy
import gzip
import json
from pathlib import Path

from django.db import transaction
from cms.editorial import authorise
from cms.models import CMSWriteAudit, LocaleString, PageLocaleRelease, SitePage

FIELD = 'source_article'
PACK = Path(__file__).parent / 'locale_data/ar/sandbox-source-articles.json.gz'


def load_articles(path=PACK):
    raw = Path(path).read_bytes()
    pack = json.loads(gzip.decompress(raw) if str(path).endswith('.gz') else raw)
    if pack.get('version') != 1 or pack.get('locale') != 'ar' or pack.get('origin') != 'https://www.1boxoffice.com':
        raise ValueError('Invalid Arabic article source pack.')
    result = {}
    for page in pack['pages']:
        if not page['source_url'].startswith('https://www.1boxoffice.com/ar/') or len(page['sha256']) != 64:
            raise ValueError('Arabic articles require a public source URL and snapshot checksum.')
        if not page['sections'] or page['slug'] in result:
            raise ValueError('Arabic source articles must be nonempty and unique.')
        from cms.public_arabic_audit import findings
        if findings(apply_article({'id': 0, 'sections': [{'key': 'hero'}]}, page)):
            raise ValueError('Arabic source article contains untranslated display text: ' + page['slug'])
        result[page['slug']] = page
    return result


def article_for(page_id, translations):
    value = translations.get(('cms.site_page', str(page_id), FIELD))
    return json.loads(value) if value else None


def _storefront_route_leaves(page):
    extra = page.extra or {}
    leaves = [page.slug, extra.get('storefront_slug')]
    href = extra.get('storefront_href')
    if isinstance(href, str):
        leaves.append(href.strip('/'))
    return [leaf for leaf in dict.fromkeys(leaves) if isinstance(leaf, str) and leaf and '/' not in leaf]


def source_article_for_page(page, articles):
    """Match exact stored identities without issuing a query per source article.

    Preserve source-pack order for aliases and never match a URL leaf: national
    and World Cup pages can have the same leaf but different articles.
    """
    extra = page.extra or {}
    direct = articles.get(page.slug) or articles.get(extra.get('storefront_slug'))
    if not direct:
        href = extra.get('storefront_href')
        if isinstance(href, str):
            direct = articles.get(href.strip('/'))
    if not direct and not extra.get('competition_scope') and '/' not in page.slug:
        direct = articles.get(page.slug + '-tickets')
    if direct:
        return direct
    # Compare the complete canonical Arabic route, never its final leaf.
    from urllib.parse import urlsplit
    routes = {f'/ar/{leaf}' for leaf in _storefront_route_leaves(page)}
    for article in articles.values():
        if urlsplit(article.get('source_url', '')).path.rstrip('/') in routes:
            return article
    aliases = extra.get('storefront_aliases')
    if not isinstance(aliases, list):
        return None
    aliases = {alias for alias in aliases if isinstance(alias, str)}
    return next((article for slug, article in articles.items() if '/' + slug in aliases), None)


def is_source_section(section):
    extra = section.extra if hasattr(section, 'extra') else section.get('extra', {})
    key = section.key if hasattr(section, 'key') else section.get('key', '')
    # Imported reference layouts contain the English editorial article too.
    # Replace that article in the Arabic payload, just like source-* sections;
    # leaving it alongside the native article leaks English tables and FAQs.
    if key.startswith('reference-') and (extra or {}).get('reference_design'):
        return True
    return ((extra or {}).get('content_source') in ('1boxoffice.com', 'storefront')
            and (extra or {}).get('source') != 'catalog')


def covered_field(kind, row, field, path=None):
    if kind == 'page':
        return field in ('title', 'seo_title', 'seo_description')
    if kind == 'section' and is_source_section(row):
        if row.key != 'hero':
            return True
        return field in ('heading', 'subheading', 'body', 'cta_label') or (path and path[0] == 'blocks')
    if kind == 'item' and is_source_section(row.section) and row.section.key != 'hero':
        return True
    return False


def _faq_section(row, kind):
    section = row if kind == 'section' else getattr(row, 'section', None)
    if section is None:
        return False
    extra = section.extra if hasattr(section, 'extra') else section.get('extra', {})
    key = section.key if hasattr(section, 'key') else section.get('key', '')
    return key == 'faqs' or (extra or {}).get('template_key') == 'faqs'


def article_covers_row(article, kind, row, field, path=None):
    """Skip field-level pairing when the native article already supplies that copy."""
    if covered_field(kind, row, field, path):
        return True
    return bool(article and article.get('faqs') and _faq_section(row, kind))


@transaction.atomic
def save_article(page_id, article, actor):
    authorise(actor)
    SitePage.objects.select_for_update().get(pk=page_id)
    value = json.dumps(article, ensure_ascii=False, sort_keys=True)
    lookup = dict(locale='ar', object_type='cms.site_page', object_id=str(page_id), field_name=FIELD)
    row = LocaleString.objects.filter(**lookup).first()
    if row and row.value == value:
        return False
    before = row.value if row else None
    row, _ = LocaleString.objects.update_or_create(**lookup, defaults={'value': value})
    CMSWriteAudit.objects.create(object_type='cms.localestring', object_id=str(row.pk),
        actor_id=str(actor.pk), source='seed_sandbox_arabic_pages', action='update' if before else 'create',
        changes=[{'field': 'value', 'before': before, 'after': value}])
    PageLocaleRelease.objects.filter(page_id=page_id, locale='ar').update(status='stale')
    return True


def apply_article(payload, article):
    """Replace source editorial sections only; retain live hero/catalog data."""
    if not article:
        return payload
    payload = dict(payload)
    payload['title'] = article['title']
    payload['seo'] = {**payload.get('seo', {}), 'title': article['seo_title'], 'description': article['seo_description']}
    source_hero = next((s for s in article['sections'] if s['key'] == 'hero'), None)
    native = []
    for index, spec in enumerate(article['sections']):
        if spec['key'] == 'hero':
            continue
        key = f'source-ar-{index}'
        native.append({'id': f'ar-{payload.get("id")}-{index}', 'key': key,
            'heading': spec.get('heading', ''), 'subheading': spec.get('subheading', ''),
            'body': spec.get('body', ''), 'cta_label': spec.get('cta_label', ''),
            'cta_href': spec.get('cta_href', ''), 'sort_order': 200 + index * 10,
            'is_visible': True, 'items': [], 'extra': {'source': 'cms',
                'content_source': '1boxoffice.com', 'template_key': key, 'layout': 'rich_text',
                'blocks': deepcopy(spec.get('blocks') or []), 'source_url': article['source_url'],
                'fixture_pricing': {'mode': 'manual'}}})
    sections, inserted = [], False
    for section in payload.get('sections', []):
        if section['key'] == 'hero' and source_hero:
            section = {**section, **{k: source_hero.get(k, '') for k in ('heading', 'subheading', 'body', 'cta_label')},
                'extra': {**section.get('extra', {}), 'content_source': '1boxoffice.com', 'blocks': deepcopy(source_hero.get('blocks', []))}}
        elif is_source_section(section):
            if not inserted:
                sections.extend(native)
                inserted = True
            continue
        sections.append(section)
    if not inserted:
        sections.extend(native)
    if source_hero and not any(s['key'] == 'hero' for s in sections):
        sections.insert(0, {'id': f'ar-{payload.get("id")}-hero', 'key': 'hero',
            'heading': source_hero.get('heading', ''), 'body': source_hero.get('body', ''),
            'is_visible': True, 'items': [], 'extra': {'content_source': '1boxoffice.com', 'blocks': deepcopy(source_hero.get('blocks', []))}})
    faqs = article.get('faqs') or []
    if faqs:
        faq_items = []
        for index, pair in enumerate(faqs):
            if not isinstance(pair, (list, tuple)) or not pair:
                continue
            question = pair[0]
            if not question:
                continue
            faq_items.append({
                'id': f'ar-{payload.get("id")}-faq-{index}',
                'title': question,
                'body': pair[1] if len(pair) > 1 else '',
                'is_visible': True,
            })
        for index, section in enumerate(sections):
            extra = section.get('extra') or {}
            if section.get('key') == 'faqs' or extra.get('template_key') == 'faqs':
                sections[index] = {**section, 'items': faq_items}
                break
    payload['sections'] = sections
    # Old English article keys must not control the native Arabic article order.
    payload['extra'] = {**payload.get('extra', {}), 'section_order': [s['key'] for s in sections],
                        'layout_order_mode': 'cms'}
    return payload
