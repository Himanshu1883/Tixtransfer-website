"""Read-only public URL lookup, cached by catalog revision; never changes catalog rows."""
from collections import Counter
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit, unquote
from django.core.cache import caches
from redis.exceptions import RedisError
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from .models import GuideEntry, PageSnapshot
from .guides import route_slug

REFERENCE_ROUTES = json.loads(Path(__file__).with_name('reference_urls.json').read_text())['routes']

DIRECTORIES = {'events':'advance-search','competitions':'tournament-tickets','clubs':'teams',
    'artists':'concerts-tickets','sports':'sports-tickets','cities':'city','venues':'stadiums'}

def local_path(value):
    parts = urlsplit(value or '')
    if parts.netloc and parts.hostname not in ('www.tixtransfer.com','tixtransfer.com','1boxoffice.com','www.1boxoffice.com'):
        return ''
    path = unquote(parts.path).strip('/')
    if path.startswith('en/'): path=path[3:]
    return path if path and '..' not in path.split('/') and not path.startswith(('api/','admin/')) else ''

def route_index():
    revisions=list(PageSnapshot.objects.order_by('key').values_list('key','requested_revision','built_revision'))
    key='public-routes:v3:'+hashlib.sha256(repr(revisions).encode()).hexdigest()
    cache=caches['storefront']
    try: index=cache.get(key)
    except (RedisError,OSError): index=None
    if index is None:
        index=build_route_index()
        try: cache.set(key,index,timeout=300)
        except (RedisError,OSError): pass
    return index

def build_route_index():
    from api.models import Event, Performer, Tournament, Category
    from cms.pages.entity_storefront_href import resolve_team_storefront_href, resolve_tournament_storefront_href
    from cms.pages.event_slug import event_storefront_slug
    from cms.slugs import storefront_slugify
    from cms.event_lifecycle import upcoming_events
    rows={}
    def add(path,target,kind,canonical):
        if path: rows.setdefault(path,{'target':target,'kind':kind,'canonical':'/en/'+canonical})
    for target,path in DIRECTORIES.items():
        add(path,target,'directory',path);add(target,target,'directory',path)
    performers=Performer.objects.in_bulk()
    tournaments=Tournament.objects.select_related('category').in_bulk()
    categories=Category.objects.in_bulk()
    for guide in GuideEntry.objects.order_by('kind','path'):
        stem=guide.path.split('/',1)[1]
        if guide.kind=='competitions':
            item=tournaments.get(guide.source_id)
            path=local_path(resolve_tournament_storefront_href(item)) if item else stem
            path=path.rsplit('/',1)[-1]
        elif guide.kind=='clubs':
            path=local_path(resolve_team_storefront_href(team_id=guide.source_id,team_name=guide.name)).rsplit('/',1)[-1]
        elif guide.kind=='artists':
            item=performers.get(guide.source_id)
            custom=local_path(item.storefront_href) if item else ''
            path='concert/'+(custom.rsplit('/',1)[-1] if custom else storefront_slugify(guide.name)+'-tickets')
        elif guide.kind=='cities': path='city/'+stem.removesuffix('-events').removesuffix('-event-tickets')+'-event-tickets'
        elif guide.kind=='venues': path='stadiums/'+stem.removesuffix('-stadium')
        else:
            item=categories.get(int(guide.source_id)) if guide.source_id.isdigit() else None
            path=item.slug if item and item.slug else stem
        if guide.kind in ('competitions','clubs','sports') and not path.endswith('-tickets'):path+='-tickets'
        verified = REFERENCE_ROUTES.get(guide.name.casefold())
        if verified and ((guide.kind=='venues' and verified.startswith('stadiums/')) or (guide.kind=='cities' and verified.startswith('city/')) or (guide.kind in ('competitions','clubs','sports') and '/' not in verified) or (guide.kind=='artists' and verified.startswith('concert/'))):
            path=verified
        if path in rows and rows[path]['target']!=guide.path:path=guide.kind+'/'+path
        add(path,guide.path,'guide',path);add(guide.path,guide.path,'guide',path)
        if guide.kind=='artists':add(path.removeprefix('concert/'),guide.path,'guide',path)
        if guide.kind=='venues':add(path+'-tickets',guide.path,'guide',path)
    all_events=Event.objects.select_related('performer_a').order_by('match_date','event_id')
    upcoming=list(upcoming_events(all_events))
    upcoming_ids={event.pk for event in upcoming}
    events=upcoming+[event for event in all_events if event.pk not in upcoming_ids]
    bases={event.pk:event_storefront_slug(event) for event in events}
    counts=Counter(bases.values())
    for event in events:
        base=bases[event.pk]
        suffix='/event/'+str(event.external_numeric_id or event.pk)
        path=base+suffix if counts[base]>1 or base in rows else base
        add(path,str(event.pk),'event',path)
        add('events/'+str(event.pk),str(event.pk),'event',path)
        add(base+suffix,str(event.pk),'event',path)
        add(base,str(event.pk),'event',path)
    return rows

def decorate(data=None, entries=None):
    index=route_index()
    def link(href):
        if not isinstance(href,str) or not href.startswith('/en/'):return href
        path,mark,query=href[4:].partition('?')
        route=index.get(path)
        return route['canonical']+(mark+query if mark else '') if route else href
    def guide(card):
        route=index.get(card.get('path',''))
        if route:card['href']=route['canonical']
    if entries is not None:
        for card in entries:guide(card)
    if data is not None:
        for event in data.get('events',[]):
            route=index.get('events/'+str(event['event_id']))
            if route:event['slug']=route['canonical'].removeprefix('/en/')
            if event.get('bg_image')==event.get('team_image_a'):event.pop('team_image_a',None)
            for key in list(event):
                if event[key] in ('',None):event.pop(key)
        for cards in data.get('navigation_groups',{}).values():
            for card in cards:guide(card)
        for section in data.get('sections',{}).values():
            if section.get('cta_href'):section['cta_href']=link(section['cta_href'])
            for card in section.get('items',[]):
                guide(card)
                if card.get('href'):card['href']=link(card['href'])
                if card.get('body','').startswith('/en/'):card['body']=link(card['body'])
        for card in data.get('city_entries',[]):guide(card)
        for key in ('cta_url','help_url'):
            if key in data.get('site',{}):data['site'][key]=link(data['site'][key])
        for menu in data.get('site',{}).get('menus',{}).values():
            for item in menu.get('items',[]):
                href=item.get('href','')
                item['href']=link(href)
    return data

@api_view(['GET'])
@permission_classes([AllowAny])
def resolve_public_route(request):
    path=request.query_params.get('path','').strip('/')
    if len(path)>512:return Response({'error':'Invalid path'},status=400)
    row=route_index().get(path)
    return Response(row or {'error':'Not found'},status=200 if row else 404)
