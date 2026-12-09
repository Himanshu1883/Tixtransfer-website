"""Propagate an explicit admin CMS slug edit into stored public identifiers/links."""
from django.conf import settings
from django.db.models import Q, TextField
from django.db.models.functions import Cast
from urllib.parse import urlsplit, urlunsplit

from cms.models import NavItem, PageSection, SectionItem, SitePage
from cms.pages.entity_storefront_href import sync_storefront_href_to_catalog_row, clear_entity_page_href_index_cache


def rename_page(page, old):
    from cms.seo_routes import page_path
    previous = SitePage.objects.get(pk=page.pk)
    old_public_path = page_path(previous)
    new = page.slug
    extra = dict(page.extra or {})
    mapping = {'/'+old:'/'+new}
    for key in ('category_slug','storefront_slug','venue_slug'):
        if extra.get(key):
            prior = extra[key]
            public_new = new.removesuffix('-tickets').removesuffix('-seating-plan') if key == 'venue_slug' else new
            extra[key] = public_new
            mapping['/'+prior] = '/'+new
            if key == 'venue_slug':
                mapping['/venues/'+prior] = '/venues/'+public_new
                mapping['/venues/'+prior+'/seating-plan'] = '/venues/'+public_new+'/seating-plan'
    prior_href = extra.get('storefront_href')
    if prior_href:
        mapping[prior_href] = '/'+new
    if extra.get('entity_kind') in ('team','tournament','artist'):
        extra['storefront_href'] = '/'+new
        extra['storefront_slug'] = new
    hosts = {'localhost', '127.0.0.1', '1boxoffice.com', 'www.1boxoffice.com', 'sandbox.1boxoffice.com'}
    try:
        hosts.add(urlsplit(getattr(settings, 'FRONTEND_URL', '')).hostname)
    except ValueError:
        pass

    def rewrite(value):
        if isinstance(value, dict): return {k:rewrite(v) for k,v in value.items()}
        if isinstance(value, list): return [rewrite(v) for v in value]
        if isinstance(value, str) and value.lstrip().lower().startswith(('/', 'https://', 'http://')):
            try:
                parts = urlsplit(value)
                if parts.netloc and parts.hostname not in hosts: return value
            except ValueError:
                # Imported CMS text/links must not abort an unrelated slug save.
                return value
            for prefix in ('','/en','/ar'):
                for before, after in mapping.items():
                    if parts.path == prefix+before: return urlunsplit((parts.scheme, parts.netloc, prefix+after, parts.query, parts.fragment))
        return value
    page.extra = rewrite(extra)
    if page.page_type == SitePage.TYPE_ENTITY_DETAIL:
        aliases = set(extra.get('storefront_aliases') or [])
        aliases.add('/' + old)
        if prior_href:
            aliases.add(prior_href)
        page.extra['storefront_aliases'] = sorted(aliases - {'/' + new})
    # Let the database select potential references instead of loading every CMS
    # content pack/card into Python on a web request. Matching remains exact below.
    # Tokens without '/' also find legacy JSON with escaped slashes.
    tokens = {part for before in mapping for part in before.split('/') if part}
    def candidates(queryset, fields=(), additional=None):
        predicate = Q(pk__in=[])
        for token in tokens:
            predicate |= Q(_rename_extra_text__contains=token)
            for field in fields:
                predicate |= Q(**{field + '__contains': token})
        if additional is not None: predicate |= additional
        return queryset.annotate(_rename_extra_text=Cast('extra', TextField())).filter(predicate)

    paired_venue = None
    if extra.get('entity_kind') == 'venue' and extra.get('venue_slug') and extra.get('catalog_id'):
        paired_venue = Q(extra__entity_kind='venue', extra__catalog_id=extra['catalog_id'])
    for other in candidates(SitePage.objects.exclude(pk=page.pk), additional=paired_venue).iterator(chunk_size=200):
        updated = rewrite(other.extra or {})
        if paired_venue is not None and (other.extra or {}).get('entity_kind') == 'venue' and (other.extra or {}).get('catalog_id') == extra.get('catalog_id'):
            updated['venue_slug'] = extra['venue_slug']
        if updated != other.extra:
            other.extra = updated
            other.save(update_fields=['extra', 'updated_at'])
    for model, fields in ((NavItem,('href','extra')), (PageSection,('cta_href','extra')), (SectionItem,('href','extra'))):
        for row in candidates(model.objects.all(), tuple(field for field in fields if field != 'extra')).iterator(chunk_size=200):
            changed=[]
            for field in fields:
                before=getattr(row,field); after=rewrite(before)
                if before!=after: setattr(row,field,after);changed.append(field)
            if changed: row.save(update_fields=changed+['updated_at'])
    sync_storefront_href_to_catalog_row(entity_kind=extra.get('entity_kind',''), catalog_id=str(extra.get('catalog_id') or extra.get('entity_id') or ''), storefront_href=extra.get('storefront_href',''))
    clear_entity_page_href_index_cache()
    from cms.slug_redirects import record_slug_redirects
    record_slug_redirects(page, old_public_path, page_path(page))
