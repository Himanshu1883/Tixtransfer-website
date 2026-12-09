"""Official standings with CMS-owned settings and a shared, bounded stale cache."""
from copy import deepcopy
from datetime import datetime, timezone as dt_timezone
import time
import requests
from django.core.cache import cache
from cms.models import SitePage

KEY = 'league_standings'
DEFAULTS = {
    'enabled': True, 'season': 2026, 'refresh_seconds': 300, 'stale_hours': 24,
    'heading_en': 'Premier League Table', 'heading_ar': 'جدول ترتيب الدوري الإنجليزي الممتاز',
    'kicker_en': 'League standings', 'kicker_ar': 'ترتيب الفرق',
    'team_names_ar': {'43': 'مانشستر سيتي', '3': 'أرسنال', '36': 'برايتون أند هوف ألبيون',
        '14': 'ليفربول', '8': 'تشيلسي', '94': 'برينتفورد', '2': 'ليدز يونايتد',
        '4': 'نيوكاسل يونايتد', '7': 'أستون فيلا', '88': 'هال سيتي', '11': 'إيفرتون',
        '40': 'إيبسويتش تاون', '91': 'بورنموث', '6': 'توتنهام هوتسبير', '54': 'فولهام',
        '1': 'مانشستر يونايتد', '31': 'كريستال بالاس', '17': 'نوتنغهام فورست',
        '9': 'كوفنتري سيتي', '56': 'سندرلاند'},
}

def standings_page():
    configured = SitePage.objects.filter(extra__league_standings__isnull=False).first()
    return configured or SitePage.objects.filter(slug='premier-league-tickets').first()


def configuration(page):
    result = deepcopy(DEFAULTS)
    saved = (page.extra or {}).get(KEY, {}) if page else {}
    if isinstance(saved, dict):
        for key, default in DEFAULTS.items():
            if type(saved.get(key)) is type(default): result[key] = saved[key]
    for key, low, high in [('season', 2000, 2100), ('refresh_seconds', 60, 3600), ('stale_hours', 1, 72)]:
        if not low <= result[key] <= high: result[key] = DEFAULTS[key]
    return result


def source_url(config):
    year = config['season']
    return f'https://www.premierleague.com/en/tables/premier-league/{year}-{str(year + 1)[-2:]}'


def keys(config):
    key = f"cms:league-standings:v1:8:{config['season']}"
    return key, key + ':status', key + ':lock'


def parse_standings(payload):
    entries = payload['tables'][0]['entries']
    if not isinstance(entries, list) or len(entries) != 20: raise ValueError('Incomplete standings')
    rows = []
    for entry in entries:
        team, totals = entry['team'], entry['overall']
        if not str(team.get('id', '')).isdigit() or not isinstance(team.get('name'), str) or not team['name'].strip():
            raise ValueError('Invalid team')
        names = ['position', 'played', 'won', 'drawn', 'lost', 'goalsFor', 'goalsAgainst', 'points']
        row = {key: totals[key] for key in names}
        if any(type(value) is not int for value in row.values()): raise ValueError('Invalid statistic')
        if row['played'] != row['won'] + row['drawn'] + row['lost']: raise ValueError('Invalid totals')
        if any(row[key] < 0 for key in names if key != 'points'): raise ValueError('Negative totals')
        row.update(id=str(team['id']), name=team['name'], goalDifference=row['goalsFor'] - row['goalsAgainst'])
        rows.append(row)
    rows.sort(key=lambda row: row['position'])
    if len({row['id'] for row in rows}) != 20 or [row['position'] for row in rows] != list(range(1, 21)):
        raise ValueError('Invalid ranking')
    return rows


def snapshot(config, force=False):
    key, status_key, lock_key = keys(config)
    stored = cache.get(key)
    status = cache.get(status_key) or {}
    now = time.time()
    due = not stored or now - stored['timestamp'] >= config['refresh_seconds']
    if (force or due) and (force or now - status.get('attempted', 0) >= 60) and cache.add(lock_key, True, 30):
        try:
            response = requests.get(
                f"https://sdp-prem-prod.premier-league-prod.pulselive.com/api/v5/competitions/8/seasons/{config['season']}/standings?live=false",
                timeout=(3, 8), allow_redirects=False, headers={'Accept': 'application/json'})
            if response.status_code != 200: raise ValueError('Provider unavailable')
            rows = parse_standings(response.json())
            stored = {'rows': rows, 'timestamp': now,
                      'synced_at': datetime.fromtimestamp(now, dt_timezone.utc).isoformat()}
            cache.set(key, stored, 72 * 3600)
            status = {'attempted': now, 'error': ''}
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
            status = {'attempted': now, 'error': 'The official feed could not be refreshed. Please try again.'}
        finally:
            cache.set(status_key, status, 72 * 3600)
            cache.delete(lock_key)
    if stored and now - stored['timestamp'] > config['stale_hours'] * 3600: return None
    return stored


def public_payload(page, config, locale='en'):
    enabled = bool(page and page.is_published and config['enabled'])
    base = {'enabled': enabled, 'refreshSeconds': config['refresh_seconds'],
            'maxStaleSeconds': config['stale_hours'] * 3600,
            'heading': config['heading_ar' if locale == 'ar' else 'heading_en'],
            'kicker': config['kicker_ar' if locale == 'ar' else 'kicker_en']}
    if not enabled: return base
    stored = snapshot(config)
    if not stored: return {**base, 'unavailable': True, 'rows': []}
    rows = deepcopy(stored['rows'])
    if locale == 'ar':
        for row in rows: row['name'] = config['team_names_ar'].get(row['id']) or row['name']
    return {**base, 'season': f"{config['season']}/{str(config['season'] + 1)[-2:]}",
            'stale': time.time() - stored['timestamp'] > config['refresh_seconds'], 'rows': rows}
