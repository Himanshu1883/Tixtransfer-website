"""Pair public English/Arabic source text only when its structure agrees."""
from collections import defaultdict
from functools import lru_cache
import hashlib
import json
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from cms.arabic_source import ORIGIN

ARABIC = re.compile(r'[\u0600-\u06ff]')
ARTICLE = '.rich-content, .accordion-wrapper, .max-w-none, .prose'
PAIR_VERSION = '4'
PAIR_QA_VERSION = 2


@lru_cache(maxsize=50000)
def pair_qa(english, arabic):
    from cms.translation_review import translation_qa
    source = {'object_type': 'cms.display_text', 'object_id': 'source', 'field': 'label', 'value': english}
    return translation_qa([source], [{**source, 'value': arabic}])


def editorial_html(html):
    # Script bundles account for most source bytes and are not visible text.
    # Keep JSON-LD because it can contain source FAQ answers.
    return re.sub(r'<(script|style)\b[^>]*>.*?</\1\s*>',
        lambda match: match.group(0) if re.search(r'type=["\']application/ld\+json["\']', match.group(0)[:300], re.I) else '',
        html, flags=re.I | re.S)


def link_identity(href):
    url = urlsplit(href)
    if url.netloc and url.netloc != 'www.1boxoffice.com':
        return href
    return re.sub(r'^/(?:en|ar)(?=/|$)', '', url.path).rstrip('/') + ('?' + url.query if url.query else '') + ('#' + url.fragment if url.fragment else '')


def block_shape(block):
    kind = block['type']
    if kind == 'table':
        return kind, tuple(len(row) for row in block['rows'])
    if kind == 'list':
        return kind, len(block['items']), block.get('ordered', False)
    return kind, block.get('level')


def source_pair_candidates(en_html, ar_html, ar_url):
    """No fuzzy translation or paragraph matching across different article shapes."""
    from cms.content.tournament_storefront_import import extract_storefront_pack, MissingEditorialContent
    en_html, ar_html = editorial_html(en_html), editorial_html(ar_html)
    en, ar = BeautifulSoup(en_html, 'html.parser'), BeautifulSoup(ar_html, 'html.parser')
    candidates, issues, seen = [], [], set()

    def add(english, arabic, locator):
        english, arabic = (english or '').strip(), (arabic or '').strip()
        if not english or not arabic or not ARABIC.search(arabic) or english == arabic or (english, arabic) in seen:
            return
        seen.add((english, arabic))
        source = {'object_type': 'cms.display_text', 'object_id': 'source', 'field': 'label', 'value': english}
        qa = pair_qa(english, arabic)
        if qa['errors']:
            issues.append({'locator': locator, 'english': english, 'arabic': arabic, 'errors': qa['errors']})
        else:
            candidates.append({'english': english, 'arabic': arabic, 'locator': locator})

    def text(node):
        return node.get_text(' ', strip=True) if node else ''

    add(text(en.title), text(ar.title), 'seo_title')
    add(text(en.h1), text(ar.h1), 'h1')
    for name in ('description',):
        left, right = en.find('meta', attrs={'name': name}), ar.find('meta', attrs={'name': name})
        if left and right:
            add(left.get('content', ''), right.get('content', ''), 'meta:' + name)
    # Link destinations are stable identifiers, unlike translated labels or DOM offsets.
    def links(soup):
        values = defaultdict(set)
        for a in soup.find_all('a', href=True):
            href = a.get('href', '')
            if href and not href.startswith(('#', 'javascript:')) and '/event/' not in href and text(a) and not re.search(r'\d{1,2}:\d{2}|\bFrom\s+[£€$]', text(a)):
                values[link_identity(href)].add(text(a))
        return values
    left, right = links(en), links(ar)
    for href in sorted(left.keys() & right.keys()):
        if len(left[href]) == len(right[href]) == 1:
            add(next(iter(left[href])), next(iter(right[href])), 'link:' + href)

    # Stable, named form fields; values and submission endpoints stay untouched.
    for node in en.find_all(['input', 'textarea'], placeholder=True):
        name = node.get('name') or node.get('id')
        if not name:
            continue
        match = ar.find(node.name, attrs={'name': node['name']} if node.get('name') else {'id': name})
        if match:
            add(node['placeholder'], match.get('placeholder', ''), 'placeholder:' + name)

    try:
        packs = [extract_storefront_pack(html, ar_url.rsplit('/', 1)[-1], url,
                    editorial_selector=ARTICLE, include_team_intro=True, include_shared=False, parsed_soup=soup,
                    editorial_nodes=soup.find_all(class_=lambda value: value and value in ('rich-content', 'accordion-wrapper', 'max-w-none', 'prose')))
                 for html, soup, url in ((en_html, en, ar_url.replace(ORIGIN + '/ar', ORIGIN + '/en', 1)), (ar_html, ar, ar_url))]
        # Shared English-only recognizers append these outside the article. Map chrome separately.
        sections = [p['source_sections'] for p in packs]
        shapes = [[tuple(block_shape(b) for b in s['blocks']) for s in rows] for rows in sections]
        if shapes[0] != shapes[1]:
            issues.append({'locator': 'article', 'reason': 'English and Arabic article structures differ',
                           'english_sections': len(sections[0]), 'arabic_sections': len(sections[1])})
        else:
            for index, (left, right) in enumerate(zip(*sections)):
                add(left['heading'], right['heading'], f'article:{index}:heading')
                add(left['body'], right['body'], f'article:{index}:body')
                for bi, (a, b) in enumerate(zip(left['blocks'], right['blocks'])):
                    prefix = f'article:{index}:block:{bi}'
                    if a['type'] in ('heading', 'paragraph'):
                        add(a['text'], b['text'], prefix)
                    elif a['type'] == 'list':
                        for ci, (x, y) in enumerate(zip(a['items'], b['items'])):
                            add(x, y, f'{prefix}:item:{ci}')
                    elif a['type'] == 'table':
                        for ri, (row_a, row_b) in enumerate(zip(a['rows'], b['rows'])):
                            for ci, (x, y) in enumerate(zip(row_a, row_b)):
                                add(x, y, f'{prefix}:cell:{ri}:{ci}')
                    for x in a.get('links', []):
                        targets = [y['label'] for y in b.get('links', []) if link_identity(y['href']) == link_identity(x['href'])]
                        if len(set(targets)) == 1:
                            add(x['label'], targets[0], prefix + ':link:' + link_identity(x['href']))
            # Structured FAQ entries must have the same count; answers still pass field QA.
            if len(packs[0]['faqs']) == len(packs[1]['faqs']):
                for i, (a, b) in enumerate(zip(packs[0]['faqs'], packs[1]['faqs'])):
                    add(a[0], b[0], f'faq:{i}:question')
                    add(a[1], b[1], f'faq:{i}:answer')
    except MissingEditorialContent:
        pass  # Directories / static pages use the structural main-content mapping below.
    except ValueError as exc:
        issues.append({'locator': 'article', 'reason': str(exc)})

    # Same tag skeleton + stable link destinations, excluding live fixtures/scripts.
    # Applies to shared chrome and static prose, never page-wide positional zip.
    def named_regions(soup):
        regions = {}
        for tag in ('header', 'footer', 'nav', 'article', 'main'):
            nodes = soup.find_all(tag)
            if len(nodes) == 1:
                regions[tag] = nodes[0]
        by_style = defaultdict(list)
        for node in soup.find_all(lambda node: node.name == 'section' or set(node.get('class') or []).intersection({'max-w-none', 'prose'})):
            classes = ' '.join(sorted(node.get('class') or []))
            if classes:
                by_style[node.name + ':' + classes].append(node)
        for style, nodes in by_style.items():
            if len(nodes) == 1:
                regions['style:' + style] = nodes[0]
        for node in soup.find_all(id=True):
            if node['id'] and not node.find('input', attrs={'type': 'password'}):
                regions['id:' + node['id']] = node
        return regions
    left, right = named_regions(en), named_regions(ar)
    for key in sorted(left.keys() & right.keys()):
        def leaves(root):
            return [n for n in root.find_all(['h1','h2','h3','h4','p','li','a','button','label'])
                    if not n.find(['h1','h2','h3','h4','p','li','a','button','label']) and text(n)]
        a, b = leaves(left[key]), leaves(right[key])
        def shape(nodes):
            return [(n.name, link_identity(n.get('href', '')) if n.name == 'a' else '') for n in nodes]
        if shape(a) == shape(b):
            for index, (x, y) in enumerate(zip(a, b)):
                add(text(x), text(y), f'{key}:leaf:{index}')
        # Match text nodes inside identical markup, so stored blog HTML can keep
        # its links/formatting while translating prose split by inline tags.
        def text_nodes(root):
            nodes = []
            for node in root.find_all(string=True):
                if not str(node).strip() or node.parent.name in ('script', 'style', 'noscript'):
                    continue
                chain = []
                parent = node.parent
                while parent is not None and parent is not root:
                    chain.append((parent.name, link_identity(parent.get('href', '')) if parent.name == 'a' else ''))
                    parent = parent.parent
                nodes.append((tuple(chain), str(node).strip()))
            return nodes
        a_nodes, b_nodes = text_nodes(left[key]), text_nodes(right[key])
        if [shape for shape, value in a_nodes] == [shape for shape, value in b_nodes]:
            for index, ((_, x), (_, y)) in enumerate(zip(a_nodes, b_nodes)):
                add(x, y, f'{key}:text:{index}')
    return candidates, issues


def initialize_pair_worker():
    import django
    django.setup()


def refresh_cached_number_qa(saved):
    """Recover previously rejected simple number-word equivalents without reparsing HTML."""
    if saved.get('qa_version') == PAIR_QA_VERSION:
        return False
    issues = []
    seen = {(row['english'], row['arabic']) for row in saved['candidates']}
    for issue in saved['row'].get('issues', []):
        if issue.get('errors') and not pair_qa(issue['english'], issue['arabic'])['errors']:
            key = (issue['english'], issue['arabic'])
            if key not in seen:
                saved['candidates'].append({key: issue[key] for key in ('english', 'arabic', 'locator')})
                seen.add(key)
        else:
            issues.append(issue)
    saved['row'].update(issues=issues, pairs=len(saved['candidates']))
    saved['qa_version'] = PAIR_QA_VERSION
    return True


def pair_snapshot(task):
    url, page, directory, cache = task
    english = page.get('english', {})
    row = {'url': url, 'status': 'unpaired', 'pairs': 0}
    if not page.get('html_file') or not english.get('html_file'):
        row['reason'] = page.get('english_error', 'English snapshot missing')
        return row, [], english, page
    key = hashlib.sha256((PAIR_VERSION + url + english['sha256'] + page['sha256']).encode()).hexdigest()
    cached = cache / (key + '.json') if cache else None
    records = (english, page)
    paths = []
    for record in records:
        filename = record['html_file']
        if not re.fullmatch(r'[a-f0-9]{64}\.html', filename):
            raise ValueError('Invalid snapshot filename')
        paths.append(directory / filename)
    fingerprints = [[path.stat().st_size, path.stat().st_mtime_ns] for path in paths]
    saved = json.loads(cached.read_text()) if cached and cached.exists() else None
    if saved and saved.get('fingerprints') == fingerprints:
        if refresh_cached_number_qa(saved):
            from cms.content.team_source_snapshot import write_json
            write_json(cached, saved)
        return saved['row'], saved['candidates'], english, page
    blobs = []
    for record, path in zip(records, paths):
        html = path.read_bytes().decode('utf-8')
        if hashlib.sha256(html.encode()).hexdigest() != record['sha256']:
            html = html.replace('\r\n', '\n').replace('\r', '\n')
        if hashlib.sha256(html.encode()).hexdigest() != record['sha256']:
            raise ValueError('Source snapshot checksum mismatch')
        blobs.append(html)
    if saved:
        refresh_cached_number_qa(saved)
        from cms.content.team_source_snapshot import write_json
        write_json(cached, {**saved, 'fingerprints': fingerprints})
        return saved['row'], saved['candidates'], english, page
    candidates, issues = source_pair_candidates(*blobs, url)
    row.update(status='paired', pairs=len(candidates), issues=issues)
    if cached:
        from cms.content.team_source_snapshot import write_json
        write_json(cached, {'row': row, 'candidates': candidates, 'fingerprints': fingerprints, 'qa_version': PAIR_QA_VERSION})
    return row, candidates, english, page


def build_source_pairs(inventory, directory, *, cache=None, workers=1, progress=None):
    """Portable text pairs with source URLs/checksums; no foreign database IDs."""
    from contextlib import nullcontext
    from concurrent.futures import ProcessPoolExecutor
    all_candidates, evidence, report = defaultdict(set), defaultdict(list), []
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
    tasks = [(url, page, directory, cache) for url, page in sorted(inventory['pages'].items())]
    manager = ProcessPoolExecutor(max_workers=workers, initializer=initialize_pair_worker) if workers > 1 else nullcontext()
    with manager as pool:
        results = pool.map(pair_snapshot, tasks, chunksize=4) if pool else map(pair_snapshot, tasks)
        for row, candidates, english, page in results:
            url = row['url']
            for pair in candidates:
                en, ar = pair['english'], pair['arabic']
                all_candidates[en].add(ar)
                if len(evidence[en]) < 3:
                    evidence[en].append({'url': url, 'locator': pair['locator'],
                        'en_sha256': english['sha256'], 'ar_sha256': page['sha256']})
            report.append(row)
            if progress and len(report) % 25 == 0:
                progress(f"Mapped {len(report)}/{len(tasks)} source pages")
    pairs = {en: next(iter(values)) for en, values in all_candidates.items() if len(values) == 1}
    discovered = set(inventory.get('discovered_urls', []))
    complete = set(inventory['pages']) | set(inventory.get('errors', {}))
    return {'version': 1, 'origin': ORIGIN, 'locale': 'ar', 'pairs': pairs,
            'pairing_version': PAIR_VERSION, 'qa_version': PAIR_QA_VERSION,
            'source_updated_at': inventory.get('updated_at', ''), 'source_page_count': len(inventory['pages']),
            'evidence': {en: evidence[en] for en in pairs},
            'conflicts': {en: sorted(values) for en, values in all_candidates.items() if len(values) > 1},
            'pages': report, 'pending_urls': sorted(discovered - complete), 'errors': inventory.get('errors', {})}


def load_source_pairs(path):
    import gzip
    raw = path.read_bytes()
    pack = json.loads(gzip.decompress(raw) if path.suffix == '.gz' else raw)
    if pack.get('version') not in (1, 2) or pack.get('origin') != ORIGIN or pack.get('locale') != 'ar':
        raise ValueError('Unsupported Arabic source pair pack')
    if pack['version'] == 2:
        entries = pack.get('entries')
        if not isinstance(entries, list) or any(not isinstance(row, dict) or not isinstance(row.get('english'), str) for row in entries):
            raise ValueError('Invalid source translation entries')
        if len({row['english'] for row in entries}) != len(entries):
            raise ValueError('Duplicate source translation entries')
        pairs = {row['english']: row.get('arabic') for row in entries}
        evidence = {row['english']: row.get('evidence') for row in entries}
    else:
        pairs, evidence = pack.get('pairs'), pack.get('evidence')
    if not isinstance(pairs, dict) or not isinstance(evidence, dict):
        raise ValueError('Source pairs and evidence are required')
    for en, ar in pairs.items():
        if not isinstance(en, str) or not isinstance(ar, str) or not ARABIC.search(ar):
            raise ValueError('Invalid source translation')
        rows = evidence.get(en)
        if not isinstance(rows, list) or not rows:
            raise ValueError('Missing source translation evidence')
        for row in rows:
            from cms.arabic_source import source_url
            if not isinstance(row, dict) or not isinstance(row.get('url'), str) or not row['url'].startswith(ORIGIN + '/ar') or source_url(row['url']) != row['url'] or not all(
                isinstance(row.get(key), str) and re.fullmatch('[a-f0-9]{64}', row[key]) for key in ('en_sha256', 'ar_sha256')):
                raise ValueError('Invalid source translation evidence')
    return pairs
