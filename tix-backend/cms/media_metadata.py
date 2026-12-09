"""One public media contract for the editor, CMS responses and storefront."""
from __future__ import annotations

from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

from django.db.models import Q

from cms.media_assets import asset_public_url, public_image_variants
from cms.models import CmsMediaAsset


def serialize_media(asset, request=None, *, locale=None):
    locale = locale or getattr(request, 'locale', 'en')
    def localized(field):
        return (getattr(asset, field + '_ar') or getattr(asset, field)) if locale == 'ar' else getattr(asset, field)
    url = asset_public_url(asset, request)
    title, caption = localized('title'), localized('caption')
    alt = '' if asset.decorative else localized('alt_text')
    schema = {'@type': 'ImageObject', '@id': url + '#image', 'contentUrl': url, 'url': url}
    for key, value in (('name', title), ('description', alt), ('caption', caption),
                       ('creditText', asset.rights_owner), ('copyrightNotice', asset.rights),
                       ('width', asset.width), ('height', asset.height)):
        if value:
            schema[key] = value
    # Rights owners can be people or companies; do not invent a schema type.
    if asset.rights_owner:
        schema['copyrightHolder'] = {'name': asset.rights_owner}
    return {
        'id': str(asset.pk), 'url': url, 'title': title,
        'seo_filename': asset.seo_filename, 'original_name': asset.original_name,
        'alt_text': alt, 'caption': caption, 'decorative': asset.decorative,
        'rights_owner': asset.rights_owner, 'rights': asset.rights,
        'width': asset.width, 'height': asset.height, 'content_type': asset.content_type,
        'byte_size': asset.byte_size, 'variants': public_image_variants(asset, request),
        'structured_data': schema,
    }


class _ImageSources(HTMLParser):
    def __init__(self, urls):
        super().__init__()
        self.urls = urls

    def handle_starttag(self, tag, attrs):
        if tag == 'img':
            self.urls.update(value for key, value in attrs if key == 'src' and value)


def media_for_payload(payload, request=None):
    """Resolve all referenced media in a single DB lookup, including JSON/HTML images."""
    urls = set()
    parser = _ImageSources(urls)
    def collect(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key not in ('media', 'structured_data'):
                    collect(child)
        elif isinstance(value, (list, tuple)):
            for child in value:
                collect(child)
        elif isinstance(value, str):
            if value.startswith(('https://', 'http://', '/')) and '<' not in value:
                urls.add(value)
            elif '<img' in value.lower():
                parser.feed(value)
    collect(payload)
    files, library_paths = set(), set()
    file_aliases, library_aliases = {}, {}
    from cms.site_images import hosted_name
    from cms.site_image_catalog import pick_dest_for_name
    for url in urls:
        try:
            path = unquote(urlsplit(url).path)
        except ValueError:
            continue
        file = 'cms/' + path.split('/cms/', 1)[1] if '/cms/' in path else ''
        library = path[len('/images/'):] if path.startswith('/images/') else hosted_name(url)
        libraries = {library, pick_dest_for_name(library)} - {None, ''} if library else set()
        files.add(file)
        library_paths.update(libraries)
        if file:
            file_aliases.setdefault(file, set()).add(url)
        for library_path in libraries:
            library_aliases.setdefault(library_path, set()).add(url)
    files.discard('')
    if not files and not library_paths:
        return []
    rows = CmsMediaAsset.objects.filter(Q(file__in=files) | Q(library_path__in=library_paths)).exclude(file='')
    result = []
    for asset in rows:
        metadata = serialize_media(asset, request)
        metadata['aliases'] = sorted({
            metadata['url'],
            *file_aliases.get(asset.file.name, ()),
            *library_aliases.get(asset.library_path, ()),
        })
        result.append(metadata)
    return result


def attach_media_metadata(payload, request):
    if not isinstance(payload, dict):
        return payload
    media = media_for_payload(payload, request)
    if not media:
        return payload
    result = {**payload, 'media': media}
    if isinstance(payload.get('seo'), dict):
        seo = dict(payload['seo'])
        existing = seo.get('structured_data') or {}
        graph = list(existing.get('@graph', [])) if isinstance(existing, dict) else []
        if isinstance(existing, dict) and existing.get('@type'):
            graph.append(existing)
        ids = {node.get('@id') for node in graph if isinstance(node, dict)}
        graph.extend(row['structured_data'] for row in media if row['structured_data']['@id'] not in ids)
        seo['structured_data'] = {'@context': 'https://schema.org', '@graph': graph}
        result['seo'] = seo
    return result


def page_media_references(page, locale='en'):
    """Read image references without rebuilding live prices or catalogue event lists."""
    from cms.public_cache import get_cached_page_payload
    cached = get_cached_page_payload(page.slug, locale)
    if cached is not None:
        return cached
    from cms.services import public_section_extra
    payload = {'id': page.pk, 'slug': page.slug, 'extra': page.extra,
               'seo': {'image_url': page.seo_image_url}, 'sections': []}
    from django.db.models import Prefetch
    from cms.models import SectionItem
    items = SectionItem.objects.filter(is_visible=True).only(
        'id', 'section_id', 'image_url', 'bg_image', 'body', 'extra', 'is_visible')
    sections = page.sections.filter(is_visible=True).only(
        'id', 'page_id', 'key', 'body', 'background_image_url', 'extra'
    ).prefetch_related(Prefetch('items', queryset=items))
    for section in sections:
        payload['sections'].append({
            'id': section.pk, 'key': section.key, 'body': section.body,
            'background_image_url': section.background_image_url,
            'extra': public_section_extra(section, page),
            'items': [{'id': item.pk, 'image_url': item.image_url, 'bg_image': item.bg_image,
                       'body': item.body, 'extra': item.extra}
                      for item in section.items.all() if item.is_visible],
        })
    from cms.i18n import localize_page_payload
    return localize_page_payload(payload, locale)
