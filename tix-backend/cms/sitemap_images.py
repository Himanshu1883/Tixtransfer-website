"""Public image sources, without rendering fixtures or fetching supplier inventory."""
from html.parser import HTMLParser
from urllib.parse import urlsplit

from cms.seo import absolute_url, site_url

IMAGE_KEYS = {'image', 'image_url', 'bg_image', 'background_image', 'background_image_url',
              'hero_image', 'hero_image_url', 'map_image', 'poster', 'src'}


def saved_images(value):
    """Read explicit media fields and inline article images, not arbitrary URLs."""
    found = []
    class Images(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag == 'img':
                fields = dict(attrs)
                found.append(fields.get('src') or fields.get('data-src') or '')
    def visit(node):
        if isinstance(node, dict):
            for key, val in node.items():
                if key in {'i18n', 'translations', 'source_html', 'source_payload'}:
                    continue
                if key in IMAGE_KEYS and isinstance(val, str):
                    found.append(val)
                elif key in {'body', 'html', 'content_html', 'body_html'} and isinstance(val, str):
                    Images().feed(val)
                elif isinstance(val, (dict, list)):
                    visit(val)
        elif isinstance(node, list):
            for val in node:
                visit(val)
    visit(value)
    return found


def catalog_images(pages):
    """Reuse the storefront's batched image resolver; place photos live in their catalog."""
    from cms.catalog.catalog_entity_bg import batch_resolve_entity_bg_images
    from api.models import City, Country
    refs = []
    for page in pages:
        extra = page.extra or {}
        refs.append((extra.get('entity_kind', ''), str(extra.get('catalog_id') or extra.get('entity_id') or extra.get('event_id') or ''), extra.get('title') or page.title))
    found = batch_resolve_entity_bg_images(refs)
    for kind, model in [('city', City), ('country', Country)]:
        ids = [identity for name, identity, _ in refs if name == kind and identity.isdigit()]
        for row in model.objects.filter(pk__in=ids, is_published=True).only('pk', 'image'):
            found[(kind, str(row.pk))] = row.image
    return {page.pk: found.get(({'artist': 'performer', 'match': 'event'}.get(kind, kind), identity), '')
            for page, (kind, identity, _) in zip(pages, refs)}


def public_image_urls(values):
    result = []
    for value in values:
        if not isinstance(value, str) or not value.strip():
            continue
        from cms.image_urls import normalize_image_url
        value = normalize_image_url(value)
        if not value:
            continue
        url = absolute_url(value, site_url())
        if urlsplit(url).scheme in ('https', 'http') and url not in result:
            result.append(url)
    return result
