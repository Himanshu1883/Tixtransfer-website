"""Resolve imported fixture anchors against current inventory without changing saved copy."""
import re
from html import escape
from urllib.parse import urlsplit, urlunsplit

from cms.public_cache import memoize_catalog_rows

FIXTURE_PATH = re.compile(r'^/[a-z0-9-]+-vs-[a-z0-9-]+-tickets/?$')
OWN_HOSTS = {'1boxoffice.com', 'www.1boxoffice.com', 'uat.1boxoffice.com', 'sandbox.1boxoffice.com'}


@memoize_catalog_rows
def fixture_destinations():
    from cms.event_lifecycle import upcoming_events
    from cms.pages.event_slug import event_public_href, event_storefront_slug
    destinations = {}
    for event in upcoming_events().select_related(None).only('event_id', 'external_numeric_id', 'match_name', 'tournament_name', 'match_date').order_by('match_date', 'event_id'):
        destinations.setdefault('/' + event_storefront_slug(event), event_public_href(event))
    return destinations


def resolve_fixture_links(payload):
    # Build the index only if this payload contains a legacy match anchor.
    destinations = None
    def href(value):
        nonlocal destinations
        try:
            parts = urlsplit(value)
        except ValueError:
            return value
        if parts.scheme not in ('', 'http', 'https') or (parts.netloc and parts.hostname not in OWN_HOSTS):
            return value
        path = re.sub(r'^/(en|ar)(?=/)', '', parts.path)
        if not FIXTURE_PATH.fullmatch(path):
            return value
        if destinations is None:
            destinations = fixture_destinations()
        target = destinations.get(path.rstrip('/'))
        locale = re.match(r'^/(en|ar)(?=/)', parts.path)
        if target and locale:
            target = locale.group(0) + target
        # An imported fixture list is not inventory. Do not advertise an absent
        # fixture, switch home/away sides, or invent a ticket-selection ID.
        return urlunsplit(('', '', target, parts.query, parts.fragment)) if target else ''

    def html(value):
        # Rewrite only anchor tags, retaining text and all non-link markup.
        from html.parser import HTMLParser
        class Anchors(HTMLParser):
            def __init__(self):
                super().__init__(convert_charrefs=False)
                self.parts, self.stack = [], []
            def handle_starttag(self, tag, attrs):
                if tag != 'a':
                    self.parts.append(self.get_starttag_text()); return
                original = dict(attrs).get('href', '')
                target = href(original)
                self.stack.append(bool(target) or not original)
                if original and not target:
                    return
                if target == original:
                    self.parts.append(self.get_starttag_text()); return
                self.parts.append('<a' + ''.join(' ' + k + ('="' + escape(target if k == 'href' else v, quote=True) + '"' if v is not None else '') for k, v in attrs) + '>')
            def handle_endtag(self, tag):
                if tag != 'a' or not self.stack or self.stack.pop(): self.parts.append('</' + tag + '>')
            def handle_startendtag(self, tag, attrs): self.parts.append(self.get_starttag_text())
            def handle_data(self, value): self.parts.append(value)
            def handle_entityref(self, value): self.parts.append('&' + value + ';')
            def handle_charref(self, value): self.parts.append('&#' + value + ';')
            def handle_comment(self, value): self.parts.append('<!--' + value + '-->')
        parser = Anchors(); parser.feed(value); parser.close()
        return ''.join(parser.parts)

    def visit(value, key=''):
        if isinstance(value, dict): return {k: visit(v, k) for k, v in value.items()}
        if isinstance(value, list): return [visit(v, key) for v in value]
        if not isinstance(value, str): return value
        if key in ('href', 'cta_href'): return href(value)
        if key in ('body', 'html', 'body_html', 'content_html') and '<a' in value.lower(): return html(value)
        return value
    return visit(payload)
