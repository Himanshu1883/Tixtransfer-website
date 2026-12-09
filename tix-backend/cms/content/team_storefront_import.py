"""Extract source-attributed editorial copy packs from team ticket pages."""
from __future__ import annotations

import hashlib
import json
import re

from cms.content.tournament_storefront_import import extract_storefront_pack


def extract_team_storefront_pack(html: str, slug: str, source_url: str) -> dict:
    """Reuse the site's HTML parser while keeping team sections separate from fixtures."""
    pack = extract_storefront_pack(html, slug, source_url, editorial_selector='.container > .rich-content, .accordion-wrapper', include_team_intro=True)
    pack['format'] = 'team_storefront_sections_v1'
    pack['entity_kind'] = 'team'
    # Live fixtures and catalogue sections remain dynamic. The imported hero is
    # applied to the normal hero role; every editorial block gets its own CMS row.
    for section in pack['source_sections']:
        if section['key'] == 'hero':
            continue
        section['key'] = 'source-' + section['key'].removeprefix('source-')
    include_missing_faqs(pack)
    return pack


def include_missing_faqs(pack: dict) -> None:
    """Retain source FAQ answers published only in structured data."""
    def words(value):
        return ' '.join(re.findall(r'\w+', value.casefold()))

    sections = pack['source_sections']
    if not pack.get('faqs'):
        return
    article = words(' '.join(section['heading'] + ' ' + section['body'] for section in sections))
    blocks = []
    for question, answer in pack['faqs']:
        if question and answer and (words(question) not in article or words(answer) not in article):
            blocks.extend([{'type': 'heading', 'level': 3, 'text': question},
                           {'type': 'paragraph', 'text': answer}])
    if blocks:
        sections.append({'key': 'source-structured-questions', 'heading': 'Frequently asked questions',
                         'body': '\n\n'.join(block['text'] for block in blocks), 'blocks': blocks})
        pack['source']['section_count'] = len(sections)


def combine_team_sources(packs: list[dict]) -> dict:
    """Keep distinct competition articles when several English URLs represent one team."""
    base = packs[0]
    if len(packs) == 1:
        return base

    def signature(section):
        return json.dumps([section.get('heading'), section.get('blocks'), section.get('cta_href')],
                          ensure_ascii=False, sort_keys=True)

    sections = list(base['source_sections'])
    seen = {signature(section) for section in sections}
    faqs = list(base.get('faqs', []))
    for pack in packs[1:]:
        url = pack['source']['url']
        for section in pack['source_sections']:
            if section['key'] in ('source-why-us', 'source-reviews'):
                continue
            content = signature(section)
            if content in seen:
                continue
            seen.add(content)
            suffix = hashlib.sha256(f"{url}/{section['key']}".encode()).hexdigest()[:10]
            key = f"source-{section['key'].removeprefix('source-')[:42]}-{suffix}"
            sections.append({**section, 'key': key, 'source_url': url})
        for pair in pack.get('faqs', []):
            if pair not in faqs:
                faqs.append(pair)
    return {**base, 'faqs': faqs, 'source_sections': sections,
            'source': {**base['source'], 'urls': [p['source']['url'] for p in packs],
                       'section_count': len(sections),
                       'table_count': sum(b['type'] == 'table' for s in sections for b in s.get('blocks', []))}}
