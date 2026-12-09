"""Resolve workbook paths without silently attaching a page to an ambiguous record."""
import re
from urllib.parse import urlsplit
from django.utils.text import slugify
from cms.editorial import EditorialError
from cms.models import SitePage, PageSection
from cms.seo_routes import normalize_path, is_private_path, page_path
from cms.slugs import unique_slug


def source_path(value):
    raw = urlsplit(value)
    path = normalize_path(value)
    if any(segment in ('.','..') for segment in raw.path.split('/')) or raw.query or raw.fragment or not re.fullmatch(r'/[a-zA-Z0-9_()/.-]+', path) or is_private_path(path):
        raise EditorialError('Use a public page URL without query strings, fragments or reserved paths.')
    return path


def catalog_lookup(category):
    from api.models import Performer, Tournament, Event, Venue, City, Country
    model = {'team': Performer, 'artist': Performer, 'tournament': Tournament, 'event': Event,
             'venue': Venue, 'city': City, 'country': Country}.get(category)
    result = {}
    if not model: return result
    for obj in model.objects.all():
        name = next((getattr(obj, f, '') for f in ('name', 'tournament_name', 'match_name') if getattr(obj, f, '')), '')
        keys = {slugify(name), slugify(name) + '-tickets'}
        for attr in ('slug', 'storefront_href'):
            value = getattr(obj, attr, '')
            if value: keys.add(normalize_path(value).strip('/'))
        for key in keys:
            result.setdefault(key, {})[str(obj.pk)] = {'id':str(obj.pk),'name':name}
    return result


def creation(values, category, catalog):
    path = source_path(values[0])
    candidates = catalog.get(path.strip('/'), {})
    record = next(iter(candidates.values()), None) if len(candidates) <= 1 else None
    title = values[4] or (record or {}).get('name') or path.strip('/').replace('-', ' ').title()
    if len(title) > 255: raise EditorialError('Page title exceeds 255 characters.')
    return {'path':path,'title':title,'category':category,'catalog':record,'values':values, 'note': 'Multiple catalog records match; creating an unlinked page.' if len(candidates)>1 else ''}


def create_page(spec, *, check_route=True):
    # Check fresh database state, not the cached route registry.
    if check_route:
        from cms.seo_routes import all_page_paths
        if spec['path'] in all_page_paths().values():
            raise EditorialError('The new URL now exists. Upload again to review that page.')
    extra = {'entity_kind':spec['category'], 'seo':{'public_path':spec['path']}}
    if spec.get('sport'): extra['sport'] = spec['sport']
    if spec['catalog']: extra['catalog_id'] = spec['catalog']['id']
    page = SitePage.objects.create(slug=unique_slug(SitePage.objects.all(),spec['path'].strip('/').replace('/','-')),
        title=spec['title'],page_type='content' if spec['category'] in ('content','other') else 'entity_detail',is_published=False,extra=extra)
    if spec['catalog'] and spec['category']=='team':
        from cms.content.team_entity_page import add_missing_team_entity_sections
        add_missing_team_entity_sections(page)
    elif spec['catalog'] and spec['category']=='tournament':
        from cms.content.tournament_entity_page import add_missing_tournament_entity_sections
        add_missing_tournament_entity_sections(page)
    if not page.sections.filter(key='hero').exists():
        PageSection.objects.create(page=page,key='hero',heading=spec['title'])
    return page


def preview_creation(spec):
    from dashboard.cms.meta_bilingual import prepare
    page = SitePage(id=0, slug='preview', title=spec['title'], page_type='content', is_published=False,
                    extra={'entity_kind':spec['category'], 'seo':{'public_path':spec['path']}})
    hero = PageSection(id=0, page=page, key='hero', heading=spec['title'])
    rows = {('page','0'):page, ('section','0'):hero}
    groups = {}
    for key, obj, fields in [(('page','0'),page,('seo_title','seo_description')), (('section','0'),hero,('heading',))]:
        groups[key] = [dict(field=f, path=None, english=getattr(obj,f), arabic='', label=f.replace('_',' ').title()) for f in fields]
    return prepare(page, spec['values'], context=(rows, {}, groups))
