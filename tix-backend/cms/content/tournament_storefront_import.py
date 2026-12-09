"""Extract complete tournament editorial sections from downloaded storefront HTML."""
from __future__ import annotations

import hashlib
import json
import re
from copy import copy
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, NavigableString
from django.utils.text import slugify

from cms.content.tournament_markdown_import import _match_section_key


class MissingEditorialContent(ValueError):
    """The source HTML has no recognized editorial area."""


def safe_source_url(value: str, source_url: str) -> str:
    if not value.strip():
        return ''
    url = urljoin(source_url, value.strip())
    return url if urlsplit(url).scheme in ('http', 'https') else ''


def extract_storefront_pack(html: str, slug: str, source_url: str, *, editorial_selector: str = '.accordion-wrapper', include_team_intro: bool = False, include_shared: bool = True, parsed_soup=None, editorial_nodes=None) -> dict:
    soup = parsed_soup if parsed_soup is not None else BeautifulSoup(html, 'html.parser')
    title = soup.find('h1')
    wrappers = editorial_nodes if editorial_nodes is not None else soup.select(editorial_selector)
    wrappers = [node for node in wrappers if not any(parent in wrappers for parent in node.parents)]
    intro = None
    if include_team_intro and title is not None:
        for node in title.find_all_next(['div', 'h2']):
            if node.name == 'h2':
                break
            if 'max-w-none' in (node.get('class') or []):
                intro = node
                break
            if node in wrappers:
                break
    # An intro selected by the broad editorial selector must appear only once.
    wrappers = [node for node in wrappers if node is not intro]
    if title is None or (not wrappers and intro is None):
        raise MissingEditorialContent('No page title/editorial content found; refusing unrelated or empty page.')
    metadata = soup.find('meta', attrs={'name': 'description'})
    hero = {'key': 'hero', 'heading': title.get_text(' ', strip=True),
            'body': '', 'blocks': []}
    logo = title.parent.find('img')
    if logo:
        hero['image_url'] = safe_source_url(logo.get('src', ''), source_url)
    sections = [hero, {'key': 'intro-marketplace', 'heading': '', 'blocks': []}]
    used = {'hero', 'intro-marketplace'}
    current = sections[-1]

    def content(node):
        return node.get_text(' ', strip=True)

    def links(node):
        return [{'label': content(a), 'href': safe_source_url(a['href'], source_url)}
                for a in node.find_all('a', href=True)
                if safe_source_url(a['href'], source_url)]

    def walk(node):
        nonlocal current
        if isinstance(node, NavigableString):
            if str(node).strip():
                current['blocks'].append({'type': 'paragraph', 'text': str(node).strip()})
            return
        tag = node.name
        if tag in ('script', 'style', 'svg', 'noscript', 'button', 'input'):
            return
        # Some live CMS articles wrap headings/tables in an invalid <p>.
        # html.parser retains that nesting; flattening the paragraph would lose
        # all table structure and section boundaries (e.g. Chelsea's first ten tables).
        block_tags = ('table', 'div', 'p', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'blockquote')
        if tag in ('p', 'blockquote') and node.find(block_tags):
            paragraph = soup.new_tag('p')
            for child in node.children:
                if getattr(child, 'name', None) in block_tags:
                    if content(paragraph):
                        walk(paragraph)
                    paragraph = soup.new_tag('p')
                    walk(child)
                else:
                    paragraph.append(copy(child))
            if content(paragraph):
                walk(paragraph)
            return
        if tag == 'h2' and node.find(block_tags):
            heading = soup.new_tag('h2')
            following = False
            for child in node.children:
                if getattr(child, 'name', None) in block_tags:
                    if not following and content(heading):
                        # Recover a source typo such as <h2>FAQs/h2> followed
                        # by the entire FAQ and fixture article inside the h2.
                        heading.string = re.sub(r'/?h2>\s*$', '', content(heading)).strip()
                        walk(heading)
                    following = True
                    walk(child)
                elif following:
                    walk(child)
                else:
                    heading.append(copy(child))
            return
        if tag in ('ul', 'ol') and any(
            getattr(child, 'name', None) not in (None, 'li')
            or (getattr(child, 'name', None) == 'li' and child.find(['h2', 'table']))
            for child in node.children
        ):
            # An unclosed source list can swallow subsequent sections. Keep
            # legitimate bullet runs, then visit the headings/tables after them.
            run = soup.new_tag(tag)
            for child in node.children:
                if getattr(child, 'name', None) == 'li' and not child.find(['h2', 'table']):
                    run.append(copy(child))
                else:
                    if run.find('li'):
                        walk(run)
                    run = soup.new_tag(tag)
                    walk(child)
            if run.find('li'):
                walk(run)
            return
        if tag == 'h2':
            heading = content(node)
            key = _match_section_key(heading) or ('source-' + slugify(heading)[:46].rstrip('-'))
            base = key
            suffix = 2
            while key in used:
                key = f'{base}-{suffix}'
                suffix += 1
            used.add(key)
            current = {'key': key, 'heading': heading, 'blocks': []}
            sections.append(current)
            return
        if tag == 'table':
            rows = [[content(cell) for cell in row.find_all(['th', 'td'], recursive=False)]
                    for row in node.find_all('tr')]
            current['blocks'].append({'type': 'table', 'rows': rows, 'links': links(node)})
        elif tag in ('ul', 'ol'):
            current['blocks'].append({'type': 'list', 'ordered': tag == 'ol',
                                      'items': [content(li) for li in node.find_all('li', recursive=False)],
                                      'links': links(node)})
        elif tag in ('p', 'h1', 'h3', 'h4', 'h5', 'h6', 'blockquote'):
            current['blocks'].append({'type': 'heading' if tag.startswith('h') else 'paragraph',
                                      'text': content(node), 'level': int(tag[1]) if tag.startswith('h') else None,
                                      'links': links(node)})
        elif tag == 'img':
            url = safe_source_url(node.get('src', ''), source_url)
            if url:
                current['blocks'].append({'type': 'image', 'url': url, 'alt': node.get('alt', '')})
        else:
            for child in node.children:
                walk(child)

    # Intro above the fixture list is separate from the long editorial wrapper.
    current = hero
    if intro is not None:
        for child in intro.children:
            walk(child)
    else:
        for node in title.find_all_next():
            if node.name == 'h2' or node in wrappers:
                break
            if node.name == 'p' and node.find_parent(class_='max-w-none'):
                walk(node)
    current = sections[1]
    for wrapper in wrappers:
        for child in wrapper.children:
            walk(child)
    editorial_present = any(row['blocks'] for row in sections)
    if include_team_intro:
        roots = ([intro] if intro is not None else []) + wrappers
        expected_tables = [
            [[content(cell) for cell in row.find_all(['th', 'td'], recursive=False)]
             for row in table.find_all('tr')]
            for root in roots for table in root.find_all('table')
        ]
        actual_tables = [block['rows'] for section in sections for block in section['blocks']
                         if block['type'] == 'table']
        if actual_tables != expected_tables:
            raise ValueError('Source table extraction is incomplete; refusing a partial team pack.')
    # Shared page copy is outside the tournament article (Trustpilot reviews are live).
    for heading in (soup.select('h2') if include_shared else []):
        label = content(heading)
        key = ('why-us' if label.startswith('Why Fans Choose 1BoxOffice') else
               'reviews' if 'rated as' in label and 'customers' in label else None)
        if key and key not in used:
            container = heading.find_parent('section')
            if container and not container.select('.accordion-wrapper'):
                current = {'key': key, 'heading': label, 'blocks': []}
                sections.append(current)
                used.add(key)
                for node in container.select('p,h3'):
                    walk(node)
                cta = container.find('a', href=True)
                if cta:
                    current.update(cta_label=content(cta), cta_href=safe_source_url(cta['href'], source_url))
                widget = container.select_one('.trustpilot-widget')
                if widget:
                    current['widget'] = {k: v for k, v in widget.attrs.items() if k.startswith('data-')}
    for section in sections:
        text = []
        for block in section['blocks']:
            if block['type'] in ('paragraph', 'heading'):
                text.append(block['text'])
            elif block['type'] == 'list':
                text.append('\n'.join('- ' + value for value in block['items']))
            elif block['type'] == 'table':
                text.append('\n'.join(' | '.join(row) for row in block['rows']))
        section['body'] = '\n\n'.join(text)
    sections = [row for row in sections if row['key'] == 'hero' or row['blocks']]
    # Exact questions and answers are also exposed as accordion items.
    faqs = []
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            schema = json.loads(script.string or '')
        except (ValueError, TypeError):
            continue
        schemas = schema if isinstance(schema, list) else [schema]
        for item in schemas:
            if isinstance(item, dict) and item.get('@type') == 'FAQPage':
                for question in item.get('mainEntity', []):
                    answer = question.get('acceptedAnswer') or {}
                    faqs.append([question.get('name', ''), BeautifulSoup(answer.get('text', ''), 'html.parser').get_text(' ', strip=True)])
    return {
        'slug': slug, 'format': 'storefront_sections_v1',
        'seo_title': content(soup.title) if soup.title else hero['heading'],
        'seo_description': metadata.get('content', '') if metadata else '',
        'hero_heading': hero['heading'], 'source_sections': sections, 'faqs': faqs,
        'source': {'url': source_url, 'fetched_at': datetime.now(timezone.utc).isoformat(),
                   'sha256': hashlib.sha256(html.encode()).hexdigest(),
                   'section_count': len(sections), 'editorial_status': 'available' if editorial_present else 'not_provided',
                   'table_count': sum(b['type'] == 'table' for s in sections for b in s['blocks'])},
    }
