"""Parse live-site tournament markdown exports into JSON copy packs."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from cms.content.tournament_pack_registry import BREADCRUMB_LABELS, PACKS_DIR

_HEADING_KEY_RULES: tuple[tuple[str, str], ...] = (
    (r'\bfaqs?\b|frequently asked', 'faqs'),
    (r'standout matches', 'standout-matches'),
    (r'away tickets', 'away-tickets'),
    (r'ticket prices by', 'ticket-prices-by-club'),
    (r'\bticket prices\b', 'ticket-prices-by-club'),
    (r'euro 2028 ticket prices', 'ticket-prices-by-club'),
    (r'nations league 2026/27 ticket prices', 'ticket-prices-by-club'),
    (r'how much are', 'average-prices'),
    (r'without a uefa ballot', 'no-membership'),
    (r'schedule, key dates and format', 'season-overview'),
    (r'nations league format', 'season-overview'),
    (r'what is the uefa nations league', 'season-overview'),
    (r'roll of honour', 'winners-table'),
    (r'all-time nations league winners', 'winners-table'),
    (r'2024/25 nations league: what happened', 'previous-season'),
    (r"spain's defence", 'previous-season'),
    (r'international football before', 'related-competitions'),
    (r'final tickets', 'standout-matches'),
    (r'buy .+ by round', 'standout-matches'),
    (r'without.*membership', 'no-membership'),
    (r'when do .+ go on sale', 'when-on-sale'),
    (r'sold out', 'sold-out-guide'),
    (r'hospitality', 'hospitality'),
    (r'understanding|choosing your seats|ticket categor', 'seat-guide'),
    (r'delivery and entry', 'delivery-entry'),
    (r'how to buy', 'how-to-buy'),
    (r'tips for better', 'value-tips'),
    (r'international fans', 'international-buyers'),
    (r'the 20\d+/\d+ .+ season', 'season-overview'),
    (r'previous season|shaped demand', 'previous-season'),
    (r'most successful|winners by club', 'winners-table'),
    (r'frequently asked', 'faqs'),
    (r'other uefa|english football competitions', 'related-competitions'),
    (r'why fans choose', 'why-us'),
)


def _match_section_key(heading: str) -> str | None:
    h = heading.lower().strip()
    for pattern, key in _HEADING_KEY_RULES:
        if re.search(pattern, h):
            return key
    return None


def _extract_seo_title(text: str) -> str:
    for line in text.splitlines():
        if line.startswith('Title:'):
            return line.split(':', 1)[1].strip()
    return ''


def _split_sections(text: str) -> list[tuple[str, str]]:
    parts = re.split(r'\n## ', text)
    sections: list[tuple[str, str]] = []
    for part in parts[1:]:
        part = part.strip()
        if not part:
            continue
        lines = part.split('\n', 1)
        heading = lines[0].strip()
        body = lines[1].strip() if len(lines) > 1 else ''
        sections.append((heading, body))
    return sections


def _hero_from_text(text: str) -> tuple[str, str]:
    m = re.search(r'^#\s+(.+)$', text, re.M)
    heading = (m.group(1).strip() if m else 'Tournament Tickets')
    start = m.end() if m else 0
    rest = text[start:]
    end = rest.find('\n## ')
    block = rest[:end] if end >= 0 else rest
    paragraphs = [p.strip() for p in re.split(r'\n\n+', block) if p.strip() and not p.startswith('#')]
    body = paragraphs[0] if paragraphs else ''
    body = re.sub(r'^Champions League\s*$', '', body, flags=re.M).strip()
    return heading, body


def _parse_faqs_numbered(body: str) -> list[list[str]]:
    """Live-site FAQs: `` 1. Question`` followed by ``- answer``."""
    faqs: list[list[str]] = []
    chunks = re.split(r'\n\s*\d+\.\s+', body)
    for chunk in chunks[1:]:
        chunk = chunk.strip()
        if not chunk:
            continue
        lines = chunk.split('\n', 1)
        question = lines[0].strip().rstrip('?') + '?'
        answer = ''
        if len(lines) > 1:
            answer = re.sub(r'^\-\s*', '', lines[1].strip(), flags=re.M)
            answer = re.sub(r'\n\-\s*', ' ', answer).strip()
        if question and answer:
            faqs.append([question, answer])
    return faqs


def _parse_faqs(body: str) -> list[list[str]]:
    faqs: list[list[str]] = []
    chunks = re.split(r'\n###\s+\d+(?:\\)?\.\s*', body)
    for chunk in chunks[1:]:
        chunk = chunk.strip()
        if not chunk:
            continue
        lines = chunk.split('\n', 1)
        question = re.sub(r'\\\.', '.', lines[0].strip().rstrip('?')) + '?'
        answer = ''
        if len(lines) > 1:
            answer = re.sub(r'^\*\s*', '', lines[1].strip(), flags=re.M)
            answer = re.sub(r'\n\*\s*', ' ', answer)
        if question and answer:
            faqs.append([question, answer])
    if not faqs:
        faqs = _parse_faqs_numbered(body)
    return faqs


def _parse_steps(body: str) -> list[list[str]]:
    steps: list[list[str]] = []
    for m in re.finditer(
        r'Step\s*\d+\s*\n+\*\*(.+?)\*\*\s+(.+?)(?=\nStep\s*\d+|\Z)',
        body,
        flags=re.S,
    ):
        title = m.group(1).strip()
        body_text = re.sub(r'\s+', ' ', m.group(2).strip())
        if title and body_text:
            steps.append([title, body_text])
    if not steps:
        for m in re.finditer(
            r'Step\s*(\d+)\s*\n+(.+?)\s+(.+?)(?=\nStep\s*\d+|\Z)',
            body,
            flags=re.S,
        ):
            title = m.group(2).strip()
            body_text = re.sub(r'\s+', ' ', m.group(3).strip())
            if title and body_text:
                steps.append([title, body_text])
    return steps


def _parse_bullets(body: str) -> list[str]:
    bullets: list[str] = []
    for line in body.splitlines():
        line = line.strip()
        if line.startswith('* '):
            bullets.append(line[2:].strip())
    return bullets


def _parse_related_links(body: str) -> list[dict[str, str]]:
    links: list[dict[str, str]] = []
    for line in body.splitlines():
        line = line.strip()
        if not line.startswith('* '):
            continue
        label = line[2:].strip()
        if 'ticket' not in label.lower():
            continue
        href = '/' + re.sub(r'[^a-z0-9]+', '-', label.lower()).strip('-')
        href = href.replace('-tickets-tickets', '-tickets')
        if not href.endswith('-tickets'):
            href = href + '-tickets' if 'tickets' not in href else href
        links.append({'label': label, 'href': href})
    return links


def parse_tournament_markdown(text: str, slug: str) -> dict[str, Any]:
    label = BREADCRUMB_LABELS.get(slug, slug.replace('-tickets', '').replace('-', ' ').title())
    hero_heading, hero_body = _hero_from_text(text)
    seo_title = _extract_seo_title(text) or f'{label} Tickets | 1BoxOffice'
    sections: dict[str, dict[str, str]] = {}
    faqs: list[list[str]] = []
    steps: list[list[str]] = []
    bullets: list[str] = []
    related_links: list[dict[str, str]] = []
    data_source = ''

    for heading, body in _split_sections(text):
        key = _match_section_key(heading)
        lowered = heading.lower()
        if key is None and (lowered.startswith('faqs') or lowered.endswith('faqs')):
            key = 'faqs'
        if key is None:
            continue
        if key == 'faqs' or 'frequently asked' in heading.lower() or heading.lower().startswith('faqs '):
            key = 'faqs'
            faqs = _parse_faqs(body)
            sections[key] = {'heading': heading, 'body': body}
        elif key == 'how-to-buy':
            steps = _parse_steps(body)
            sections[key] = {'heading': heading, 'body': body}
        elif key == 'value-tips':
            bullets = _parse_bullets(body)
            sections[key] = {'heading': heading, 'body': body}
        elif key == 'related-competitions':
            related_links = _parse_related_links(body)
            sections[key] = {'heading': heading, 'body': body}
        else:
            sections[key] = {'heading': heading, 'body': body}
        if not data_source and (
            'verified against these sources' in body.lower()
            or '1boxoffice is an independent' in body.lower()
        ):
            for line in reversed(body.splitlines()):
                line = line.strip()
                if line and (
                    'verified against' in line.lower()
                    or '1boxoffice is an independent' in line.lower()
                ):
                    data_source = line.strip('_')
                    break

    short = label
    return {
        'slug': slug,
        'seo_title': seo_title,
        'seo_description': hero_body[:280] + ('…' if len(hero_body) > 280 else ''),
        'hero_heading': hero_heading if hero_heading.endswith('Tickets') else f'{short} Tickets',
        'hero_body': hero_body,
        'sections': sections,
        'faqs': faqs,
        'how_to_buy_steps': steps,
        'value_bullets': bullets,
        'related_links': related_links,
        'pricing_table': None,
        'data_source': data_source,
        'browse_teams_body': f'Browse tickets by your favourite {short} team below.',
        'featured_subheading': "Don't Miss These",
        'upcoming_heading_suffix': short,
        'breadcrumbs': [
            {'label': 'Football', 'href': '/football-tickets'},
            {'label': 'Football Leagues', 'href': '/football-tournaments'},
            {'label': short, 'href': f'/{slug}'},
        ],
    }


def write_pack(slug: str, pack: dict[str, Any]) -> Path:
    PACKS_DIR.mkdir(parents=True, exist_ok=True)
    path = PACKS_DIR / f'{slug}.json'
    path.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return path


def import_markdown_file(path: Path, slug: str) -> Path:
    text = path.read_text(encoding='utf-8')
    pack = parse_tournament_markdown(text, slug)
    return write_pack(slug, pack)


def _default_uploads_dir() -> Path:
    candidates = [
        Path.home() / '.cursor/projects/Users-himanshu-Desktop-1boxoffice-api-aws/uploads',
        Path(__file__).resolve().parents[3] / 'uploads',
    ]
    for path in candidates:
        if path.is_dir():
            return path
    return candidates[0]

IMPORT_SOURCES: dict[str, str] = {
    'champions-league-tickets': 'champions-league-tickets-0.md',
    'uefa-euro-tickets': 'uefa-euro-tickets-1.md',
    'serie-a-tickets': 'serie-a-tickets-2.md',
    'la-liga-tickets': 'la-liga-tickets-3.md',
    'europa-league-tickets': 'europa-league-tickets-4.md',
    'uefa-nations-league-tickets': 'uefa-nations-league-tickets-5.md',
    'conference-league-tickets': 'conference-league-tickets-6.md',
}


def generate_all_packs(uploads_dir: Path | None = None) -> list[Path]:
    base = uploads_dir or _default_uploads_dir()
    written: list[Path] = []
    for slug, filename in IMPORT_SOURCES.items():
        src = base / filename
        if not src.is_file():
            continue
        written.append(import_markdown_file(src, slug))
    return written
