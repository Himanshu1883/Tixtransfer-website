"""Read-only, resumable inventory of the legacy Arabic storefront."""
import re
from urllib.parse import urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree

from bs4 import BeautifulSoup

ORIGIN = 'https://www.1boxoffice.com'


def source_url(value, base=ORIGIN):
    parsed = urlsplit(urljoin(base, value))
    if parsed.scheme != 'https' or parsed.netloc != 'www.1boxoffice.com':
        return None
    if parsed.query or not (parsed.path == '/ar' or parsed.path.startswith('/ar/') or parsed.path.startswith('/sitemap/')):
        return None
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip('/'), '', ''))


def sitemap_entries(xml):
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as exc:
        raise ValueError('Invalid sitemap XML') from exc
    kind = root.tag.rsplit('}', 1)[-1]
    if kind not in ('sitemapindex', 'urlset'):
        raise ValueError('Response is not a sitemap')
    return kind, [url for node in root.findall('.//{*}loc') if (url := source_url(node.text or ''))]


def extract_page(html, url):
    visible = re.sub(r'<(script|style)\b[^>]*>.*?</\1\s*>', '', html, flags=re.I | re.S)
    soup = BeautifulSoup(visible, 'html.parser')
    def meta(name):
        node = soup.find('meta', attrs={'name': name})
        return node.get('content', '').strip() if node else ''
    canonical = soup.find('link', rel='canonical')
    headings = [node.get_text(' ', strip=True) for node in soup.find_all('h1')]
    main = soup.find('main') or soup.find('article')
    # Retain prose for editorial mapping, never import navigation or inventory HTML as CMS sections.
    paragraphs = [p.get_text(' ', strip=True) for p in main.find_all('p')] if main else []
    return {
        'source_url': url, 'seo_title': soup.title.get_text(' ', strip=True) if soup.title else '',
        'seo_description': meta('description'), 'source_robots': meta('robots'),
        'source_canonical': canonical.get('href', '') if canonical else '',
        'headings': headings, 'paragraphs': paragraphs,
        'links': sorted({link for a in soup.find_all('a', href=True) if (link := source_url(a['href'], url)) and '/sitemap/' not in link}),
    }
