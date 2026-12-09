"""Catalogue-backed sections for the homepage reference layout."""
from django.utils.text import slugify
from django.db.models import Q
from api.models import Category, Tournament
from cms.catalog.event_filters import tournament_events_filter_q
from cms.catalog.picker import category_storefront_href

CATEGORY_NAMES = ('Concerts','Formula 1','Festivals','Rugby','Tennis','Comedy','Boxing','UFC')


def category_items(extra):
    from urllib.parse import quote
    from cms.models import SitePage
    from cms.pages.catalogs.homepage import _upcoming_events
    cards = extra.get('category_cards')
    if not isinstance(cards, list):
        configured = extra.get('category_ids')
        if isinstance(configured, list):
            found = {str(c.pk): c for c in Category.objects.filter(pk__in=[v for v in configured if str(v).isdigit()])}
            categories = [found[str(v)] for v in configured if str(v) in found]
        else:
            categories = []
            for name in CATEGORY_NAMES:
                category = Category.objects.filter(name__in={'Concerts':['Concerts','Concert'],'Comedy':['Comedy','Stand Up Comedy']}.get(name,[name])).first()
                if category: categories.append(category)
        cards = [{'title': c.name, 'category_id': str(c.pk), 'query': c.name} for c in categories]
    result = []
    for index, card in enumerate(cards):
        if not isinstance(card, dict) or not card.get('title'): continue
        identity = str(card.get('category_id') or '')
        category = Category.objects.filter(pk=identity).first() if identity.isdigit() else None
        query = category.name if category else str(card.get('query') or card['title'])
        from cms.pages.catalogs.sports_category import category_subtree_ids
        aliases = {'formula 1': ['Formula 1', 'Formula One', 'F1'], 'f1': ['Formula 1', 'Formula One', 'F1'],
                   'concert': ['Concert', 'Concerts'], 'concerts': ['Concert', 'Concerts']}.get(query.casefold(), [query])
        roots = set(Category.objects.filter(name__in=aliases).values_list('pk', flat=True))
        if category:
            roots.add(category.pk)
        ids = category_subtree_ids(list(roots))
        names = set(Category.objects.filter(pk__in=ids).values_list('name', flat=True)) | set(aliases)
        count = _upcoming_events().filter(
            Q(category_id__in=ids) | Q(category_name__in=names) | Q(subcategory_name__in=names)
            | Q(parent_category_name__in=names)
        ).count()
        result.append({'id': f'category-{index}-{identity}', 'title': str(card['title']), 'subtitle': str(card.get('description') or ''),
            'body': f'{count:,} upcoming events', 'slug': slugify(card['title']),
            'href': category_storefront_href(category) if category else '/events?q=' + quote(query),
            'image_url':'', 'badge':'', 'is_visible':True, 'sort_order':index,
            'extra':{'source':'catalog', 'entity_type':'category', 'entity_id':identity, 'event_count':count, 'icon_index':card.get('icon_index'), 'accent_color':card.get('color', '')}})
    if result:
        result[0]['extra']['artists'] = performer_badges(extra)
    return result


def hero_categories(extra):
    from cms.pages.catalogs.homepage import _upcoming_events
    football=Category.objects.filter(name__iexact='Football').first()
    result=category_items(extra)
    if football and not any(str(item.get('extra', {}).get('entity_id')) == str(football.pk) for item in result):
        result=category_items({'category_ids':[str(football.pk)]})+result
    tournament_ids = extra.get('hero_tournament_ids')
    if isinstance(tournament_ids, list):
        from cms.catalog.event_counts import batch_tournament_event_counts
        from cms.pages.catalogs.homepage import _tournament_to_section_item
        from cms.pages.entity_storefront_href import resolve_tournament_storefront_href
        found = {str(row.pk): row for row in Tournament.objects.filter(pk__in=tournament_ids)}
        counts = batch_tournament_event_counts(tournament_ids)
        badges = []
        for identity in tournament_ids:
            row = found.get(str(identity))
            if row is None:
                continue
            item = _tournament_to_section_item(row, '', len(badges), event_counts=counts)
            item['id'] = 'hero-tournament-' + str(row.pk)
            item['href'] = resolve_tournament_storefront_href(row)
            badges.append(item)
        football_items = [item for item in result if football and str(item.get('extra', {}).get('entity_id')) == str(football.pk)]
        other_items = [item for item in result if item not in football_items]
        result = football_items + badges + other_items
    for index, item in enumerate(result):
        item['sort_order'] = index
    result.append({'id':'all-events','title':'All events','subtitle':'','body':'','slug':'all-events','href':'/events','image_url':'','badge':'','is_visible':True,'sort_order':99,'extra':{'event_count':_upcoming_events().count()}})
    return result


def league_team_items(extra):
    from cms.pages.catalogs.homepage import _upcoming_events
    from cms.pages.entity_storefront_href import resolve_team_storefront_href
    ids=extra.get('tournament_ids')
    if isinstance(ids,list):
        found={str(t.pk):t for t in Tournament.objects.filter(pk__in=ids)}
        tournaments=[found[str(v)] for v in ids if str(v) in found]
    else:
        tournaments=[]
        for aliases in [('Premier League','English Premier League'),('La Liga','LaLiga')]:
            row=Tournament.objects.filter(tournament_name__in=aliases).first()
            if row:tournaments.append(row)
    result=[]
    for index,tournament in enumerate(tournaments[:4]):
        panels = extra.get('league_panels') or {}
        presentation = panels.get(str(tournament.pk), {}) if isinstance(panels, dict) else {}
        presentation = presentation if isinstance(presentation, dict) else {}
        selected_teams = presentation.get('teams')
        if 'teams' not in presentation:
            teams = {}
            # Only the displayed team fields are needed, not the large supplier payload.
            rows = _upcoming_events().filter(
                tournament_events_filter_q([str(tournament.pk)])
            ).exclude(match_name__icontains='DO NOT BUY').order_by('match_date').values_list(
                'team_id_a', 'team_name_a', 'team_image_a',
                'team_id_b', 'team_name_b', 'team_image_b',
            )
            for row in rows:
                for offset in (0, 3):
                    identity, name, image = row[offset:offset + 3]
                    identity = identity or name
                    if not name:
                        continue
                    entry = teams.get(identity)
                    if entry is None:
                        teams[identity] = {'name': name, 'image': image or '', 'identity': identity, 'count': 1}
                    else:
                        entry['count'] += 1
                        if image and not entry['image']:
                            entry['image'] = image
            selected_teams = []
            # Most upcoming fixtures first (popular / in-demand clubs), then name.
            for team in sorted(teams.values(), key=lambda team: (-team['count'], team['name'].casefold()))[:6]:
                identity = team.pop('identity')
                team.pop('count', None)
                team['href'] = resolve_team_storefront_href(team_id=identity, team_name=team['name'])
                selected_teams.append(team)
        from cms.pages.catalogs.homepage import _tournament_to_section_item
        item=_tournament_to_section_item(tournament,'',index)
        item['title'] = str(presentation.get('heading') or item['title'])
        item['extra']['teams']=selected_teams
        item['extra']['empty_label'] = str(presentation.get('empty_label') or '')
        item['body']=str(presentation.get('cta_label') or f'View all {tournament.tournament_name} tickets')
        from cms.storefront_design import public_design
        item['extra']['panel_design'] = public_design({'hero_base': presentation.get('background')})
        if presentation.get('illustration') in ('football', 'stadium'):
            item['extra']['panel_illustration'] = presentation['illustration']
        result.append(item)
    return result


def badge_performers():
    """Real named catalogue acts, excluding bracket codes and football clubs."""
    from api.models import Event, Performer
    from cms.catalog.navigation import MUSIC_CATEGORY_FILTER
    music = Event.objects.filter(MUSIC_CATEGORY_FILTER)
    music_ids = set(music.values_list('performer_a_id', flat=True)) | set(music.values_list('performer_b_id', flat=True)) | set(music.values_list('team_id_a', flat=True)) | set(music.values_list('team_id_b', flat=True))
    return Performer.objects.filter(pk__in=music_ids).exclude(name='').exclude(name__iregex=r'^([0-9]+[A-Z]?|[A-Z][0-9]+|[0-9]+ [A-Z/]+|tbc|tbd|test event)$').order_by('name')



def performer_badges(extra):
    from cms.pages.catalogs.music import _performer_slug
    qs = badge_performers()
    ids = extra.get('performer_badge_ids')
    if isinstance(ids, list):
        found = {str(p.pk): p for p in qs.filter(pk__in=ids)}
        rows = [found[str(i)] for i in ids if str(i) in found]
    else:
        rows = list(qs[:8])
    return [{'id':str(p.pk), 'title':p.name, 'href':p.storefront_href or '/' + _performer_slug(p)} for p in rows]


def tournament_badges(extra, *, popular=False):
    from cms.pages.tournament_slug import tournament_page_slug
    ids = extra.get('tournament_badge_ids')
    qs = Tournament.objects.all()
    if isinstance(ids, list):
        found = {str(t.pk): t for t in qs.filter(pk__in=ids)}
        rows = [found[str(i)] for i in ids if str(i) in found]
    else:
        names = ['Europa League','Euro','Nations League','Conference League'] if popular else ['Champions League','Premier League','Euro','Serie A','Europa League','La Liga','Bundesliga','Conference League']
        rows = []
        for name in names:
            row = qs.filter(tournament_name__icontains=name).order_by('-total_match','tournament_name').first()
            if row and row.pk not in [t.pk for t in rows]: rows.append(row)
    return [{'id':str(t.pk), 'title':t.tournament_name, 'href':t.storefront_href or '/' + tournament_page_slug(t)} for t in rows]
