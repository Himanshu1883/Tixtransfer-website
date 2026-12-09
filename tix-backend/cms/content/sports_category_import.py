"""Import a sports category's editorial copy from the live storefront (www.1boxoffice.com).

``extract_category_copy(html)`` parses the live page (e.g. /en/basketball-tickets) into the
category page's section shapes (the /sports-tickets hub's keys); ``apply_category_copy(page, copy)``
writes it into the page's sections. Headings the hub has no section for (e.g. "What You Can Buy
Basketball Tickets For", "FIBA Basketball World Cup 2027 Tickets") become rich-text sections of
their own, keyed by the heading's slug, so nothing on the live page is dropped.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Tag
from django.db import transaction
from django.utils.text import slugify

from cms.models import PageSection, SectionItem, SitePage
from cms.preserve import is_cms_preserved

LIVE_SITE_BASE = 'https://www.1boxoffice.com/en'

# Live heading → hub section key. Checked in order; anything unmatched becomes a rich-text section.
HEADING_KEY_RULES: tuple[tuple[str, str], ...] = (
    (r'what drives .*prices', 'ticket-prices'),
    (r'ticket types|ticket options|seating guide', 'ticket-types'),
    (r'delivery and entry|delivery & entry', 'delivery-entry'),
    (r'^how to buy', 'how-to-buy'),
    (r'^tips for', 'buying-tips'),
    (r'international fans|international buyers', 'international-fans'),
    (r'frequently asked|\bfaqs?\b', 'faqs'),
    (r'^related ', 'related-pages'),
)

# Sections that are rendered as rich text (paragraphs, tables, lists, links): the new ones.
RICH_TEXT_LAYOUT = 'rich_text'

_STEP_LABEL = re.compile(r'^\s*step\s*\d+\s*$', re.I)
_FAQ_NUMBER = re.compile(r'^\s*\d+[.)]\s*')


def extract_exact_category_copy(html: str, slug: str, source_url: str) -> dict[str, Any]:
    """Keep the complete article in ordered blocks, using the shared source parser."""
    from cms.content.tournament_storefront_import import extract_storefront_pack
    from cms.content.team_storefront_import import include_missing_faqs

    pack = extract_storefront_pack(html, slug, source_url,
        editorial_selector='.container > .rich-content, .accordion-wrapper', include_team_intro=True)
    include_missing_faqs(pack)
    for spec in pack['source_sections']:
        for block in spec['blocks']:
            for link in block.get('links', []):
                link['href'] = storefront_href(link['href'])
        if spec.get('cta_href'):
            spec['cta_href'] = storefront_href(spec['cta_href'])
    hero = pack['source_sections'][0]
    sections = {}
    for spec in pack['source_sections'][1:]:
        if spec['key'] == 'reviews':
            continue  # The review widget remains live.
        key = 'source-' + spec['key'].removeprefix('source-')
        sections[key] = {
            'heading': spec['heading'], 'body': spec['body'],
            'cta_label': spec.get('cta_label', ''), 'cta_href': spec.get('cta_href', ''),
            'extra': {'layout': RICH_TEXT_LAYOUT, 'blocks': spec['blocks'],
                      'source_url': source_url, 'fixture_pricing': {'mode': 'manual'}},
        }
    return {'exact_source': True, 'source': pack['source'], 'title': hero['heading'],
            'seo': {'title': pack['seo_title'], 'description': pack['seo_description']},
            'hero_body': hero['body'], 'hero_blocks': hero['blocks'],
            'intro': [], 'sections': sections, 'order': list(sections)}


def fetch_live_html(page_slug: str, *, timeout: int = 30) -> str:
    import requests

    response = requests.get(
        f'{LIVE_SITE_BASE}/{page_slug}',
        headers={'User-Agent': 'Mozilla/5.0 (1BoxOffice CMS import)'},
        timeout=timeout,
    )
    response.raise_for_status()
    return response.text


def storefront_href(href: str) -> str:
    """Live-site link → this storefront's path: same paths (/basketball-tickets, /f1-tickets …),
    without the /en or /ar prefix (the storefront adds the reader's own)."""
    parts = urlsplit(href or '')
    if (parts.netloc and parts.hostname not in ('1boxoffice.com', 'www.1boxoffice.com')) or parts.scheme not in ('', 'http', 'https'):
        return href
    path = re.sub(r'^/(en|ar)(?=/|$)', '', parts.path or '') or '/'
    return path + ('?' + parts.query if parts.query else '') + ('#' + parts.fragment if parts.fragment else '')


def _text(node: Tag) -> str:
    return re.sub(r'\s+', ' ', node.get_text(' ', strip=True)).strip()


def _markdown(node: Tag) -> str:
    """Inline text with links as [text](href) and bold as **text** (the storefront's RichText)."""
    out: list[str] = []
    for child in node.children:
        if isinstance(child, Tag):
            if child.name == 'a' and child.get('href'):
                out.append(f'[{_text(child)}]({storefront_href(child["href"])})')
            elif child.name in ('strong', 'b'):
                out.append(f'**{_text(child)}**')
            elif child.name == 'br':
                out.append(' ')
            else:
                out.append(_markdown(child))
        else:
            out.append(str(child))
    return re.sub(r'\s+', ' ', ''.join(out)).strip()


def _table(node: Tag) -> dict[str, Any]:
    rows = [[_text(cell) for cell in tr.find_all(['th', 'td'])] for tr in node.find_all('tr')]
    rows = [row for row in rows if any(row)]
    if not rows:
        return {'columns': [], 'rows': []}
    return {'columns': rows[0], 'rows': rows[1:]}


def _section_key(heading: str) -> str:
    lowered = heading.lower().strip()
    for pattern, key in HEADING_KEY_RULES:
        if re.search(pattern, lowered):
            return key
    return slugify(heading)[:64] or 'section'


def _blocks(wrapper: Tag) -> list[tuple[str | None, list[Tag]]]:
    """The wrapper's content split at each <h2>: (heading or None for the lead-in, nodes)."""
    groups: list[tuple[str | None, list[Tag]]] = [(None, [])]
    for node in wrapper.find_all(recursive=False):
        if node.name == 'h2':
            groups.append((_text(node), []))
        else:
            groups[-1][1].append(node)
    return groups


def _paragraphs(nodes: list[Tag], *, markdown: bool = False) -> list[str]:
    found: list[str] = []
    for node in nodes:
        for p in [node] if node.name == 'p' else node.find_all('p'):
            value = _markdown(p) if markdown else _text(p)
            if value and not _STEP_LABEL.match(value):
                found.append(value)
    return found


def _list_items(nodes: list[Tag]) -> list[Tag]:
    return [li for node in nodes for li in ([node] if node.name == 'li' else node.find_all('li'))]


def _first_table(nodes: list[Tag]) -> Tag | None:
    for node in nodes:
        table = node if node.name == 'table' else node.find('table')
        if table is not None:
            return table
    return None


def _split_around_table(nodes: list[Tag]) -> tuple[list[Tag], list[Tag]]:
    """Nodes before the first table, and after it (the table's footnote)."""
    for index, node in enumerate(nodes):
        if node.name == 'table' or node.find('table') is not None:
            return nodes[:index], nodes[index + 1:]
    return nodes, []


def _faqs(soup: BeautifulSoup, nodes: list[Tag]) -> list[dict[str, str]]:
    """Questions and answers: the page's FAQPage JSON-LD (clean text), else the accordion."""
    script = soup.find('script', id='ld-faq')
    if script and script.string:
        try:
            data = json.loads(script.string)
            rows = [
                {
                    'title': _FAQ_NUMBER.sub('', str(entry.get('name') or '')).strip(),
                    'body': str((entry.get('acceptedAnswer') or {}).get('text') or '').strip(),
                }
                for entry in data.get('mainEntity') or []
            ]
            if rows:
                return rows
        except (ValueError, AttributeError):
            pass
    rows = []
    for node in nodes:
        for heading in node.find_all('h3'):
            details = heading.find_parent('details') or heading.find_parent('summary')
            answer = ''
            if details is not None:
                body = details.find_next_sibling() if details.name == 'summary' else details
                answer = _text(body) if body is not None else ''
                answer = answer.replace(_text(heading), '', 1).strip()
            rows.append({'title': _FAQ_NUMBER.sub('', _text(heading)).strip(), 'body': answer})
    return rows


def extract_category_copy(html: str) -> dict[str, Any]:
    """Parse the live category page into {seo, hero_body, intro, reviews, sections: {key: {...}}}."""
    soup = BeautifulSoup(html, 'html.parser')
    title = soup.find('h1')
    wrapper = soup.select_one('.accordion-wrapper')
    if title is None or wrapper is None:
        raise ValueError('No title or editorial content found; refusing an unrelated or empty page.')

    meta_description = soup.find('meta', attrs={'name': 'description'})
    copy: dict[str, Any] = {
        'title': _text(title),
        'seo': {
            'title': _text(soup.title) if soup.title else '',
            'description': (meta_description.get('content') or '').strip() if meta_description else '',
        },
        'hero_body': '',
        'intro': [],
        'sections': {},
        'order': [],
    }
    # Hero intro: the first real paragraph after the H1, before the next heading and outside the
    # editorial wrapper. (A page with no intro must not pick up later copy, e.g. the why-us cards.)
    for p in title.find_all_next(['p', 'h2']):
        if p.name == 'h2' or wrapper in p.parents:
            break
        value = _text(p)
        if len(value) > 80:
            copy['hero_body'] = value
            break

    reviews_heading = next(
        (h for h in soup.find_all('h2') if 'rated as' in _text(h).lower()),
        None,
    )
    if reviews_heading is not None:
        kicker = soup.find(string=re.compile(r'thousands trust', re.I))
        copy['reviews'] = {
            'heading': _text(reviews_heading),
            'subheading': re.sub(r'\s+', ' ', str(kicker)).strip() if kicker else '',
        }

    for heading, nodes in _blocks(wrapper):
        if heading is None:
            copy['intro'] = _paragraphs(nodes)
            continue
        key = _section_key(heading)
        section: dict[str, Any] = {'heading': heading}
        if key == 'ticket-prices':
            before, after = _split_around_table(nodes)
            paragraphs = _paragraphs(before)
            table = _first_table(nodes)
            section.update(
                body=paragraphs[0] if paragraphs else '',
                extra={
                    'intro': '\n\n'.join(paragraphs[1:]),
                    'pricing_table': _table(table) if table else {'columns': [], 'rows': []},
                    'footnote': ' '.join(_paragraphs(after)),
                },
            )
        elif key == 'ticket-types':
            before, _after = _split_around_table(nodes)
            table = _first_table(nodes)
            types_table = _table(table) if table else {'columns': [], 'rows': []}
            section.update(
                body=' '.join(_paragraphs(before)),
                extra={'types_table': types_table},
                items=[
                    {'title': row[0], 'body': row[1] if len(row) > 1 else '', 'extra': {'typical_use': row[2] if len(row) > 2 else ''}}
                    for row in types_table['rows']
                ],
            )
        elif key == 'delivery-entry':
            before, after = _split_around_table(nodes)
            table = _first_table(nodes)
            delivery_table = _table(table) if table else {'columns': [], 'rows': []}
            section.update(
                body=' '.join(_paragraphs(before)),
                extra={'delivery_table': delivery_table, 'footnote': ' '.join(_paragraphs(after))},
                items=[
                    {'title': row[0], 'body': row[1] if len(row) > 1 else '', 'extra': {'when': row[2] if len(row) > 2 else ''}}
                    for row in delivery_table['rows']
                ],
            )
        elif key == 'how-to-buy':
            steps = []
            closing: list[str] = []
            for node in nodes:
                text_node = node.select_one('.serial_txt p') if isinstance(node, Tag) else None
                if text_node is not None:
                    strong = text_node.find(['strong', 'b'])
                    step_title = _text(strong) if strong else ''
                    body = _text(text_node)
                    if step_title and body.startswith(step_title):
                        body = body[len(step_title):].strip()
                    steps.append({'title': step_title, 'body': body, 'extra': {'step': len(steps) + 1}})
                elif node.name == 'p' and _text(node):
                    closing.append(_text(node))
            section.update(items=steps, closing=' '.join(closing))
        elif key == 'buying-tips':
            section.update(
                body=' '.join(_paragraphs([node for node in nodes if node.name == 'p'])),
                items=[{'title': f'Tip {index}', 'body': _text(li)} for index, li in enumerate(_list_items(nodes), start=1)],
            )
        elif key == 'international-fans':
            section.update(body='\n\n'.join(_paragraphs(nodes)))
        elif key == 'faqs':
            # The data-source line after the questions becomes the footnote.
            trailing = [node for node in nodes if node.name == 'p']
            section.update(
                items=_faqs(soup, nodes),
                extra={'footnote': ' '.join(_text(p) for p in trailing if _text(p))},
            )
        elif key == 'related-pages':
            items = []
            for li in _list_items(nodes):
                link = li.find('a', href=True)
                name = _text(link) if link else _text(li)
                detail = _text(li)
                if link is not None and detail.startswith(name):
                    detail = detail[len(name):].strip()
                items.append(
                    {
                        'title': name,
                        'body': detail[:1].upper() + detail[1:] if detail else '',
                        'href': storefront_href(link['href']) if link else '',
                    }
                )
            section.update(items=items)
        else:
            # A section the hub doesn't have: kept as rich text (paragraphs, tables, lists, links).
            parts: list[str] = []
            for node in nodes:
                if node.name == 'p':
                    value = _markdown(node)
                    if value:
                        parts.append(value)
                elif node.name in ('ul', 'ol'):
                    parts.append('\n'.join(f'* {_markdown(li)}' for li in node.find_all('li', recursive=False)))
                elif node.name == 'h3':
                    parts.append(f'### {_text(node)}')
                elif node.name == 'table' or node.find('table') is not None:
                    table = _table(node if node.name == 'table' else node.find('table'))
                    if table['columns']:
                        lines = ['| ' + ' | '.join(table['columns']) + ' |', '|' + '---|' * len(table['columns'])]
                        lines += ['| ' + ' | '.join(row) + ' |' for row in table['rows']]
                        parts.append('\n'.join(lines))
                elif _text(node):
                    parts.append(_markdown(node))
            section.update(body='\n\n'.join(parts), extra={'layout': RICH_TEXT_LAYOUT})
        copy['sections'][key] = section
        copy['order'].append(key)
    return copy


_MARKDOWN_LINK = re.compile(r'\[([^\]]+)\]\(([^)\s]+)\)')


def _unlink_missing_pages(body: str) -> str:
    """Keep a [text](/<slug>-tickets) link only when that page exists here (e.g. a Grand Prix the
    catalog doesn't carry yet becomes plain text). Re-importing restores it once the page exists.
    Other links (category pages, help pages, external sites) are kept as they are."""

    def replace(match: re.Match) -> str:
        label, href = match.group(1), match.group(2)
        slug = href.strip('/')
        if not href.startswith('/') or '/' in slug or not slug.endswith('-tickets'):
            return match.group(0)
        from cms.pages.sports_category_pages import categories_for_page_slug

        # A sports category's page is created on its first visit, so the category is enough.
        exists = SitePage.objects.filter(slug=slug, is_published=True).exists() or bool(categories_for_page_slug(slug))
        return match.group(0) if exists else label

    return _MARKDOWN_LINK.sub(replace, body or '')


def _replace_items(section: PageSection, rows: list[dict[str, Any]]) -> None:
    section.items.all().delete()
    SectionItem.objects.bulk_create(
        [
            SectionItem(
                section=section,
                title=str(row.get('title') or '')[:255],
                body=str(row.get('body') or ''),
                href=str(row.get('href') or '')[:512],
                slug=slugify(f'{section.key}-{row.get("title") or index}')[:70] + f'-{index * 10}',
                sort_order=index * 10,
                extra=dict(row.get('extra') or {}),
            )
            for index, row in enumerate(rows, start=1)
        ]
    )


def _sort_after(page: SitePage, key: str) -> int:
    section = page.sections.filter(key=key).first()
    return section.sort_order if section else 0


@transaction.atomic
def apply_category_copy(page: SitePage, copy: dict[str, Any], *, force: bool = False) -> list[str]:
    """Write imported copy into the page; returns the section keys changed. Sections an editor
    has marked as preserved (``extra.cms_preserved``) are skipped unless ``force``."""
    changed: list[str] = []

    def editable(section: PageSection) -> bool:
        return force or not is_cms_preserved(section.extra)

    def mark(section: PageSection, extra: dict[str, Any] | None = None) -> None:
        merged = {**(section.extra or {}), **(extra or {}), 'content_source': 'storefront'}
        merged.pop('copied_from', None)
        section.extra = merged

    seo = copy.get('seo') or {}
    exact = bool(copy.get('exact_source'))
    if (seo.get('title') or seo.get('description')) and (force or not is_cms_preserved(page.extra)):
        page.seo_title = seo.get('title') or page.seo_title
        page.seo_description = seo.get('description') or page.seo_description
        page.save(update_fields=['seo_title', 'seo_description', 'updated_at'])
    if exact:
        page.extra = {**(page.extra or {}), 'category_storefront_source': copy['source']}
        page.save(update_fields=['extra', 'updated_at'])

    hero = page.sections.filter(key='hero').first()
    if hero and (exact or copy.get('hero_body')) and editable(hero):
        hero.heading = copy.get('title') or hero.heading
        hero.body = copy['hero_body']
        mark(hero, {'blocks': copy.get('hero_blocks', [])} if exact else None)
        hero.save()
        changed.append('hero')
    # The storefront hero shows no intro; the events side card beside the listings carries it.
    events = page.sections.filter(key='upcoming-fixtures').first()
    if events and copy.get('hero_body') and editable(events):
        sidecard = dict((events.extra or {}).get('sidecard') or {})
        sidecard['body'] = copy['hero_body']
        mark(events, {'sidecard': sidecard})
        events.save()
        changed.append('upcoming-fixtures')

    reviews = page.sections.filter(key='reviews').first()
    if reviews and copy.get('reviews') and editable(reviews):
        reviews.heading = copy['reviews']['heading']
        reviews.subheading = copy['reviews']['subheading']
        mark(reviews)
        reviews.save()
        changed.append('reviews')

    intro = copy.get('intro') or []
    confidence = page.sections.filter(key='no-membership').first()
    if confidence and intro and editable(confidence):
        confidence.body = intro[0]
        mark(confidence, {'body_secondary': '\n\n'.join(intro[1:])})
        confidence.save()
        changed.append('no-membership')

    # Rich-text sections (live headings the hub has no key for) sit right after the section that
    # precedes them on the live page (the intro for the first ones), in the live page's order.
    anchor_order = _sort_after(page, 'no-membership')
    offset = 0
    for index, key in enumerate(copy.get('order') or []):
        data = copy['sections'][key]
        section = page.sections.filter(key=key).first()
        is_rich = (data.get('extra') or {}).get('layout') == RICH_TEXT_LAYOUT
        if section is not None and not editable(section):
            if not is_rich:
                anchor_order, offset = section.sort_order, 0
            continue
        if is_rich:
            offset += 1
            if section is None:
                section = PageSection.objects.create(page=page, key=key, sort_order=anchor_order + offset)
            else:
                section.sort_order = anchor_order + offset
        else:
            anchor_order, offset = section.sort_order if section else anchor_order, 0
            if section is None:
                section = PageSection.objects.create(page=page, key=key, sort_order=anchor_order + 1)
        section.heading = data.get('heading', section.heading)
        if 'body' in data:
            section.body = _unlink_missing_pages(data['body']) if is_rich and not exact else data['body']
        if exact:
            section.sort_order = 200 + index * 10
            section.is_visible = True
            section.cta_label = data.get('cta_label', '')
            section.cta_href = data.get('cta_href', '')
        mark(section, data.get('extra'))
        section.save()
        if 'items' in data:
            _replace_items(section, data['items'])
        changed.append(key)

        if key == 'how-to-buy' and data.get('closing'):
            banner = page.sections.filter(key='trust-banner').first()
            if banner and editable(banner):
                banner.body = data['closing']
                mark(banner)
                banner.save()
                changed.append('trust-banner')
    if exact:
        from cms.pages.sports_category_pages import CATEGORY_SECTION_ORDER, OWN_SECTION_KEYS
        legacy_editorial = set(CATEGORY_SECTION_ORDER) - set(OWN_SECTION_KEYS) - {'reviews'}
        keep = {'hero', 'upcoming-fixtures', 'upcoming-events', 'reviews', 'popular-artists',
                'browse-categories', *OWN_SECTION_KEYS, *copy['order']}
        for section in page.sections.exclude(key__in=keep):
            if (editable(section) and section.is_visible and
                    (section.key in legacy_editorial or section.key.startswith('source-') or
                     (section.extra or {}).get('content_source') == 'storefront' or
                     (section.extra or {}).get('copied_from') == 'sports-tickets')):
                section.is_visible = False
                section.save(update_fields=['is_visible', 'updated_at'])
                changed.append(section.key)
    return changed
