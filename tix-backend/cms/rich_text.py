"""Small allowlist sanitizer for CMS-authored rich text."""
from __future__ import annotations

import re
from datetime import date
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlsplit


ALLOWED_TAGS = {
    'a', 'blockquote', 'br', 'em', 'h2', 'h3', 'h4', 'h5', 'h6', 'hr',
    'i', 'li', 'ol', 'p', 's', 'strong', 'u', 'ul',
}
BLOG_ALLOWED_TAGS = ALLOWED_TAGS | {
    'img', 'figure', 'figcaption', 'pre', 'code',
    'table', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td', 'caption',
    'div', 'details', 'summary',
}
# Article blocks the blog editor and storefront style by class (summary box, buy button, FAQ, steps, sources).
BLOG_ALLOWED_CLASSES = {
    'div': {'blog-summary', 'blog-faq', 'ticket_accordion', 'sub_united_tickets'},
    'details': {'ticket_accordion'},
    'table': {'sub_united_tickets'},
    'p': {'blog-cta', 'blog-sources'},
    'ol': {'blog-steps'},
}
VOID_TAGS = {'br', 'hr', 'img'}
DROP_CONTENT_TAGS = {'script', 'style', 'iframe', 'object', 'svg', 'math', 'template'}
BLOCK_TAGS = {'blockquote', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'p'}


def _safe_image_src(value: str) -> bool:
    value = (value or '').strip()
    if not value or '\\' in value or any(ord(char) < 32 for char in value):
        return False
    if value.startswith('/') and not value.startswith('//'):
        return True
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return parts.scheme in {'http', 'https'} and bool(parts.netloc)


def historical_attributes(attrs):
    values=dict(attrs)
    if values.get('data-historical')!='true':return {}
    try:date.fromisoformat(values.get('data-source-date',''))
    except (ValueError,TypeError):return {}
    citation=values.get('cite','')
    try:parts=urlsplit(citation)
    except ValueError:return {}
    if parts.scheme not in ('https','http') or not parts.hostname or parts.username or parts.password:return {}
    return {'data-historical':'true','data-source-date':values['data-source-date'],'cite':citation}


class _RichTextParser(HTMLParser):
    def __init__(self, allowed_tags=ALLOWED_TAGS, allowed_classes=None, preserve_anchors=False):
        super().__init__(convert_charrefs=True)
        self.preserve_anchors = preserve_anchors
        self.allowed_tags = allowed_tags
        self.allowed_classes = allowed_classes or {}
        self.output: list[str] = []
        self.stack: list[str] = []
        self.drop_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in DROP_CONTENT_TAGS:
            self.drop_depth += 1
            return
        if self.drop_depth or tag not in self.allowed_tags:
            return
        safe_attrs = []
        if tag == 'blockquote':safe_attrs.extend(historical_attributes(attrs).items())
        anchor = dict(attrs).get('id') or ''
        if self.preserve_anchors and re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,99}', anchor):
            safe_attrs.append(('id', anchor))
        if tag in self.allowed_classes:
            classes = [name for name in (dict(attrs).get('class') or '').split() if name in self.allowed_classes[tag]]
            if classes:
                safe_attrs.append(('class', ' '.join(dict.fromkeys(classes))))
        if tag == 'img':
            values = dict(attrs)
            if not _safe_image_src(values.get('src') or ''):
                return
            safe_attrs.append(('src', values['src'].strip()))
            safe_attrs.append(('alt', values.get('alt') or ''))
            for dimension in ('width', 'height'):
                raw = str(values.get(dimension) or '')
                if raw.isdigit() and 1 <= int(raw) <= 10000:
                    safe_attrs.append((dimension, str(int(raw))))
        if tag in {'td', 'th'}:
            values = dict(attrs)
            for name in ('colspan', 'rowspan'):
                raw = str(values.get(name) or '').strip()
                if raw.isdigit() and 1 <= int(raw) <= 50:
                    safe_attrs.append((name, str(int(raw))))
        if tag == 'a':
            for name, value in attrs:
                if name == 'href' and value:
                    value = value.strip()
                    try:
                        scheme = urlsplit(value).scheme.lower()
                    except ValueError:
                        continue
                    if scheme in {'', 'http', 'https', 'mailto'} and not any(ord(char) < 32 for char in value) and '\\' not in value:
                        safe_attrs.append(('href', value))
                elif name == 'title' and value:
                    safe_attrs.append(('title', value))
        self.output.append('<' + tag + ''.join(f' {name}="{escape(value, quote=True)}"' for name, value in safe_attrs) + '>')
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS and self.stack and self.stack[-1] == tag:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in DROP_CONTENT_TAGS:
            if self.drop_depth:
                self.drop_depth -= 1
            return
        if self.drop_depth or tag not in self.allowed_tags or tag in VOID_TAGS:
            return
        if tag in self.stack:
            while self.stack:
                current = self.stack.pop()
                self.output.append(f'</{current}>')
                if current == tag:
                    break

    def handle_data(self, data):
        if not self.drop_depth:
            self.output.append(escape(data))

    def close(self):
        super().close()
        while self.stack:
            self.output.append(f'</{self.stack.pop()}>')


def sanitize_rich_text(value: str | None) -> str:
    """Return semantic HTML with only text-formatting tags and safe links."""
    raw = str(value or '')
    parser = _RichTextParser()
    parser.feed(raw)
    parser.close()
    result = ''.join(parser.output).strip()
    # Plain text entered in the no-JavaScript fallback should still render as copy.
    if result and not any(f'<{tag}' in result for tag in ALLOWED_TAGS):
        result = '<p>' + result.replace('\r\n', '\n').replace('\n', '<br>') + '</p>'
    return result


def sanitize_blog_html(value: str | None) -> str:
    """Article body HTML: text formatting plus images, figures and code blocks."""
    parser = _RichTextParser(BLOG_ALLOWED_TAGS, BLOG_ALLOWED_CLASSES, preserve_anchors=True)
    parser.feed(str(value or ''))
    parser.close()
    result = ''.join(parser.output).strip()
    if result in {'<p><br></p>', '<p></p>'}:
        return ''
    if result and not any(f'<{tag}' in result for tag in BLOG_ALLOWED_TAGS):
        result = '<p>' + result.replace('\r\n', '\n').replace('\n', '<br>') + '</p>'
    return result


class _PlainTextParser(HTMLParser):
    """One line per block element or <br>. An empty block (the editor's empty line, <p></p> or
    <p><br></p>) becomes a blank line, so markdown paragraph breaks, tables and headings typed in
    the editor survive the round trip."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.current: list[str] = []
        self.block_starts: list[int] = []

    def _flush(self, keep_empty: bool = False):
        line = ''.join(self.current)
        self.current = []
        if line.strip() or keep_empty:
            self.lines.append(line)

    def handle_starttag(self, tag, attrs):
        if tag in BLOCK_TAGS:
            self._flush()
            self.block_starts.append(len(self.lines))
        elif tag in {'br', 'hr'}:
            self._flush(keep_empty=True)

    def handle_endtag(self, tag):
        if tag in BLOCK_TAGS:
            self._flush()
            start = self.block_starts.pop() if self.block_starts else len(self.lines)
            if len(self.lines) == start:
                self.lines.append('')

    def handle_data(self, data):
        self.current.append(data)

    def close(self):
        super().close()
        self._flush()


def rich_text_to_plain_text(value: str | None) -> str:
    parser = _PlainTextParser()
    parser.feed(sanitize_rich_text(value))
    parser.close()
    # The editor sends &nbsp; between words; kept as non-breaking spaces the storefront can't wrap
    # the text, and a paragraph overflows its column as one long line.
    lines = [line.replace('\u00a0', ' ').strip() for line in '\n'.join(parser.lines).splitlines()]
    # Keep at most one blank line between lines of text, none at the start or end.
    kept: list[str] = []
    for line in lines:
        if line or (kept and kept[-1]):
            kept.append(line)
    return '\n'.join(kept).strip('\n')
