"""XML sitemap index and bounded language/image maps from the public SEO feed.

Public index preserves the language/image hierarchy:
  /sitemap.xml                       -> en.xml, en_images.xml, ar.xml, ar_images.xml
  /sitemap/<lang>.xml                -> one map per group (main, tournaments, teams, matches, ...)
  /sitemap/<lang>_images.xml         -> one image map per group (<group>_images.xml)
  /sitemap/<lang>/<group>.xml        -> the group's URLs (+ hreflang alternates)
  /sitemap/<lang>/<group>_images.xml -> the group's URLs that carry images, with image:image
"""
import re
from urllib.parse import urlsplit, urlunsplit
from xml.etree.ElementTree import Element, SubElement, tostring

from django.http import HttpResponse
from django.conf import settings
from cms.api.seo_views import CmsSeoSiteView
from cms.seo import site_url

LIMIT = 1000
MAX_BYTES = 49 * 1024 * 1024  # Leave room for the XML declaration and namespace wrapper.
# <changefreq> and <priority> per sitemap group; the language homepage (/en, /ar) is always daily / 1.0.
CRAWL_HINTS = {
    'main': ('daily', '0.9'), 'tournaments': ('daily', '0.9'), 'teams': ('daily', '0.9'),
    'matches': ('daily', '0.9'), 'group_events': ('daily', '0.8'), 'other_events': ('daily', '0.8'),
    'artists': ('daily', '0.8'), 'country': ('daily', '0.9'), 'city': ('daily', '0.8'),
    'stadiums': ('weekly', '0.7'), 'stadium_seatingplans': ('weekly', '0.6'), 'blogs': ('weekly', '0.7'),
}
MAPS = ('en', 'en_images', 'ar', 'ar_images')
GROUPS = ('main', 'tournaments', 'teams', 'matches', 'group_events', 'stadiums', 'country', 'city', 'blogs', 'artists', 'other_events', 'stadium_seatingplans')
NS = 'http://www.sitemaps.org/schemas/sitemap/0.9'
# main.xml is a fixed list, the same core pages and order as www.1boxoffice.com/sitemap/<lang>/main.xml
# (with /faqs, our address for /faq, which redirects). It does not depend on the CMS pages or their
# index settings; every other group comes from the SEO feed.
STATIC_MAIN_PATHS = (
    '', '/about-us', '/contact-us', '/faqs', '/track-order', '/sell-your-tickets', '/blog',
    '/terms-and-conditions', '/privacy-policy', '/football-tournaments', '/all-tickets',
    '/football-tickets', '/music-and-show-tickets', '/sports-tickets', '/football-teams', '/venues-tickets',
)


def static_main_rows(locale):
    """The fixed main.xml rows for one language: today's date, daily, priority 0.9 (as live)."""
    from django.utils import timezone
    today = timezone.now().date().isoformat()
    origin = site_url().rstrip('/')
    return [{'url': origin + '/' + locale + path, 'last_modified': today, 'sitemap_group': 'main', 'static': True}
            for path in STATIC_MAIN_PATHS]


def group_rows(data, locale, category, images=False):
    """One group's rows for a language map: main is the fixed list, the rest come from the feed."""
    if category == 'main' and not images and getattr(settings, 'SITEMAP_STATIC_MAIN', True):
        return static_main_rows(locale)
    return [row for row in rows_for(data, locale + ('_images' if images else ''))
            if row.get('sitemap_group', 'main') == category]


def sitemap_origin():
    return (getattr(settings, 'SITEMAP_BASE_URL', '') or site_url()).rstrip('/')


def sitemap_location(value):
    from cms.seo import same_storefront_host
    if same_storefront_host(value, site_url()):
        original, origin = urlsplit(value), urlsplit(sitemap_origin())
        return urlunsplit(original._replace(scheme=origin.scheme, netloc=origin.netloc))
    return value



def in_locale(url, locale):
    """The locale's home (/en) and everything under it (/en/...)."""
    path = urlsplit(url).path.rstrip('/')
    return path == '/' + locale or path.startswith('/' + locale + '/')


# /<lang>/<public-slug>/event/<id>: a buy page. Never in the sitemap (SEO task 05): it is noindex,
# and the fixture's evergreen page /<lang>/<public-slug> is the URL to list, once per fixture.
BUY_PAGE_PATH = re.compile(r'^(/(?:en|ar)/[^/]+)/event/[^/]+/?$')


def evergreen_url(url):
    parts = urlsplit(url)
    match = BUY_PAGE_PATH.match(parts.path)
    return urlunsplit(parts._replace(path=match.group(1), query='', fragment='')) if match else url


def evergreen_rows(pages):
    """The feed's rows with buy-page URLs replaced by their evergreen page, one row per URL."""
    seen, rows = set(), []
    for row in pages:
        url = evergreen_url(row['url'])
        if url in seen:
            continue
        seen.add(url)
        if url != row['url'] or any('/event/' in (a.get('url') or '') for a in row.get('alternates', [])):
            row = {**row, 'url': url,
                   'alternates': [{**a, 'url': evergreen_url(a['url'])} for a in row.get('alternates', [])]}
        rows.append(row)
    return rows


def rows_for(data, name):
    locale = name.split('_')[0]
    return [row for row in data['pages']
            if in_locale(row['url'], locale)
            and (not name.endswith('_images') or row.get('images'))]


def split_group(group):
    """'teams_images' -> ('teams', True); 'teams' -> ('teams', False)."""
    if group and group.endswith('_images'):
        return group[:-len('_images')], True
    return group, False


def crawl_hints(row):
    """(lastmod date, changefreq, priority) for one sitemap URL."""
    from django.utils import timezone
    modified = (row.get('last_modified') or '')[:10] or timezone.now().date().isoformat()
    if row.get('static'):
        return modified, 'daily', '0.9'
    if urlsplit(row['url']).path.rstrip('/') in ('', '/en', '/ar'):
        return modified, 'daily', '1.0'
    frequency, priority = CRAWL_HINTS.get(row.get('sitemap_group', 'main'), ('weekly', '0.5'))
    return modified, frequency, priority


def url_node(row, images=False):
    node = Element('url')
    SubElement(node, 'loc').text = sitemap_location(row['url'])
    modified, frequency, priority = crawl_hints(row)
    SubElement(node, 'lastmod').text = modified
    SubElement(node, 'changefreq').text = frequency
    SubElement(node, 'priority').text = priority
    if images:
        count = 0
        for url in dict.fromkeys(row.get('images', [])):
            if urlsplit(url).scheme in ('https', 'http'):
                SubElement(SubElement(node, 'image:image'), 'image:loc').text = url
                count += 1
            if count >= 1000:
                break
    # As on www.1boxoffice.com, maps carry no hreflang links; pages declare en/ar alternates in their <head>.
    return node


def chunk_rows(rows, images=False):
    chunk, size = [], 0
    for row in rows:
        length = len(tostring(url_node(row, images), encoding='utf-8'))
        if chunk and (len(chunk) >= LIMIT or size + length > MAX_BYTES):
            yield chunk
            chunk, size = [], 0
        if length > MAX_BYTES:
            raise ValueError('A sitemap entry exceeds the XML size limit')
        chunk.append(row)
        size += length
    if chunk:
        yield chunk


def child_maps(data, name, base):
    locale, image_map = name.split('_')[0], name.endswith('_images')
    # Preserve Ajith's image-index groups and shared main.xml entry.
    categories = GROUPS[:-1] if image_map else GROUPS
    for category in categories:
        use_images = image_map and category != 'main'
        rows = group_rows(data, locale, category, use_images)
        chunks = list(chunk_rows(rows, use_images)) or [[]]
        for number, chunk in enumerate(chunks, 1):
            filename = category + ('_images' if use_images else '') + (f'-{number}' if number > 1 else '')
            yield base.rstrip('/') + '/' + locale + '/' + filename + '.xml', chunk


def xml_response(root, status=200):
    response = HttpResponse(tostring(root, encoding='utf-8', xml_declaration=True), content_type='application/xml; charset=utf-8', status=status)
    response['Cache-Control'] = 'no-store'
    return response


def add_index_entry(root, loc, rows):
    node = SubElement(root, 'sitemap')
    SubElement(node, 'loc').text = loc
    modified = [row['last_modified'][:10] for row in rows if row.get('last_modified')]  # YYYY-MM-DD
    # As on www.1boxoffice.com every entry has a <lastmod>: a map with no dated URLs (an empty
    # group such as city.xml) gets today's date.
    from django.utils import timezone
    SubElement(node, 'lastmod').text = max(modified) if modified else timezone.now().date().isoformat()


class CmsSitemapXmlView(CmsSeoSiteView):
    def get(self, request, name=None, group=None):
        if name is not None and name not in MAPS:
            return HttpResponse('Sitemap not found', status=404)
        numbered = re.fullmatch(r'(.+)-([2-9]|[1-9]\d+)', group or '')
        group_page = int(numbered.group(2)) if numbered else None
        base_group, images = split_group(numbered.group(1) if numbered else group)
        if group is not None and (base_group not in GROUPS or name not in ('en', 'ar')):
            return HttpResponse('Sitemap not found', status=404)
        data = dict(super().get(request).data['data'])
        data['pages'] = evergreen_rows(data.get('pages') or [])
        storefront = request.query_params.get('target') == 'storefront'
        if name is None:
            root = Element('sitemapindex', xmlns=NS)
            base = sitemap_origin() + '/sitemap' if storefront else request.build_absolute_uri('./').rstrip('/') + '/sitemap'
            for map_name in MAPS:
                add_index_entry(root, base + '/' + map_name + '.xml', rows_for(data, map_name))
            return xml_response(root)
        if group is None:
            # A language map (en.xml) or its image map (en_images.xml): an index of its groups.
            locale, image_map = name.split('_')[0], name.endswith('_images')
            root = Element('sitemapindex', xmlns=NS)
            base = sitemap_origin() + '/sitemap/' if storefront else request.build_absolute_uri('./')
            for loc, rows in child_maps(data, name, base):
                add_index_entry(root, loc, rows)
            return xml_response(root)
        try:
            page = group_page or int(request.query_params.get('page', '1'))
        except (ValueError, TypeError):
            return HttpResponse('Invalid sitemap page', status=400)
        rows = group_rows(data, name, base_group, images)
        if group_page and 'page' in request.query_params and request.query_params['page'] != str(group_page):
            return HttpResponse('Conflicting sitemap page', status=400)
        chunks = list(chunk_rows(rows, images))
        if page < 1 or page > max(1, len(chunks)):
            return HttpResponse('Sitemap page not found', status=404)
        # Same root as www.1boxoffice.com: page maps declare xhtml, image maps the image namespace.
        root = Element('urlset', {'xmlns': NS, 'xmlns:image': 'http://www.google.com/schemas/sitemap-image/1.1'} if images
                       else {'xmlns': NS, 'xmlns:xhtml': 'http://www.w3.org/1999/xhtml'})
        for row in chunks[page-1] if chunks else []:
            root.append(url_node(row, images))
        return xml_response(root)
