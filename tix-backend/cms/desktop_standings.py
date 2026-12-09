"""Validated desktop standings imports, stored on each tournament CMS page."""
import re
from copy import deepcopy
from datetime import timedelta
from urllib.parse import urlsplit
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from cms.models import SitePage

COMPETITIONS = {
    'champions-league': (('champions-league-tickets',), ('www.uefa.com',)),
    'serie-a': (('serie-a-tickets',), ('search.brave.com', 'www.legaseriea.it', 'en.legaseriea.it')),
    'ligue-1': (('ligue-1-tickets',), ('ligue1.com', 'www.ligue1.com')),
    'la-liga': (('la-liga-tickets',), ('www.laliga.com', 'search.brave.com')),
    'bundesliga': (('bundesliga-tickets',), ('www.bundesliga.com',)),
    'nations-league': (('nations-league-tickets', 'uefa-nations-league-tickets'), ('www.uefa.com', 'search.brave.com')),
    'euro-2028': (('euro-2028-tickets', 'uefa-euro-tickets'), ('www.uefa.com', 'search.brave.com')),
}
KEY = 'desktop_standings_snapshot'

def validate(payload):
    if not isinstance(payload, dict): raise ValueError('Expected an object')
    comp = payload.get('competition')
    if comp not in COMPETITIONS: raise ValueError('Unknown competition')
    source = payload.get('source', '')
    if not isinstance(source, str) or len(source) > 2048: raise ValueError('Invalid source')
    parts = urlsplit(source)
    if parts.scheme != 'https' or parts.hostname not in COMPETITIONS[comp][1] or parts.username or parts.password: raise ValueError('Invalid source')
    season = payload.get('season', '')
    if not isinstance(season, str) or not re.fullmatch(r'20\d{2}(?:\s*[/–-]\s*(?:\d{2}|20\d{2}))?', season): raise ValueError('Invalid season')
    groups = payload.get('groups')
    if not isinstance(groups, list) or not 1 <= len(groups) <= 32: raise ValueError('Invalid groups')
    if comp in ('serie-a', 'la-liga', 'bundesliga', 'champions-league', 'ligue-1') and len(groups) != 1: raise ValueError('Unexpected group count')
    if comp == 'nations-league' and {g.get('name') for g in groups if isinstance(g, dict)} != {f'Group {letter}{n}' for letter, count in (('A',4),('B',4),('C',4),('D',2)) for n in range(1,count+1)}: raise ValueError('Incomplete Nations League groups')
    if comp == 'euro-2028' and len(groups) < 6: raise ValueError('Incomplete EURO groups')
    names = set(); result = []
    for group in groups:
        if not isinstance(group, dict): raise ValueError('Invalid group')
        title = group.get('name', '')
        rows = group.get('rows')
        if not isinstance(title, str) or len(title) > 100 or not isinstance(rows, list): raise ValueError('Invalid group')
        expected = {'serie-a':20,'la-liga':20,'bundesliga':18,'ligue-1':18,'champions-league':36}.get(comp)
        if expected and len(rows) != expected: raise ValueError('Incomplete table')
        if not expected and not 3 <= len(rows) <= 6: raise ValueError('Incomplete group')
        if comp == 'nations-league' and len(rows) != (3 if title.startswith('Group D') else 4): raise ValueError('Incomplete Nations League group')
        if title in names: raise ValueError('Duplicate group')
        names.add(title); normalized = []
        for row in rows:
            if not isinstance(row, dict): raise ValueError('Invalid row')
            name = row.get('name')
            if not isinstance(name, str) or not name.strip() or len(name) > 120: raise ValueError('Invalid team')
            data = {}
            for field in ('position','played','won','drawn','lost','goalsFor','goalsAgainst','goalDifference','points'):
                value = row.get(field)
                optional_goal = ((comp == 'serie-a' and parts.hostname == 'search.brave.com') or (comp == 'ligue-1' and parts.hostname in ('ligue1.com', 'www.ligue1.com'))) and field in ('goalsFor','goalsAgainst','goalDifference') and value is None
                if not optional_goal and (type(value) is not int or not -999 <= value <= 999): raise ValueError('Invalid statistic')
                if not optional_goal and field not in ('goalDifference','points') and value < 0: raise ValueError('Invalid statistic')
                data[field] = value
            goals = (data['goalsFor'], data['goalsAgainst'], data['goalDifference'])
            if any(v is None for v in goals) and not all(v is None for v in goals): raise ValueError('Incomplete goal statistics')
            if data['played'] != data['won'] + data['drawn'] + data['lost'] or (goals[0] is not None and goals[2] != goals[0] - goals[1]): raise ValueError('Inconsistent totals')
            normalized.append({**data,'name':name.strip(), 'id':name.strip().casefold()})
        normalized.sort(key=lambda row: row['position'])
        positions = [r['position'] for r in normalized]
        valid_positions = positions == list(range(1, len(rows) + 1))
        if comp in ('champions-league', 'nations-league'):
            # UEFA uses competition ranks with ties before all tiebreakers apply.
            valid_positions = all(pos == index + 1 or (index > 0 and pos == positions[index - 1]) for index, pos in enumerate(positions))
        if not valid_positions or len({r['id'] for r in normalized}) != len(rows): raise ValueError('Invalid ranking')
        result.append({'name': title.strip(), 'rows': normalized})
    return {'competition':comp,'source':source,'season':season,'groups':result,'synced_at':timezone.now().isoformat()}

def save(data):
    slugs = COMPETITIONS[data['competition']][0]
    with transaction.atomic():
        pages = list(SitePage.objects.select_for_update().filter(slug__in=slugs))
        if not pages: raise ValueError('Tournament CMS page not found')
        for page in pages:
            page.extra = {**(page.extra or {}), KEY: data}
            page.save(update_fields=['extra', 'updated_at'])

def get_payload(comp, locale):
    if comp not in COMPETITIONS: return None
    pages = SitePage.objects.filter(slug__in=COMPETITIONS[comp][0], is_published=True)
    for page in pages:
        extra = page.extra or {}; settings = extra.get('league_standings') or {}; data = extra.get(KEY)
        if isinstance(settings, dict) and settings.get('enabled') is False: return {'enabled':False}
        if not isinstance(data, dict): continue
        when = parse_datetime(data.get('synced_at',''))
        if not when or timezone.is_naive(when): continue
        groups = deepcopy(data.get('groups', []))
        if not groups: continue
        title = page.title or comp.replace('-', ' ').title()
        return {'enabled':True,'heading':f'{title} standings','kicker':'League standings','season':data.get('season',''), 'groups':groups,'rows':groups[0]['rows'] if len(groups)==1 else [], 'refreshSeconds':300,'maxStaleSeconds':259200,'stale':timezone.now()-when>timedelta(hours=26)}
    return {'enabled':True,'unavailable':True,'rows':[], 'groups':[], 'refreshSeconds':300,'maxStaleSeconds':259200}
