"""Fetch and store the official La Liga table without modifying editorial content."""
import json
from datetime import timedelta
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from cms.models import SitePage

SOURCE = 'https://www.laliga.com/en-GB/laliga-easports/standing'
SLUG = 'la-liga-tickets'
KEY = 'official_standings_snapshot'


def parse_laliga(html):
    soup = BeautifulSoup(html, 'html.parser')
    script = soup.find('script', id='__NEXT_DATA__')
    if not script or not script.string:
        raise ValueError('La Liga page has no standings data')
    page = json.loads(script.string)['props']['pageProps']
    if page.get('competition') != 'primera-division':
        raise ValueError('Unexpected competition')
    season = int(page['season'])
    current = timezone.now().year
    if season not in (current, current - 1):
        raise ValueError('Unexpected season')
    entries = page['standings']
    if not isinstance(entries, list) or len(entries) != 20:
        raise ValueError('Incomplete La Liga standings')
    rows = []
    for entry in entries:
        team = entry['team']
        values = {name: entry[name] for name in ('position', 'played', 'won', 'drawn', 'lost', 'points')}
        values.update(goalsFor=entry['goals_for'], goalsAgainst=entry['goals_against'])
        if any(type(value) is not int for value in values.values()):
            raise ValueError('Invalid standings statistic')
        if values['played'] != values['won'] + values['drawn'] + values['lost']:
            raise ValueError('Invalid standings totals')
        name = team.get('nickname') or team.get('name')
        if not isinstance(name, str) or not name.strip() or not str(team.get('id', '')).isdigit():
            raise ValueError('Invalid team')
        rows.append({**values, 'id': str(team['id']), 'name': name.strip(),
                     'goalDifference': values['goalsFor'] - values['goalsAgainst']})
    rows.sort(key=lambda row: row['position'])
    if [r['position'] for r in rows] != list(range(1, 21)) or len({r['id'] for r in rows}) != 20:
        raise ValueError('Invalid standings ranking')
    return {'season': f'{season}/{str(season + 1)[-2:]}', 'rows': rows}


def refresh_laliga():
    response = requests.get(SOURCE, timeout=(5, 20), headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'text/html'})
    response.raise_for_status()
    if urlparse(response.url).hostname != 'www.laliga.com':
        raise ValueError('Unexpected standings redirect')
    data = parse_laliga(response.text)
    data.update(synced_at=timezone.now().isoformat(), source=SOURCE)
    with transaction.atomic():
        page = SitePage.objects.select_for_update().filter(slug=SLUG).first()
        if not page:
            raise ValueError('La Liga CMS page was not found')
        page.extra = {**(page.extra or {}), KEY: data}
        page.save(update_fields=['extra', 'updated_at'])
    return data


def laliga_payload(locale='en'):
    page = SitePage.objects.filter(slug=SLUG, is_published=True).first()
    if not page:
        return {'enabled': False}
    settings = (page.extra or {}).get('league_standings') or {}
    if not isinstance(settings, dict): settings = {}
    if settings.get('enabled') is False:
        return {'enabled': False}
    data = (page.extra or {}).get(KEY) or {}
    when = parse_datetime(data.get('synced_at', '')) if isinstance(data, dict) else None
    if not when or timezone.is_naive(when) or timezone.now() - when > timedelta(hours=72):
        return {'enabled': True, 'unavailable': True, 'rows': [], 'refreshSeconds': 300, 'maxStaleSeconds': 259200}
    return {'enabled': True, 'heading': settings.get('heading_ar' if locale == 'ar' else 'heading_en') or ('جدول الدوري الإسباني' if locale == 'ar' else 'La Liga Table'),
            'kicker': settings.get('kicker_ar' if locale == 'ar' else 'kicker_en') or ('ترتيب الفرق' if locale == 'ar' else 'League standings'),
            'refreshSeconds': 300, 'maxStaleSeconds': 259200, 'season': data['season'], 'rows': data['rows'],
            'stale': timezone.now() - when > timedelta(hours=26)}
