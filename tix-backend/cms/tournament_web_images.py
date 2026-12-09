"""Discover distinct, attributed tournament photos and publish through the CMS library."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
import time
from threading import Lock
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from bs4 import BeautifulSoup
from PIL import Image
from django.conf import settings
from django.utils.text import slugify

from cms.media_assets import asset_public_url, import_site_image_file
from cms.models import CmsMediaAsset, SitePage
from cms.preserve import is_cms_preserved
from cms.public_cache import bump_public_cache

EXCLUDED = {'upcoming-events', 'featured-fixtures', 'browse-teams', 'related-competitions', 'popular-competitions', 'reviews', 'stats', 'data-source'}
# Search terms describe the competition's actual clubs, venues or sport, not UI content.
VENUES = {
    'premier-league': ['Anfield', 'Emirates Stadium', 'Old Trafford', 'Tottenham Hotspur Stadium', 'City of Manchester Stadium'],
    'serie-a': ['San Siro', 'Stadio Olimpico Rome', 'Juventus Stadium', 'Stadio Diego Armando Maradona'],
    'la-liga': ['Santiago Bernabeu Stadium', 'Camp Nou', 'Metropolitano Stadium', 'Mestalla Stadium'],
    'ligue-1': ['Parc des Princes', 'Stade Velodrome', 'Groupama Stadium', 'Stade Pierre Mauroy'],
    'bundesliga': ['Allianz Arena', 'Westfalenstadion', 'Deutsche Bank Park', 'BayArena'],
    'champions-league': ['UEFA Champions League match', 'UEFA Champions League stadium', 'Champions League supporters', 'Wembley Stadium', 'Olympiastadion Berlin'],
    'europa-league': ['UEFA Europa League match', 'UEFA Europa League stadium', 'Europa League fans', 'Aviva Stadium'],
    'conference-league': ['UEFA Conference League match', 'Europa Conference League final', 'Conference League supporters', 'Eden Arena', 'Agia Sophia Stadium'],
    'nations-league': ['UEFA Nations League match', 'UEFA Nations League final', 'UEFA Nations League stadium', 'Estadio do Dragao', 'De Kuip', 'San Siro'],
    'euro': ['UEFA Euro 2024', 'UEFA Euro 2020', 'UEFA Euro 2016', 'UEFA Euro 2012'],
    'liga-portugal': ['Estadio da Luz', 'Estadio do Dragao', 'Estadio Jose Alvalade'],
    'arab-cup': ['FIFA Arab Cup', 'Al Bayt Stadium', 'Al Thumama Stadium', 'Education City Stadium', 'Al Janoub Stadium', 'Ahmad Bin Ali Stadium'],
    'rugby-world-cup': ['2023 Rugby World Cup', '2019 Rugby World Cup', 'Stade de France', 'Twickenham Stadium'],
    'nfl': ['NFL game stadium', 'NFL American football match', 'NFL stadium fans'],
}
TOPICS = {
    'seat': ['seating', 'stand', 'interior', 'view', 'tribune'],
    'price': ['stadium', 'stand', 'interior', 'match'],
    'sale': ['entrance', 'exterior', 'stadium', 'fans'],
    'membership': ['fans', 'supporters', 'crowd'],
    'sold': ['crowd', 'supporters', 'fans', 'match'],
    'standout': ['match', 'final', 'derby', 'players'],
    'schedule': ['match', 'pitch', 'field'],
    'winner': ['trophy', 'final', 'celebration'],
    'histor': ['stadium', 'final'],
    'delivery': ['entrance', 'gate', 'exterior', 'stadium'],
    'international': ['exterior', 'aerial', 'stadium'],
    'why-us': ['fans', 'supporters', 'crowd'],
    'faq': ['stadium', 'interior', 'field'],
}


_fetch_lock = Lock()
_last_fetch = 0.0


def fetch(url: str, attempts: int = 3) -> bytes:
    # Commons limits anonymous requests. Pace downloads as well as searches;
    # retry a rate-limit response after a real cooldown instead of racing ahead.
    global _last_fetch
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname not in {'commons.wikimedia.org', 'upload.wikimedia.org', 'thumb.wikimedia.org'}:
        raise ValueError('Unexpected image source host')
    with _fetch_lock:
        time.sleep(max(0, 2.0 - (time.monotonic() - _last_fetch)))
        for attempt in range(attempts):
            try:
                return subprocess.run(['curl', '--fail', '--location', '--silent', '--show-error', '--max-time', '20', '--max-filesize', '12000000', url], check=True, capture_output=True).stdout
            except subprocess.CalledProcessError as exc:
                error = (exc.stderr or b'').decode(errors='replace')
                if attempt == attempts - 1 or not any(code in error for code in ('429', '502', '503', '504')):
                    raise
                time.sleep(15 * (attempt + 1))
            finally:
                _last_fetch = time.monotonic()


def plain(value: str) -> str:
    return BeautifulSoup(value, 'html.parser').get_text(' ', strip=True) if '<' in (value or '') else (value or '').strip()


def queries_for(page):
    slug = page.slug
    if 'summer-games' in slug:
        sport = slug.split('-summer-games')[0]
        sport = {'athletics-track-field': 'athletics running', 'artistic-swimming': 'synchronized swimming', 'football': 'association football', 'hockey': 'field hockey', 'rugby': 'rugby sevens', 'opening-ceremony': 'Olympic opening ceremony', 'closing-ceremony': 'Olympic closing ceremony', 'summer-games-2028-tickets': 'Olympic stadium'}.get(sport, sport.replace('-', ' '))
        if slug.startswith('summer-games'): return ['Los Angeles Memorial Coliseum', 'Olympic Games opening ceremony']
        if sport == 'tennis': return ['tennis Olympics -table -wheelchair', 'Olympic tennis court']
        if sport == 'basketball': return ['basketball 2016 Olympics', 'basketball 2024 Olympics -wheelchair']
        if sport == 'fencing': return ['fencing 2016 Olympics', 'fencing 2024 Olympics']
        if sport == 'flag football': return ['flag football -frisbee', 'flagfootball', 'flag football field']
        if sport == 'cricket': return ['cricket match batting', 'cricket match bowling', 'cricket stadium match']
        if sport in ('volleyball', 'handball'): return [f'{sport} Olympics -beach', f'indoor {sport} match']
        return [f'{sport} Olympics', f'{sport} sport competition', f'{sport} match']
    if 'formula-1' in slug:
        circuit = {'abu-dhabi': 'Yas Marina Circuit', 'mexico': 'Autodromo Hermanos Rodriguez', 'usa': 'Circuit of the Americas', 'azerbaijan': 'Baku City Circuit', 'qatar': 'Lusail International Circuit'}.get(slug.split('-formula-1')[0], page.title)
        return [f'{circuit} Formula One', circuit, f'{slug.split("-formula-1")[0].replace("-", " ")} Grand Prix']
    for key, queries in VENUES.items():
        if key in slug: return queries
    return [f'{page.title} concert', f'{page.title} live performance']


@lru_cache(maxsize=256)
def search(query):
    url = 'https://commons.wikimedia.org/w/api.php?' + urlencode({'action':'query', 'generator':'search', 'gsrsearch':query+' filetype:bitmap', 'gsrnamespace':6, 'gsrlimit':30, 'prop':'imageinfo', 'iiprop':'url|size|extmetadata', 'iiurlwidth':1280, 'format':'json'})
    cache_dir = Path(tempfile.gettempdir()) / '1boxoffice-image-search'
    cache_dir.mkdir(exist_ok=True)
    cache_path = cache_dir / (hashlib.sha256(query.encode()).hexdigest() + '.json')
    if cache_path.exists() and time.time() - cache_path.stat().st_mtime < 86400:
        data = json.loads(cache_path.read_text())
    else:
        data = json.loads(fetch(url))
        cache_path.write_text(json.dumps(data))
    result = []
    for page in sorted(data.get('query', {}).get('pages', {}).values(), key=lambda p:p.get('index', 0)):
        info = (page.get('imageinfo') or [{}])[0]
        meta = info.get('extmetadata', {})
        get = lambda key: plain(meta.get(key, {}).get('value', ''))
        date_match = re.search(r'\b(1\d{3}|20\d{2})\b', get('DateTimeOriginal'))
        if date_match and int(date_match.group(1)) < 1990: continue
        license_name = get('LicenseShortName')
        if not (license_name.startswith(('CC BY', 'CC0')) or license_name == 'Public domain'): continue
        if any(x in license_name for x in ('NC', 'ND')): continue
        width, height = info.get('width', 0), info.get('height', 0)
        if width < 800 or height < 400 or not 1.2 <= width / max(1, height) <= 2.8: continue
        title = page['title'].removeprefix('File:')
        if re.search(r'\b(?:18\d{2}|19[0-8]\d)\b', title) or 'campo juventus' in title.lower(): continue
        if not title.lower().endswith(('.jpg', '.jpeg', '.webp')): continue
        if any(x in title.lower() for x in ('logo', 'map.', 'diagram', 'pictogram', 'signature', 'poster', 'programme', 'ticket', 'screenshot', 'kit ', 'flag of', 'badge', 'autograph', 'woodlands', 'gateway', 'dressing room', 'the m at ', '1920', '19th century', 'statue', 'sculpture', 'grave', 'cemetery', 'restaurant', 'pub.', 'signage', 'portrait', 'car park', 'parking', 'construction', 'under construction')): continue
        result.append({'title':title, 'description':get('ImageDescription')[:1200], 'subjects':get('Categories')[:3000], 'artist':get('Artist')[:400], 'license':license_name, 'license_url':get('LicenseUrl'), 'source_page':info.get('descriptionurl', ''), 'download_url':info.get('thumburl') or info.get('url'), 'original_url':info.get('url'), 'query':query})
    return result


def normalized(value):
    import unicodedata
    return re.sub(r'[^a-z0-9]+', ' ', ''.join(c for c in unicodedata.normalize('NFKD', value.lower()) if not unicodedata.combining(c))).strip()


VENUE_ALIASES = {
    'anfield': ['anfield'], 'emirates stadium': ['emirates stadium'],
    'old trafford': ['old trafford'], 'tottenham hotspur stadium': ['tottenham hotspur stadium'],
    'city of manchester stadium': ['city of manchester stadium', 'etihad stadium'],
    'san siro': ['san siro', 'giuseppe meazza'], 'stadio olimpico rome': ['stadio olimpico'],
    'juventus stadium': ['juventus stadium', 'allianz stadium'], 'stadio diego armando maradona': ['stadio diego', 'stadio san paolo'],
    'santiago bernabeu stadium': ['santiago bernabeu', 'bernabeu stadium'], 'camp nou': ['camp nou', 'nou camp'],
    'metropolitano stadium': ['metropolitano'], 'mestalla stadium': ['mestalla'],
    'parc des princes': ['parc des princes'], 'stade velodrome': ['stade velodrome'],
    'groupama stadium': ['groupama stadium', 'parc olympique lyonnais'], 'stade pierre mauroy': ['pierre mauroy'],
    'allianz arena': ['allianz arena'], 'westfalenstadion': ['westfalenstadion', 'signal iduna'],
    'deutsche bank park': ['deutsche bank park', 'waldstadion', 'commerzbank arena'], 'bayarena': ['bayarena'],
    'estadio da luz': ['estadio da luz'], 'estadio do dragao': ['dragao'], 'estadio jose alvalade': ['alvalade'],
    'wembley stadium': ['wembley stadium'], 'olympiastadion berlin': ['olympiastadion berlin', 'berlin olympiastadion'], 'aviva stadium': ['aviva stadium'],
    'eden arena': ['eden arena', 'eden stadium'], 'agia sophia stadium': ['agia sophia stadium', 'opap arena'],
    'education city stadium': ['education city stadium'], 'al janoub stadium': ['al janoub', 'al wakrah stadium'], 'ahmad bin ali stadium': ['ahmad bin ali', 'ahmed bin ali'],
    'stade de france': ['stade de france'], 'twickenham stadium': ['twickenham'],
    'de kuip': ['de kuip'], 'al bayt stadium': ['al bayt'], 'al thumama stadium': ['al thumama'],
}


def related_to_page(photo, page):
    title = normalized(photo['title'])
    query = normalized(photo['query'])
    if any(term in title for term in ('uniform', 'tram stop', 'museum', 'musee', 'museum', 'mus eum', 'church', 'iglesia', 'new sign', 'porta para', 'qualification map', 'lusail stadium', 'motogp', 'motorcycle', 'karting')): return False
    if re.search(r'\b(?:18\d{2}|19[0-8]\d)\b', title) or 'campo juventus' in title: return False
    if any(term in title for term in ('abandoned', 'frisbee', 'nascar', 'nationwide series', 'fl45964507', 'fl50351217', 'baseball match usa v sweden', '7996936316', 'stadnik vs bermudez 2', 'dsc3487', 'belarus olympic tennis training', 'aerial photograph of waldstadion')): return False
    if query in VENUE_ALIASES:
        return any(alias in title for alias in VENUE_ALIASES[query])
    slug = page.slug
    if 'summer-games' in slug:
        sport = slug.split('-summer-games')[0]
        if any(term in title for term in ('wheelchair', 'paralympic', 'warrior games', 'invictus')): return False
        if sport == 'tennis' and 'table tennis' in title: return False
        if sport == 'cricket' and 'archery' in title: return False
        if sport in ('volleyball', 'handball') and 'beach' in title: return False
        aliases = {
            'athletics-track-field': ['athletics', 'track and field', 'relay', 'hurdles', '100 m', '200 m', 'running'],
            'artistic-swimming': ['synchronized swimming', 'synchronised swimming', 'artistic swimming'],
            'artistic-gymnastics': ['gymnastics', 'gymnast'], 'equestrian-eventing': ['equestrian', 'eventing', 'dressage'],
            'sport-climbing': ['climbing', 'bouldering'], 'rugby-sevens': ['rugby'], 'opening-ceremony': ['opening ceremony'],
            'closing-ceremony': ['closing ceremony'], 'flag-football': ['flag football', 'flagfootball'], 'table-tennis': ['table tennis'],
            'beach-volleyball': ['beach volleyball'], 'water-polo': ['water polo', 'polo arena'],
            'summer-games-2028-tickets': ['coliseum', 'olympic stadium', 'opening ceremony'],
        }.get(sport, [sport.replace('-', ' ')])
        return any(term in title for term in aliases)
    if 'formula-1' in slug:
        if slug == 'qatar-formula-1-tickets' and title == 'grand stand jpg' and 'lusail' in query:
            return True  # Visually reviewed photo of the Losail grandstand and pit straight.
        context = normalized(photo.get('description', '') + ' ' + photo.get('subjects', ''))
        if any(term in title + ' ' + context for term in ('motogp', 'motorcycle', 'nascar', 'nationwide series')): return False
        if photo.get('illustrative'):
            return any(term in title + ' ' + context for term in ('formula one', 'formula 1', 'f1 '))
        if not any(term in title + ' ' + context for term in ('formula one', 'formula 1', 'f1 ')) and not any(term in title for term in ('circuit', 'autodromo')): return False
        aliases = {'abu-dhabi':['yas marina','abu dhabi'], 'mexico':['mexico','mexican','hermanos rodriguez'], 'usa':['circuit of the americas','united states grand prix','austin'], 'azerbaijan':['baku','azerbaijan'], 'qatar':['lusail','losail','qatar']}.get(slug.split('-formula-1')[0],[])
        return any(term in title for term in aliases)
    if any(key in slug for key in ('champions-league', 'nations-league', 'euro-', 'rugby-world-cup')) and any(term in title for term in ('women', 'female', 'frauen')): return False
    if 'nations-league' in slug: return 'nations league' in title and not any(x in title for x in ('concacaf','volleyball'))
    if 'europa-league' in slug: return 'europa league' in title or 'euro league' in title
    if 'conference-league' in slug: return 'conference league' in title
    if 'champions-league' in slug: return 'champions league' in title and not any(x in title for x in ('afc ', 'caf ', 'concacaf', 'handball', 'cricket'))
    if 'euro' in slug: return bool(re.search(r'euro(?:pean championship)? 20\d\d', title))
    if 'arab-cup' in slug: return 'arab cup' in title
    if 'rugby-world-cup' in slug: return 'rugby' in title and 'world cup' in title
    if 'nfl' in slug: return 'nfl' in title or 'american football' in title
    if 'celine-dion' in slug: return 'celine dion' in title
    if 'bts' in slug: return 'bts' in title or 'bangtan' in title
    return False


def hero_subject_ok(photo, page):
    if 'summer-games' in page.slug or page.slug in ('celine-dion-tickets', 'bts-tickets'):
        return True
    title = normalized(photo['title'])
    if 'formula-1' in page.slug:
        if photo.get('illustrative'): return False
        if page.slug == 'qatar-formula-1-tickets' and title == 'grand stand jpg': return True
        return any(word in title for word in ('circuit', 'autodromo', 'formula', 'f1'))
    return any(word in title for word in ('stadium', 'arena', 'stadio', 'stadion', 'stade ', 'anfield', 'old trafford', 'camp nou', 'nou camp', 'san siro', 'parc des princes', 'velodrome', 'de kuip', 'bayarena', 'estadio', 'bernabeu', 'mestalla'))


def rank(photo, section, page=None):
    subject = (section.key+' '+section.heading).lower()
    words = [word for topic, values in TOPICS.items() if topic in subject for word in values]
    haystack = (photo['title']+' '+photo['description']).lower()
    score = sum(3 for word in words if word in haystack)
    if section.key == 'hero':
        if page and 'summer-games' in page.slug:
            score += sum(4 for word in ('match', 'action', 'competing', 'players', 'final') if word in haystack)
            score -= sum(8 for word in ('spectators', 'fans', 'supporters', 'podium', 'medal ceremony', 'scoreboard') if word in haystack)
        else:
            score += sum(5 for word in ('panorama', 'panoramic', 'pitch', 'interior') if word in haystack)
    return score


def run_import(*, slug='', report_path='/tmp/tournament-related-images.json', dry_run=False, stdout=None, entity_kind='tournament', image_queries=None, image_filter=None, max_images=None, pages=None, missing_only=False):
    if not settings.USE_S3_CMS_MEDIA: raise RuntimeError('CMS S3 must be enabled')
    explicit_pages = pages is not None
    if pages is None:
        pages = SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind=entity_kind).order_by('pk')
    if slug: pages = [page for page in pages if page.slug == slug]
    reports = []
    for page in pages:
        # Empty placeholder pages must remain empty.
        if not explicit_pages and entity_kind == 'tournament' and not (page.extra or {}).get('storefront_content_source', {}).get('url'): continue
        sections = list(page.sections.filter(is_visible=True).order_by('sort_order', 'pk'))
        targets = [s for s in sections if not (missing_only and s.background_image_url) and (entity_kind == 'team' or ((s.extra or {}).get('template_key') or s.key) not in EXCLUDED) and not (entity_kind == 'team' and s.background_image_url) and not is_cms_preserved(s.extra) and (s.extra or {}).get('image_import', {}).get('strategy') != 'related-web-v1']
        row = {'slug':page.slug, 'updated':[], 'missing':[], 'errors':[]}
        reports.append(row)
        if not targets:
            if stdout: stdout.write(f'{page.slug}: no replacements needed')
            continue
        originals = {s.pk:s.background_image_url for s in targets}
        candidates = {}
        if stdout: stdout.write(f'{page.slug}: searching related photos'); stdout.flush()
        for query in (image_queries or queries_for(page)):
            try:
                for photo in search(query):
                    if (image_filter(photo) if image_filter else related_to_page(photo, page)): candidates.setdefault(photo['source_page'], photo)
            except Exception as exc: row['errors'].append({'query':query,'error':type(exc).__name__ + ': ' + (getattr(exc, 'stderr', b'') or b'').decode(errors='replace')[:160]})
        used = {(s.extra or {}).get('image_import', {}).get('source_page') for s in sections if s not in targets}
        if 'formula-1' in page.slug and len(set(candidates) - used) < len(targets):
            # Advisory sections can illustrate the sport; hero images stay tied
            # to the actual circuit. Credits retain each photo's real location.
            for query in ('Formula One pit lane', 'Formula One race cars', 'Formula One grandstand'):
                try:
                    for result in search(query):
                        photo = {**result, 'illustrative': True}
                        if (image_filter(photo) if image_filter else related_to_page(photo, page)): candidates.setdefault(photo['source_page'], photo)
                except Exception as exc:
                    row['errors'].append({'query':query, 'error':type(exc).__name__})

        failed = set()
        query_counts = {}
        assigned = {}
        usage = {}
        previous_source = None
        for section in targets:
            chosen = None
            pool = list(candidates.values())
            if max_images and len(assigned) >= max_images:
                pool = [p for p in pool if p['source_page'] in assigned]
            for photo in sorted(pool, key=lambda p: rank(p,section,page)-6*query_counts.get(p['query'],0)-100*usage.get(p['source_page'],0)-1000*(p['source_page'] == previous_source), reverse=True):
                source = photo['source_page']
                if section.key == 'hero' and entity_kind not in ('team', 'artist') and not hero_subject_ok(photo, page): continue
                if (source in used and not max_images) or source in failed: continue
                try:
                    library = entity_kind+'s/web-related/'+hashlib.sha256(source.encode()).hexdigest()[:24]
                    asset = CmsMediaAsset.objects.filter(library_path__in=[library, 'tournaments/web-related/'+hashlib.sha256(source.encode()).hexdigest()[:24]]).first()
                    if not asset and not dry_run:
                        try:
                            data = fetch(photo['download_url'], attempts=1)
                        except subprocess.CalledProcessError:
                            # Commons supplies both URLs. Originals can remain available
                            # while thumbnail generation is unavailable or overloaded.
                            data = fetch(photo['original_url'], attempts=1)
                        with Image.open(BytesIO(data)) as im:
                            width,height=im.size
                            fmt=im.format
                            im.verify()
                        if width<750 or height<350 or fmt not in ('JPEG','PNG','WEBP'): raise ValueError('Unsuitable photo dimensions')
                        with tempfile.TemporaryDirectory() as directory:
                            path=Path(directory)/(slugify(photo['title'].rsplit('.',1)[0])[:95]+{'JPEG':'.jpg','PNG':'.png','WEBP':'.webp'}[fmt])
                            path.write_bytes(data)
                            asset,_ = import_site_image_file(path,library,alt_text=photo['title'].rsplit('.',1)[0][:255])
                    url = asset_public_url(asset) if asset else photo['download_url']
                    chosen = photo
                    assigned[source] = url
                    usage[source] = usage.get(source, 0) + 1
                    previous_source = source
                    used.add(source)
                    query_counts[photo['query']] = query_counts.get(photo['query'],0)+1
                    if not dry_run:
                        section.refresh_from_db()
                        if is_cms_preserved(section.extra) or section.background_image_url != originals[section.pk]: break
                        section.background_image_url=url
                        section.extra={**(section.extra or {}), 'image_alt':photo['title'].rsplit('.',1)[0].replace('_',' '), 'image_credit':{key:photo[key] for key in ('title','artist','license','license_url','source_page')}, 'image_import':{'strategy':'related-web-v1', 'source_page':source, 'query':photo['query'], 'illustrative':photo.get('illustrative',False), 'previous_url':originals[section.pk], 'library_managed':True}}
                        section.save(update_fields=['background_image_url','extra','updated_at'])
                    row['updated'].append({'section':section.key,'url':url,'title':photo['title'],'source':source})
                    break
                except Exception as exc:
                    failed.add(source)
                    row['errors'].append({'source':source,'error':type(exc).__name__ + ': ' + (getattr(exc, 'stderr', b'') or b'').decode(errors='replace')[:160]})
            if not chosen: row['missing'].append(section.key)
            Path(report_path).write_text(json.dumps(reports,indent=2))
        if stdout:
            stdout.write(f'{page.slug}: replaced={len(row["updated"])} distinct={len({x["url"] for x in row["updated"]})} missing={len(row["missing"])}')
            stdout.flush()
    Path(report_path).write_text(json.dumps(reports,indent=2))
    if not dry_run: bump_public_cache()
    return reports
