"""Links to our own site that imported copy carries as absolute www.1boxoffice.com URLs.

The storefront prefixes the visitor's locale onto site-relative links (LocaleLink), so the
storefront form of ``https://www.1boxoffice.com/en/track-order`` is ``/track-order``. A few old-site
paths were renamed on the new storefront; ``OLD_PATH_ALIASES`` maps them.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

_OWN_HOST = re.compile(r'^(?:www\.)?1boxoffice\.com$', re.I)
_LOCALE_PREFIX = re.compile(r'^/(?:en|ar)(?=/|$)')

# Old-site path -> storefront path, for pages that moved.
OLD_PATH_ALIASES = {
    '/user/register': '/register',
    '/auth/signup': '/register',
    '/fc-barcelona': '/barcelona-tickets',
    '/world-cup-2026-tickets': '/football-world-cup-tickets',
    '/events-by-city': '/cities',
    '/music-show-tickets': '/music-and-show-tickets',
    '/user/login': '/login',
    '/venues-tickets': '/venues',
    '/faq': '/faqs',
    '/sell-your-tickets': '/sell-tickets',
    '/contact-us': '/contact',
    '/football-tournaments': '/football-tickets',  # the competitions list
}

# The storefront's own routes (1boxV3 src/app, static segments only).
STOREFRONT_STATIC_PATHS = frozenset({
    '/', '/about', '/anti-spam', '/anti-spam-policy', '/argentina-tickets', '/blog', '/careers',
    '/categories/more', '/checkout', '/cities', '/competitions', '/contact', '/countries', '/events',
    '/faqs', '/football-teams', '/football-tickets', '/football-world-cup-tickets',
    '/football-world-cup/argentina-tickets', '/help', '/login', '/register', '/auth/signup', '/music-and-show-tickets', '/privacy',
    '/privacy-policy', '/reset-password', '/sell-tickets', '/sports-tickets', '/terms',
    '/terms-and-conditions', '/track-order', '/venues', '/whatsapp-support',
})


def own_site_path(href: str) -> tuple[str, str] | None:
    """(path without locale, query+fragment suffix) for an absolute link to our own site, else None."""
    try:
        parts = urlsplit(str(href or '').strip())
    except ValueError:
        return None
    if parts.scheme not in ('http', 'https') or not _OWN_HOST.match(parts.netloc or ''):
        return None
    path = _LOCALE_PREFIX.sub('', parts.path or '/').rstrip('/') or '/'
    suffix = (f'?{parts.query}' if parts.query else '') + (f'#{parts.fragment}' if parts.fragment else '')
    return OLD_PATH_ALIASES.get(path, path), suffix


def fallback_path(path: str) -> str | None:
    """The listing page standing in for an old-site page the storefront does not have, or None
    when there is no sensible one (the link is then dropped and its text kept)."""
    first = path.strip('/').split('/')[0]
    if first == 'football-world-cup':
        return '/football-world-cup-tickets'
    if first == 'user':
        return '/login'
    if first in ('cities', 'countries', 'venues', 'blog') and path.count('/') > 1:
        return f'/{first}'
    return None



def published_targets(locale='en'):
    """Resolve CMS-owned routes once per operation, without crawling or guessing URLs."""
    from cms.models import SitePage, PageLocaleRelease, SEORouteRule
    from cms.seo_routes import route_registry, normalize_path
    registry=route_registry()
    pages=SitePage.objects.filter(is_published=True)
    if locale=='ar':
        approved=PageLocaleRelease.objects.filter(locale='ar',status__in=('published','stale')).values_list('page_id',flat=True)
        pages=pages.filter(pk__in=approved)
    ids=set(pages.values_list('pk',flat=True))
    blocked={normalize_path(p) for p in SEORouteRule.objects.filter(enabled=True).values_list('source_path',flat=True)
             if not re.match(r'^/(en|ar)(/|$)',p) or p=='/'+locale or p.startswith('/'+locale+'/')}
    return {path:pk for path,pk in registry['by_path'].items() if pk in ids and path not in blocked}


def internal_path(href):
    from django.conf import settings
    from cms.seo_routes import normalize_path
    try: parts=urlsplit(href)
    except ValueError:return None
    if not href or href.startswith('#') or parts.scheme not in ('','http','https'):return None
    hosts={'1boxoffice.com','www.1boxoffice.com',urlsplit(getattr(settings,'FRONTEND_URL','')).hostname}
    if parts.netloc and parts.hostname not in hosts:return None
    if parts.username or parts.password:return None
    return normalize_path(parts.path or '/')


def localize_editorial_links(html, locale='ar', targets=None):
    """Preserve link text; omit only internal editorial anchors without a published equivalent."""
    from html import escape
    from html.parser import HTMLParser
    from cms.seo_routes import is_private_path
    targets=published_targets(locale) if targets is None else targets
    findings=[]
    class Links(HTMLParser):
        def __init__(self):super().__init__(convert_charrefs=False);self.parts=[];self.anchors=[]
        def handle_starttag(self,tag,attrs):
            if tag!='a':self.parts.append(self.get_starttag_text());return
            values=dict(attrs);href=values.get('href','');path=internal_path(href)
            if path is None or is_private_path(path):
                self.anchors.append(True);self.parts.append(self.get_starttag_text());return
            if path not in targets:
                self.anchors.append(False);findings.append({'href':href,'reason':'No published '+locale+' equivalent'});return
            parts=urlsplit(href)
            target='/'+locale+(path if path!='/' else '')
            if parts.query:target+='?'+parts.query
            if parts.fragment:target+='#'+parts.fragment
            attrs=[(key,target if key=='href' else value) for key,value in attrs]
            self.parts.append('<a'+''.join(' '+key+('="'+escape(value,quote=True)+'"' if value is not None else '') for key,value in attrs)+'>')
            self.anchors.append(True)
        def handle_endtag(self,tag):
            if tag=='a':
                if self.anchors and self.anchors.pop():self.parts.append('</a>')
            else:self.parts.append('</'+tag+'>')
        def handle_startendtag(self,tag,attrs):self.parts.append(self.get_starttag_text())
        def handle_data(self,data):self.parts.append(data)
        def handle_entityref(self,name):self.parts.append('&'+name+';')
        def handle_charref(self,name):self.parts.append('&#'+name+';')
        def handle_comment(self,data):self.parts.append('<!--'+data+'-->')
    parser=Links();parser.feed(html);parser.close()
    return ''.join(parser.parts),findings


def page_links(page, lock=False):
    from html.parser import HTMLParser
    from cms.editorial import page_rows
    from cms.models import BlogPost
    rows=page_rows(page,lock=lock)
    blog_id=(page.extra or {}).get('blog_id')
    if blog_id:
        from django.core.exceptions import ValidationError
        try:
            query=BlogPost.objects.filter(pk=blog_id)
            post=(query.select_for_update() if lock else query).first()
        except ValidationError:post=None
        if post:rows[('blog',str(post.pk))]=post
    links=[]
    class Links(HTMLParser):
        def handle_starttag(self,tag,attrs):
            if tag=='a' and dict(attrs).get('href'):links.append(dict(attrs)['href'])
    def walk(value,key=''):
        if isinstance(value,dict):
            for k,v in value.items():walk(v,k)
        elif isinstance(value,list):
            for v in value:walk(v,key)
        elif isinstance(value,str):
            if key in ('href','cta_href','url') and value.strip():links.append(value)
            elif '<a' in value.lower():Links().feed(value)
    for row in rows.values():
        for field in ('body','content_html','href','cta_href','extra'):walk(getattr(row,field,None),field)
    return sorted(set(links))


from django.db import transaction

@transaction.atomic
def scan_page_links(page, *, detailed=False):
    from cms.models import SEORouteRule, SEOIssue
    from cms.seo_routes import normalize_path,is_private_path
    from cms.seo_operations import report_issue
    from cms.models import SitePage
    page=SitePage.objects.select_for_update().get(pk=page.pk)
    locale_targets={locale:published_targets(locale) for locale in ('en','ar')}
    rules={r.source_path.rstrip('/') or '/':r for r in SEORouteRule.objects.filter(enabled=True)}
    findings=[]
    observed=[]
    results=[]
    for href in page_links(page,lock=True):
        path=internal_path(href)
        if path is None or is_private_path(path):
            results.append({'href': href, 'state': 'skipped', 'result': 'skipped',
                'detail': 'External, fragment, non-web or private destination; outside this CMS route check.', 'destination': ''})
            continue
        raw_path=urlsplit(href).path.rstrip('/') or '/'
        locale='ar' if raw_path=='/ar' or raw_path.startswith('/ar/') else 'en'
        targets=locale_targets[locale]
        rule=rules.get(raw_path) or rules.get(path)
        state=('removed' if rule.status_code in (404,410) else 'redirected') if rule else ('published' if path in targets else 'unregistered')
        descriptions={
            'published': 'Destination is a registered, published CMS page.',
            'removed': 'An enabled HTTP 404/410 rule marks this destination as removed. Update or remove the link in the page content.',
            'redirected': 'An enabled redirect rule exists. Review and link directly to the destination where appropriate.',
            'unregistered': 'No published CMS route matches. Check the destination manually; this does not prove a live 404.',
        }
        results.append({'href': href, 'state': state, 'result': 'passed' if state=='published' else 'review',
            'detail': descriptions[state], 'destination': rule.destination_path if rule else ''})
        observed.append((href,targets.get(path),state))
        if rule:
            findings.append({'href':href,'state':state,'destination':rule.destination_path})
        elif path not in targets:
            findings.append({'href':href,'state':'unregistered','destination':''})
    from django.db import transaction
    from django.utils import timezone
    from hashlib import sha256
    from cms.models import EditorialLink,EditorialLinkScan
    with transaction.atomic():
        hashes=[]
        for href,target,state in observed:
            digest=sha256(href.encode()).hexdigest();hashes.append(digest)
            EditorialLink.objects.update_or_create(source=page,href_hash=digest,defaults={'href':href[:2048],'target_id':target,'state':state,'checked_at':timezone.now()})
        EditorialLink.objects.filter(source=page).exclude(href_hash__in=hashes).delete()
        EditorialLinkScan.objects.update_or_create(page=page,defaults={'checked_at':timezone.now()})
    if findings:report_issue('internal_link_review',page,{'links':findings,'scope':'CMS registered routes; unregistered targets need review, not automatic deletion'})
    else:SEOIssue.objects.filter(page=page,kind='internal_link_review').update(state='resolved')
    if detailed:
        return {'page_id': page.pk, 'page_title': page.title,
            'checked_at': timezone.now().isoformat(), 'links': results,
            'summary': {key: sum(row['result']==key for row in results) for key in ('passed','review','skipped')},
            'total': len(results)}
    return findings


def published_alternates(page, config, approved=None, path=None):
    """One reciprocal set shared by HTML and XML, only for public equivalents."""
    from cms.seo import site_url, localized_storefront_url, absolute_url
    from cms.seo_routes import normalize_path, page_path, is_private_path
    from cms.models import SEORouteRule
    if not page.is_published or config.get('index') is False:
        return []
    controls = (page.extra or {}).get('seo_locale') or {}
    if any((controls.get(locale) or {}).get('index') is False for locale in ('en', 'ar')):
        return []
    path = page_path(page) if path is None else path
    if not path or is_private_path(path) or '/event/' in path:
        return []
    origin = site_url().rstrip('/')
    from cms.seo import canonical_url
    canonical = canonical_url(config, page) if (page.extra or {}).get('entity_kind') == 'venue' else absolute_url(config.get('canonical_url')) or absolute_url(path, site_url())
    parsed = urlsplit(canonical)
    from cms.seo import same_storefront_host
    same_storefront = same_storefront_host(canonical, origin)
    if (not same_storefront or parsed.query or parsed.fragment
            or normalize_path(parsed.path) != normalize_path(path)):
        return []
    normalized = normalize_path(path)
    en = localized_storefront_url(origin + (normalized if normalized != '/' else ''), 'en')
    ar = localized_storefront_url(en, 'ar')
    if SEORouteRule.objects.filter(enabled=True, source_path__in=[normalized, urlsplit(en).path, urlsplit(ar).path]).exists():
        return []
    if approved is None or (page.extra or {}).get('blog_id'):
        from cms.locale_release import published_arabic_available
        from cms.sitemap_eligibility import arabic_requires_release
        # Blogs need a complete Arabic article; other pages are Arabic-ready unless releases are required.
        approved = (published_arabic_available(page) if (page.extra or {}).get('blog_id') or arabic_requires_release()
                    else True)
    if not approved:
        return []
    return [{'language': lang, 'url': url} for lang, url in [('en', en), ('ar', ar), ('x-default', en)]]


def editorial_graph():
    """Recorded editorial graph only; menus and external crawling are separate evidence."""
    from collections import defaultdict,deque
    from cms.models import EditorialLink,EditorialLinkScan,SitePage
    from cms.seo_routes import PUBLIC_TYPES
    pages=list(SitePage.objects.filter(page_type__in=PUBLIC_TYPES,is_published=True).only('id','title','slug','page_type'))
    ids={p.pk for p in pages};incoming=defaultdict(set);outgoing=defaultdict(set)
    for source,target in EditorialLink.objects.filter(source_id__in=ids,target_id__in=ids,state='published').values_list('source_id','target_id'):
        if source!=target:incoming[target].add(source);outgoing[source].add(target)
    checked=dict(EditorialLinkScan.objects.filter(page_id__in=ids).values_list('page_id','checked_at'))
    depths={p.pk:0 for p in pages if p.page_type=='homepage'};queue=deque(depths)
    while queue:
        source=queue.popleft()
        for target in outgoing[source]:
            if target not in depths:depths[target]=depths[source]+1;queue.append(target)
    return {'total':len(pages),'scanned':len(checked),'complete':len(checked)==len(pages),
        'pages':[{'page':p,'incoming':len(incoming[p.pk]),'outgoing':len(outgoing[p.pk]),'depth':depths.get(p.pk),'checked_at':checked.get(p.pk)} for p in pages]}
