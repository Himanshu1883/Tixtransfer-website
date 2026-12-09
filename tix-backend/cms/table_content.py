"""Validate pasted editorial tables and retain the existing table block contract."""
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError


class TableParser(HTMLParser):
    allowed = {'table', 'caption', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td',
               'a', 'strong', 'b', 'em', 'i', 'br', 'span', 'p'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.parts = []
        self.blocks = []
        self.block = None
        self.row = None
        self.cell = None
        self.link = None

    def handle_starttag(self, tag, attrs):
        if tag not in self.allowed:
            raise ValidationError(f'The <{tag}> tag is not supported in tables.')
        if tag == 'table':
            if self.stack:
                raise ValidationError('Nested tables are not supported.')
            self.block = {'type': 'table', 'rows': [], 'links': [], 'source': 'admin_table_html'}
            self.parts = []
        elif not self.stack:
            raise ValidationError('Paste a complete <table>…</table>.')
        parent = self.stack[-1] if self.stack else None
        if tag in {'thead', 'tbody', 'tfoot', 'caption'} and parent != 'table':
            raise ValidationError('Table sections must be inside the table.')
        if tag == 'tr':
            if parent not in {'table', 'thead', 'tbody', 'tfoot'}:
                raise ValidationError('Place rows inside the table or its head/body.')
            self.row = []
        if tag in {'td', 'th'}:
            if parent != 'tr':
                raise ValidationError('Place table cells inside a <tr> row.')
            self.cell = []
        attributes = []
        for name, value in attrs:
            value = value or ''
            if name == 'class':
                attributes.append(('class', value))
            elif name in {'colspan', 'rowspan'} and tag in {'td', 'th'}:
                if not value.isdigit() or not 1 <= int(value) <= 1000:
                    raise ValidationError('Cell spans must be between 1 and 1000.')
                attributes.append((name, value))
            elif name == 'scope' and tag == 'th' and value in {'row', 'col', 'rowgroup', 'colgroup'}:
                attributes.append((name, value))
            elif name == 'href' and tag == 'a':
                value = value.strip()
                if any(ord(c) < 32 for c in value) or '\\' in value or urlsplit(value).scheme.lower() not in {'', 'http', 'https'}:
                    raise ValidationError('Table links must use http, https or a relative URL.')
                attributes.append(('href', value))
        self.parts.append('<' + tag + ''.join(f' {k}="{escape(v, quote=True)}"' for k, v in attributes) + '>')
        if tag == 'a':
            self.link = {'label': '', 'href': dict(attributes).get('href', '')}
        if tag != 'br':
            self.stack.append(tag)
        elif self.cell is not None:
            self.cell.append(' ')

    def handle_endtag(self, tag):
        if tag == 'br':
            return
        if not self.stack or self.stack[-1] != tag:
            raise ValidationError('Check the table HTML: every opening tag needs a matching closing tag.')
        self.stack.pop()
        self.parts.append(f'</{tag}>')
        if tag == 'a' and self.link is not None:
            if self.link['href']:
                self.link['label'] = ' '.join(self.link['label'].split())
                self.block['links'].append(self.link)
            self.link = None
        if tag in {'td', 'th'}:
            self.row.append(' '.join(''.join(self.cell).split()))
            self.cell = None
        if tag == 'tr':
            if not self.row:
                raise ValidationError('Each table row must contain cells.')
            self.block['rows'].append(self.row)
            self.row = None
        if tag == 'table':
            if not self.block['rows']:
                raise ValidationError('Add at least one row to the table.')
            self.block['html'] = ''.join(self.parts)
            self.blocks.append(self.block)

    def handle_data(self, data):
        if not self.stack and data.strip():
            raise ValidationError('Paste only table HTML in this field. Use Content for other text.')
        self.parts.append(escape(data))
        if self.cell is not None:
            self.cell.append(data)
        if self.link is not None:
            self.link['label'] += data


def parse_table_html(value):
    if not value.strip():
        return []
    parser = TableParser()
    try:
        parser.feed(value)
        parser.close()
    except ValueError as exc:
        raise ValidationError('Check the table links and HTML syntax.') from exc
    if parser.stack or not parser.blocks:
        raise ValidationError('Paste a complete <table>…</table> with at least one row.')
    return parser.blocks
