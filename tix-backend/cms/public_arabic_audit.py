"""Read-only CMS release audit. No Django setup, database access or external translation."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html import unescape
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit

import requests
from cms.arabic_display import display_strings

PUBLIC_ROUTES = '''homepage navigation footer popular-tournaments football-competitions popular-teams
football-tickets football-teams teams football-tournaments tournaments artists music-show-tickets
sports-tickets sports-categories music-show-categories more-tickets venues cities countries events
request-ticket auth auth/login auth/signup auth/forgot-password blog/posts about-us faqs contact-us
whatsapp-support track-order sell-tickets blog careers locales currencies seo/site seo/routing faq
sell-your-tickets'''.split()
DIRECTORIES = {'teams': 'teams', 'football-teams': 'teams', 'tournaments': 'tournaments',
    'football-tournaments': 'tournaments', 'artists': 'artists', 'venues': 'venues',
    'cities': 'cities', 'countries': 'countries', 'sports-categories': 'sports-categories',
    'music-show-categories': 'music-show-categories', 'events': 'events', 'blog/posts': 'blog/posts'}
# Machine codes, literal placeholders and attribution are not untranslated prose.
CODE_LABELS = {'AR', 'EN', 'GBP', 'EUR', 'USD', 'AED', 'SAR', 'QAR', 'CAD', 'AUD', 'CHF', 'DIN', 'IV', 'XX', 'J1897',
               'CA', 'CO', 'DE', 'DK', 'FR', 'GB', 'HR', 'IE', 'PT', 'N5', 'N17', 'M62', 'UTC', 'PDF', 'NFC', 'SSL', 'A4', 'A5', 'UEFA', 'FIFA', 'AFC', 'VIP', 'NFL', 'F1', 'ATP', 'WTA', 'NBA', 'UFC', 'FIBA', 'T20', 'MXN'}
# Literal seat/row codes, visa form IDs and standard technical/time identifiers.
CODE_LABELS.update({'KL', 'KG', 'KJ', 'KP', 'KK', 'AL', 'VL', 'VA', 'AU', 'DD', 'FF', 'EL', 'CC',
    'DH', 'CE', 'TP', 'NE', 'AE', 'AJ', 'RE', 'AB', 'RV', 'GG', 'MM', 'IL', 'TN', 'OS', 'TC',
    'TS', 'HH', 'EE', 'WL', 'SU', 'DC', 'FL', 'RS', 'KN', 'VR', 'HTTPS', 'DS-160', 'Gen10',
    'MX', 'AM', 'EA', 'SL', 'EU', 'AEST', 'WEST', 'IDT', 'PKT', 'WIB', 'JST', 'KST', 'ART', 'CLT', 'COT', 'ECT',
    'UYT', 'BOT', 'VET', 'CDT', 'LVIII', 'LIX', 'LX', 'LIII', 'II'})
# Public event session identifiers are preserved exactly, even inside display labels.
SESSION_CODE = re.compile(r'\b(?:ARC|SWA|BK3|LAC|RCB|FBL|CKT|HBL|BKB|WPO|RU7|HOC|BSB|CER|BDM|ATH|VBV|EQU|FEN|VVO|JUD|TTE|GAR|BOX|ROW|FFB|DIV|SWM|SAL|SHO|TAR|TEN|CSP|CSL|CYC|MTB|BMF|BMX|WLF|WRE|TKW|TRI|MPN|GLF|SRF|CLB|SKB|LAX|SQU)\d{2,3}\b')
# Tournament bracket slots are identifiers; preserve their Latin letters as well as numbers.
BRACKET_SLOT = re.compile(r'\b(?:[123][A-L]|(?!F1\b)[A-L][1-4]|3 [A-L](?:/[A-L])+)(?![A-Za-z0-9])')


def is_bracket_slot(value):
    return bool(BRACKET_SLOT.fullmatch(value.strip()))


TOKEN = re.compile(r'\{\{.*?\}\}|\{[^{}]+\}|%\([^)]+\)[sd]|%[sd]')
DISPLAY_LINK = re.compile(r'https?://[^\s<>]+|[\w.+-]+@[\w.-]+|(?<![A-Za-z0-9-])(?:[A-Za-zÀ-ž0-9-]+\.)+(?:com|org|net|uk|ae|fr|es|it|de|pt|nl|be|gr|at|se|dk|fi|no|ch|cz|sk|hu|ro|tr|ie|pl|gov|bzh|eus|mc|ca|az|mx|is|tv)(?![A-Za-z])(?:/[^\s<>]*)?', re.I)


def needs_arabic(value):
    text = unescape(re.sub(r'<[^>]*>', ' ', value))
    # Native Arabic paragraphs need no identifier/link parsing. This hot path is
    # also used while validating hundreds of complete publication snapshots.
    if not re.search(r'[A-Za-z]', text):
        return False
    text = DISPLAY_LINK.sub('', text)
    text = re.sub(r'\b(?:alt|ctrl|shift|meta|cmd)\+[A-Z]\b', '', text, flags=re.I)
    text = re.sub(r'(?<![A-Za-z0-9])\.bzh\b', '', text)
    # Remove the complete postcode before road/seat codes consume its first half.
    text = re.sub(r'\b[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}\b', '', text)
    # Canadian postal codes are address identifiers, not English prose.
    text = re.sub(r'\b[ABCEGHJ-NPRSTVXY]\d[ABCEGHJ-NPRSTV-Z] \d[ABCEGHJ-NPRSTV-Z]\d\b', '', text)
    # Seat/stand letters and public transport/road route numbers are identifiers.
    # Keep them usable for matching signs and tickets; prose is still audited.
    if re.fullmatch(r'\s*[A-Z](?:[/–-][A-Z])*\+?\s*[.]?\s*', text):
        return False
    text = re.sub(r'(?<![A-Za-z0-9])[A-Z]{1,4}\d{1,4}[A-Z]{0,3}(?![A-Za-z0-9])', '', text)
    text = re.sub(r'(?<![A-Za-z0-9])\d{1,3}[A-Z](?![A-Za-z0-9])', '', text)
    text = re.sub(r'(?<![A-Za-z0-9])(?:\d{1,2}[abc]|[1-9]xx)(?![A-Za-z0-9])', '', text)
    text = re.sub(r'\b\d+(?:\.\d+)+\.[a-z]\b|\b\d+\([a-z]\)', '', text)
    if re.search(r'[\u0600-\u06ff]', text):
        text = re.sub(r'(?<![A-Za-z0-9])[A-Z](?![A-Za-z0-9])', '', text)
    text = TOKEN.sub('', text)
    text = SESSION_CODE.sub('', text)
    text = BRACKET_SLOT.sub('', text)
    # Category and pool letters remain identifiers within translated labels.
    text = re.sub(r'(?:الفئة|المجموعة|الجانب|المدرج|القسم|البوابة)\s*[A-Z]\b', '', text)
    text = re.sub(r'(?<!\w)3x3(?!\w)', '', text)
    text = re.sub(r'1\s*box\s*office', '', text, flags=re.I)
    if re.search(r'[\u0600-\u06ff]', text):
        text = re.sub(r'Athletic Football Club', '', text, flags=re.I)
    text = re.sub(r'(?<![A-Za-z0-9])(?:' + '|'.join(CODE_LABELS) + r')(?![A-Za-z0-9])', '', text)
    return bool(re.search(r'[A-Za-z]', text))


def findings(payload):
    return [{'path': path, 'text': value} for path, value in display_strings(payload) if needs_arabic(value)]


def discover(payload, directory=None):
    """Only follow public routes, not CMS section/item slugs such as ``faq-10``."""
    routes = set()
    public_hosts = {'sandbox.1boxoffice.com', 'www.1boxoffice.com', '1boxoffice.com'}
    private = {'login', 'signup', 'profile', 'account', 'checkout', 'cart', 'admin'}

    def link_route(value):
        parsed = urlsplit(value)
        if parsed.scheme not in {'', 'https', 'http'} or (parsed.netloc and parsed.hostname not in public_hosts):
            return None
        parts = [part for part in parsed.path.split('/') if part]
        if parts and parts[0] in {'ar', 'en'}:
            parts.pop(0)
        if not parts or not all(re.fullmatch(r'[\w-]+', part) for part in parts) or private.intersection(parts):
            return None
        if parts[-1] == 'seating-plan':
            return None
        if 'event' in parts and parts.index('event') > 0:
            return 'events/' + parts[parts.index('event') - 1]
        if parts[0] == 'blog' and (len(parts) == 2 or (len(parts) == 3 and parts[1] == 'posts')):
            return 'blog/posts/' + parts[-1]
        if len(parts) == 2 and parts[0] in set(DIRECTORIES.values()):
            return '/'.join(parts)
        if len(parts) == 1:
            return 'pages/' + parts[0]
        return None

    def visit(node):
        if isinstance(node, list):
            for value in node:
                visit(value)
        elif isinstance(node, dict):
            slug = node.get('slug')
            links = [link_route(value) for key, value in node.items()
                     if key in {'href', 'url'} and isinstance(value, str)]
            routes.update(route for route in links if route)
            # Legacy catalogue directory rows have a slug matching their public
            # link. Editorial item slugs instead identify blocks, not routes.
            if directory and not node.get('page_type') and isinstance(slug, str) and re.fullmatch(r'[\w-]+', slug):
                if any(route in {f'pages/{slug}', f'{directory}/{slug}'} for route in links):
                    routes.add(f'{directory}/{slug}')
            for key, value in node.items():
                if key not in {'profile', 'customer', 'author', 'attendees', 'billing', 'shipping'}:
                    visit(value)
    visit(payload)
    return routes


def request_page(base_url, endpoint, locale, api_key, timeout=30):
    # Endpoints come from our registry/discovery, never arbitrary URLs. Do not forward
    # credentials on redirects to another host.
    if not re.fullmatch(r'[\w/-]+', endpoint): raise ValueError('Invalid CMS endpoint')
    response = requests.get(base_url.rstrip('/') + '/' + endpoint.strip('/') + '/',
        params={'lang': locale}, headers={'x-api-key': api_key, 'Accept': 'application/json',
        'User-Agent': 'Mozilla/5.0 CMS-Arabic-Readiness/1.0'}, timeout=(5, timeout), allow_redirects=False)
    return response


def routes_from_inventory(report):
    """Reuse the seed coverage inventory to audit pages absent from navigation."""
    rows = report.get('page_coverage') if isinstance(report, dict) else None
    if not isinstance(rows, list):
        raise ValueError('Inventory must be a fill_missing_arabic report with page_coverage.')
    routes = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Invalid inventory page record.')
        slug = row.get('slug')
        if not isinstance(slug, str) or not re.fullmatch(r'[\w-]+', slug):
            raise ValueError('Invalid inventory page slug.')
        # Topbar/footer and auth modules use the explicit routes in PUBLIC_ROUTES.
        if row.get('page_type') not in {'topbar', 'footer', 'auth', 'section_library'}:
            routes.add('pages/' + slug)
    return sorted(routes)


def audit(base_url, api_key, output, workers=1, max_pages=0, resume=False, progress=print, additional_routes=None):
    output = Path(output); output.mkdir(parents=True, exist_ok=True)
    payload_dir = output / 'payloads'; payload_dir.mkdir(exist_ok=True)
    report_path = output / 'report.json'
    results = {}
    saved_inventory = set()
    if resume and report_path.exists():
        old = json.loads(report_path.read_text())
        if old.get('base_url') != base_url: raise ValueError('Resume base URL differs from existing report')
        saved_inventory = set(old.get('requested_inventory', []))
        results = {row['endpoint']: row for row in old['endpoints'] if row.get('status') == 200 and (not row.get('findings') or row.get('english_status') == 200)}
    inventory = set(additional_routes or []) | saved_inventory
    if any(not isinstance(route, str) or not re.fullmatch(r'[\w/-]+', route) for route in inventory):
        raise ValueError('Invalid inventory endpoint.')
    discovered = set(PUBLIC_ROUTES) | inventory
    pending = discovered - results.keys()
    queue = {}
    stopped_reason = ''
    def payload_path(endpoint, locale):
        return payload_dir / (hashlib.sha256(endpoint.encode()).hexdigest() + '.' + locale + '.json')
    def inspect(endpoint):
        started = time.monotonic(); row = {'endpoint': endpoint, 'checked_at': datetime.now(timezone.utc).isoformat()}
        try:
            response = request_page(base_url, endpoint, 'ar', api_key)
            row['status'] = response.status_code
            if response.status_code == 200:
                payload = response.json()
                payload_path(endpoint, 'ar').write_text(json.dumps(payload, ensure_ascii=False))
                row['findings'] = findings(payload)
                if row['findings']:
                    english = request_page(base_url, endpoint, 'en', api_key)
                    row['english_status'] = english.status_code
                    if english.status_code == 200:
                        data = english.json()
                        payload_path(endpoint, 'en').write_text(json.dumps(data, ensure_ascii=False))
                        by_path = dict(display_strings(data))
                        for finding in row['findings']:
                            finding['english'] = by_path.get(finding['path'])
                row['discovered'] = sorted(discover(payload, DIRECTORIES.get(endpoint))) if endpoint in PUBLIC_ROUTES else []
            elif response.status_code in {401, 403}: row['reason'] = 'Access denied; not audited'
        except (requests.RequestException, ValueError) as exc:
            row['error'] = type(exc).__name__
        row['seconds'] = round(time.monotonic() - started, 3)
        return row
    def write_report():
        records = sorted(results.values(), key=lambda row: row['endpoint'])
        report = {'base_url': base_url, 'locale': 'ar', 'read_only': True,
            'stopped_reason': stopped_reason,
            'scope': 'Public GET routes, supplied inventory and discovered page slugs; private account/write endpoints excluded',
            'inventory_routes': len(inventory), 'requested_inventory': sorted(inventory),
            'endpoints': records, 'discovered': len(discovered), 'remaining': sorted(discovered - results.keys()),
            'successful': sum(row.get('status') == 200 for row in records),
            'with_findings': sum(bool(row.get('findings')) for row in records),
            'unavailable': sum(row.get('status') != 200 for row in records),
            'coverage_complete': not (discovered - results.keys()) and all(row.get('status') == 200 and not row.get('findings') for row in records)}
        temp = report_path.with_suffix('.tmp'); temp.write_text(json.dumps(report, ensure_ascii=False, indent=2)); temp.replace(report_path)
        return report
    # Resume discovery from checkpoints, without touching live responses again.
    for row in results.values():
        # Recompute discovery when resuming after crawler fixes; old checkpoints
        # may contain editorial item slugs that were never public pages.
        saved = payload_path(row['endpoint'], 'ar')
        if row['endpoint'] in PUBLIC_ROUTES and saved.exists():
            row['discovered'] = sorted(discover(json.loads(saved.read_text()), DIRECTORIES.get(row['endpoint'])))
        discovered.update(row.get('discovered', []))
    pending.update(discovered - results.keys())
    with ThreadPoolExecutor(max_workers=max(1, min(workers, 3))) as executor:
        while pending and (not max_pages or len(results) < max_pages):
            size = min(3, max_pages - len(results)) if max_pages else 3
            batch = sorted(pending, key=lambda p: (p not in PUBLIC_ROUTES, p))[:size]
            batch_rows = list(executor.map(inspect, batch))
            for row in batch_rows:
                endpoint = row['endpoint']; pending.discard(endpoint); results[endpoint] = row
                discovered.update(row.get('discovered', [])); pending.update(discovered - results.keys())
                progress(f"{len(results)} {endpoint}: {row.get('status', row.get('error'))}; {len(row.get('findings', []))} text findings")
            if len(batch_rows) == 3 and all(row.get('error') or row.get('status') in {401, 403, 429, 500, 502, 503, 504} for row in batch_rows):
                stopped_reason = 'Three consecutive requests failed; restore API availability and resume.'
                write_report()
                break
            write_report()
    for row in results.values():
        for item in row.get('findings', []):
            source = item.get('english')
            if source and needs_arabic(source):
                record = queue.setdefault(source, {'arabic': '', 'examples': []})
                if len(record['examples']) < 3: record['examples'].append({'endpoint': row['endpoint'], 'path': item['path']})
    (output / 'translation-queue.json').write_text(json.dumps(queue, ensure_ascii=False, indent=2))
    return write_report()
