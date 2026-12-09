"""Display-only normalization of source articles. Links and identifiers are preserved."""
from collections import defaultdict
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

from django.utils.text import slugify
from cms.arabic_display import display_strings, translate_html_text
from cms.public_arabic_audit import DISPLAY_LINK, needs_arabic
from cms.arabic_source_pairs import load_source_pairs

ROOT = Path(__file__).resolve().parents[1] / 'locale_data/ar'


@lru_cache(maxsize=1)
def source_dictionary():
    pairs = load_source_pairs(ROOT / 'storefront-source.json.gz')
    pairs.update(json.loads((ROOT / 'sandbox-ui-seed.json').read_text(encoding='utf-8')))
    pairs = {en: ar for en, ar in pairs.items()
             if len(re.sub(r'[^A-Za-zÀ-ž]', '', en)) >= 3 and needs_arabic(en)
             and not re.search(r'[\u0600-\u06ff]', en) and not needs_arabic(ar)}
    candidates = defaultdict(set)
    for en, ar in pairs.items():
        if len(en) <= 200 and '<' not in en and '\n' not in en:
            key = slugify(en)
            if len(key) >= 3:
                candidates[key].add(ar)
    names = {key: next(iter(values)) for key, values in candidates.items() if key and len(values) == 1}
    exact = {hashlib.sha256(en.encode()).hexdigest(): ar for en, ar in pairs.items()}
    return names, exact


@lru_cache(maxsize=1)
def reviewed_terms():
    terms = json.loads((ROOT / 'source-display-terms.json').read_text(encoding='utf-8'))
    # Skip Arabic characters before testing the large terminology alternation.
    # All reviewed source terms start with a Latin character.
    pattern = re.compile(r'(?=[A-Za-zÀ-ž])(?<![A-Za-zÀ-ž])(?:' + '|'.join(re.escape(en) for en in sorted(terms, key=len, reverse=True)) + r')(?![A-Za-zÀ-ž])')
    return terms, pattern


@lru_cache(maxsize=1)
def source_corrections():
    path = ROOT / 'sitewide-source-corrections.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}


def normalize_display_text(value, *, financial=False):
    terms, pattern = reviewed_terms()
    value = re.sub(r'help@(?:وان|ون|1|١)\s*بوكس\s*(?:أوفيس|اوفيس)\.com', 'help@1boxoffice.com', value)
    def text(value):
        # Source markup occasionally leaked into visible prose. Remove only the
        # known broken fragments, keeping the caption/text and valid HTML intact.
        value = re.sub(r'"\s+src="https://media\.1boxoffice\.com/[^"\s]+"\s+style="height:\d+px;\s*width:\d+px"\s*/>', '', value)
        value = re.sub(r'<\s*[aا]\s+href="https://(?:www\.)?1boxoffice\.com/ar/[^"\s]+">', '', value)
        value = value.replace('و<|endoftext|>', '.').replace('<|endoftext|>', '')
        for source, target in source_corrections().items():
            value = value.replace(source, target)
        # URLs and email addresses embedded in prose must remain functional.
        parts = re.split('(' + DISPLAY_LINK.pattern + ')', value, flags=DISPLAY_LINK.flags)
        for i in range(0, len(parts), 2):
            part = re.sub(r'\bQ(\d+)\b', r'س\1', parts[i])
            part = re.sub(r'(?<![A-Za-z0-9])([1-9]\d{2})s\b', r'فئة \1', part)
            part = re.sub(r'\b(19\d{2}|20\d{2})s?-(\d{2})s\b', r'عقود \1–\2', part)
            part = re.sub(r'\b((?:19|20)\d{2})s\b', r'عقد \1', part)
            part = re.sub(r'\b(\d+)(?:st|nd|rd|th)\b', r'\1', part)
            part = pattern.sub(lambda match: terms[match.group()], part)
            part = re.sub(r"(?<=[\u0600-\u06ff])['’]s\b", '', part)
            part = re.sub(r"^\s*['’]s(?=\s*[\u0600-\u06ff])", '', part)
            part = re.sub(r'\bs\.(\d+)\b', r'المادة \1', part)
            part = re.sub(r'\bx(\d+)\b', r'\1 مرات', part)
            part = re.sub(r'([£€$]\s*[\d,.]+)\s*m\b', r'\1 مليون', part)
            part = re.sub(r'([£€$]\s*[\d,.]+)\s*k\b', r'\1 ألف', part)
            part = re.sub(r'(?<=\d)\s*bn\b', ' مليار', part)
            if financial:
                part = re.sub(r'(?<=\d)\s*m\b', ' مليون', part)
                part = re.sub(r'(?<=\d)\s*k\b', ' ألف', part)
            part = re.sub(r'(?<=\d)x\b', ' مرات', part)
            part = re.sub(r'(?<=\d)\s*x\s*(?=\d)', ' × ', part)
            part = re.sub(r'(?<=سم)\s*x\s*(?=\d)', ' × ', part)
            for unit, arabic in (('mm', 'مم'), ('cm', 'سم'), ('ml', 'مل')):
                part = re.sub(r'(?<=\d)\s*' + unit + r'\b', ' ' + arabic, part)
            # Exact repairs also cover mixed fragments produced by source name pairs.
            for broken, repaired in source_corrections().items():
                part = part.replace(broken, repaired)
            parts[i] = part
        return ''.join(parts)
    return translate_html_text(value, text) if re.search(r'<[A-Za-z][^>]*>', value) else text(value)


def source_text(value, names, exact):
    from cms.arabic_brand import fixed
    direct = exact.get(hashlib.sha256(value.encode()).hexdigest())
    if direct and needs_arabic(value):
        return direct
    # Native Arabic is not a generated template. Only whole, unambiguous
    # source names may be replaced: never fuzzy substrings or numeric cells.
    parts = re.split('(' + DISPLAY_LINK.pattern + ')', value, flags=DISPLAY_LINK.flags)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"[A-Za-zÀ-ž]+(?:[ ’'&.-]+[A-Za-zÀ-ž]+)*",
            lambda match: names.get(slugify(match.group()), match.group()) if len(slugify(match.group())) >= 3 else match.group(), parts[i])
    return fixed(''.join(parts))

def normalize_article(article, names, exact):
    article = deepcopy(article)
    payload = {'title': article['title'], 'seo_title': article['seo_title'],
        'seo_description': article['seo_description'], 'sections': article['sections']}

    for path, value in list(display_strings(payload)):
        keys = [int(index) if index else key for key, index in re.findall(r'\.([^.[\]]+)|\[(\d+)\]', path)]
        node = payload
        for key in keys[:-1]:
            node = node[key]
        section = payload['sections'][keys[1]] if keys[0] == 'sections' else {}
        financial = any(term in section.get('body', '') for term in ('القيمة السوقية', 'القيم السوقية', 'قيم سوقية', 'قيمة الانتقال', 'رسوم الانتقال', 'الرسوم (£)', 'الرسوم (€)', 'الرسوم (جنيه إسترليني)', 'الرسوم (يورو)', 'القيمة (£)', 'القيمة (€)'))
        translate = lambda text: source_text(text, names, exact)
        translated = translate_html_text(value, translate) if re.search(r'<[A-Za-z][^>]*>', value) else translate(value)
        node[keys[-1]] = normalize_display_text(translated, financial=financial)
    article.update(payload)
    article['faqs'] = [
        [normalize_display_text(translate_html_text(value, lambda text: source_text(text, names, exact)))
         if isinstance(value, str) else value for value in pair]
        for pair in article.get('faqs', [])
    ]
    return article


def repair_blog_tail(row):
    """Repair an exactly identified truncated source, never a changed article."""
    result = dict(row)
    for repair in json.loads((ROOT / 'blog-tail-repairs.json').read_text(encoding='utf-8')):
        content = result.get('content_html', '')
        if result.get('slug') == repair['slug'] and hashlib.sha256(content.encode()).hexdigest() == repair['source_sha256']:
            suffix = repair['suffix']
            if content.endswith(suffix):
                result['content_html'] = content[:-len(suffix)] + repair['replacement']
    return result


@lru_cache(maxsize=1)
def accessible_terms():
    terms = json.loads((ROOT / 'source-accessible-terms.json').read_text(encoding='utf-8'))
    pattern = re.compile(r'(?=[A-Za-zÀ-ž])(?<![A-Za-zÀ-ž])(?:' + '|'.join(re.escape(key) for key in sorted(terms, key=len, reverse=True)) + r')(?![A-Za-zÀ-ž])')
    return terms, pattern


def normalize_accessible_text(value):
    """Translate human-readable HTML attributes without rewriting links or markup."""
    from html import escape, unescape
    from html.parser import HTMLParser
    offsets = [0]
    for line in value.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    replacements = []
    terms, pattern = accessible_terms()
    class Tags(HTMLParser):
        def handle_starttag(self, tag, attrs):
            raw = self.get_starttag_text()
            line, col = self.getpos()
            start = offsets[line - 1] + col
            for match in re.finditer(r'''\s(?:alt|title|aria-label|placeholder)\s*=\s*(["'])(.*?)\1''', raw, re.I | re.S):
                old = unescape(match.group(2))
                parts = re.split('(' + DISPLAY_LINK.pattern + ')', old, flags=DISPLAY_LINK.flags)
                for index in range(0, len(parts), 2):
                    parts[index] = pattern.sub(lambda match: terms[match.group()], parts[index])
                new = normalize_display_text(''.join(parts))
                if new != old:
                    replacements.append((start + match.start(2), start + match.end(2), escape(new, quote=True)))
    Tags().feed(value)
    for start, end, new in reversed(replacements):
        value = value[:start] + new + value[end:]
    return value


def normalize_blog_article(row):
    """Translate reviewed display terms without modifying article URLs or English copy."""
    from cms.blog_translations import FIELDS
    pairs = json.loads((ROOT / 'sandbox-ui-seed.json').read_text(encoding='utf-8'))
    result = repair_blog_tail(row)
    names, exact = source_dictionary()
    for field in FIELDS:
        if isinstance(result.get(field), str):
            value = pairs.get(result[field], result[field])
            translate = lambda text: source_text(text, names, exact)
            value = translate_html_text(value, translate) if re.search(r'<[A-Za-z][^>]*>', value) else translate(value)
            result[field] = normalize_accessible_text(normalize_display_text(value))
    return result
