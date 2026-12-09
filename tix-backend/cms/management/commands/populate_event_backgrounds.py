"""Fill empty event backgrounds only, with matched CMS photos or attributed web photos."""
import hashlib
import json
import re
from io import BytesIO
from pathlib import Path
from functools import lru_cache
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import Q
from PIL import Image
from api.models import Event
from cms.models import SitePage, CmsMediaAsset
from cms.media_assets import persist_cms_media
from cms.tournament_web_images import search, fetch, normalized
from cms.public_cache import bump_public_cache, batch_public_cache_invalidation


def assign_missing(event_id, url):
    # Compare-and-set: an admin update during a download must always win.
    return Event.objects.filter(pk=event_id).filter(Q(bg_image='') | Q(bg_image__isnull=True)).update(bg_image=url)


def event_image_subjects(event):
    subjects = [('venue', event.stadium_name)]
    if event.event_type == 'match':
        subjects += [('team', event.team_name_a), ('team', event.team_name_b)]
    elif event.category_name == 'Music':
        subjects += [('artist', event.team_name_a), ('artist', event.match_name)]
    return subjects


def event_web_subjects(event):
    tournament = event.tournament_name or ''
    context = ''
    if any(word in tournament.lower() for word in ('rugby', 'six nations')):
        return [('rugby union', '')]
    elif any(word in tournament.lower() for word in ('wimbledon', 'roland', 'us open')):
        context = 'tennis'
    elif 'ashes' in tournament.lower():
        context = 'cricket'
    elif event.event_type == 'match':
        context = 'football'
    # Resolve recurring competitions once, not each individual day/session.
    if 'Summer Games' in tournament:
        subject = tournament.split(' Summer Games')[0]
        aliases = {'Sailing Dinghy, Skiff & Multihull': 'sailing regatta',
                   'Shooting Rifle & Pistol': 'shooting rifle',
                   'Shooting Shotgun': 'Olympic skeet shooting',
                   'Equestrian Dressage': 'dressage horse',
                   'Equestrian Jumping': 'show jumping horse',
                   'Squash': 'squash court', 'Rhythmic Gymnastics': 'rhythmic gymnastics competition',
                   'Canoe Sprint': 'Canoe sprint', 'Canoe Slalom': 'Canoe slalom'}
        return [(aliases.get(subject, subject), '')]
    if 'golf' in tournament.lower():
        return [('golf tournament', '')]
    if 'boxing' in tournament.lower():
        return [('boxing match', '')]
    if context in ('tennis', 'cricket'):
        return [(re.sub(r'\b20\d{2}\b', '', tournament).strip(), context), (event.stadium_name, context)]
    subjects = [(event.stadium_name, context)]
    if event.event_type == 'match' and event.team_name_a:
        subjects.append((event.team_name_a, context))
    return subjects + [(event.match_name, context)]


def photo_matches_subject(photo, subject, context):
    if any(word in photo['title'].lower() for word in ('cucurbita', 'navy', 'army', 'military', 'morale', 'trophy', 'equipment', 'people at', 'death valley', 'arbeitstiere')): return False
    description = normalized(photo['title']+' '+photo['description']+' '+photo.get('subjects',''))
    terms = [word for word in normalized(subject).split() if len(word) > 3 and word not in ('olympic', 'olympics')]
    if not terms or not all(word in description for word in terms): return False
    if context and context not in description: return False
    if any(word in subject.lower() for word in ('shooting', 'dressage', 'jumping', 'squash', 'gymnastics', 'skateboarding', 'pentathlon', 'weightlifting')) and any(word in photo['title'].lower() for word in ('venue', 'building', 'exterior', 'sign', 'museum')): return False
    return True


def import_photo(photo, subject):
    key = 'events/web/'+hashlib.sha256(photo['source_page'].encode()).hexdigest()
    asset = CmsMediaAsset.objects.filter(library_path=key).first()
    if not asset:
        data = fetch(photo['download_url'], attempts=1)
        with Image.open(BytesIO(data)) as im:
            if im.width < 600 or im.height < 350: return None
            im.thumbnail((1600,1000))
            out = BytesIO(); im.convert('RGB').save(out, 'WEBP', quality=85)
        asset = persist_cms_media(SimpleUploadedFile('event-photo.webp', out.getvalue(), content_type='image/webp'), seo_filename=subject[:100], alt_text=photo['title'][:255])
        asset.library_path=key
        asset.rights_owner=photo.get('artist', '')[:200]
        asset.rights=' | '.join(str(photo.get(k, '')) for k in ('license', 'license_url', 'source_page'))
        asset.save(update_fields=['library_path', 'rights_owner', 'rights'])
    return {'url':asset.public_url, 'matched_subject':subject, 'credit':{k:photo.get(k,'') for k in ('title','artist','license','license_url','source_page')}}


class Command(BaseCommand):
    help = 'Fill missing event bg_image values only; existing/admin images are never replaced.'
    def add_arguments(self, parser):
        parser.add_argument('--web', action='store_true', help='Discover/upload photos for events without matched CMS photos.')
        parser.add_argument('--import-file', default='')
        parser.add_argument('--report', default='cms/content/event_backgrounds.json')
    @batch_public_cache_invalidation()
    def handle(self, *args, **options):
        if not settings.USE_S3_CMS_MEDIA:
            raise CommandError('S3 CMS media storage must be enabled.')
        report_path = Path(options['report'])
        report = json.loads(report_path.read_text()) if report_path.exists() else {'events': {}, 'missing': []}
        if options['import_file']:
            data = json.loads(Path(options['import_file']).read_text())
            updated = sum(assign_missing(pk, row['url']) for pk, row in data['events'].items())
            bump_public_cache()
            self.stdout.write(f'Imported {updated} missing event backgrounds; existing images preserved.')
            return
        pools = {}
        for page in SitePage.objects.filter(extra__entity_kind__in=['team','venue','artist','tournament']).prefetch_related('sections'):
            extra = page.extra or {}
            names = {normalized(extra.get('title') or page.title.removesuffix(' Tickets')), normalized(page.title.removesuffix(' Tickets'))}
            for section in page.sections.all():
                url = section.background_image_url
                if not url or '.svg' in url.lower() or 'seating' in section.key or 'map' in section.key: continue
                if 'amazonaws.com/' not in url: continue
                for name in names:
                    pools.setdefault((extra.get('entity_kind'), name), {})[url] = {'url':url, 'matched_subject':extra.get('title') or page.title, 'credit':(section.extra or {}).get('image_credit', {})}
        @lru_cache(maxsize=512)
        def discover(subject, context):
            if len(subject) < 4: return []
            photos = []
            try:
                for photo in search(f"{subject} {context}".strip()):
                    if not photo_matches_subject(photo, subject, context): continue
                    photos.append(photo)
                    if len(photos) == 3: break
            except Exception:
                pass
            return photos
        @lru_cache(maxsize=512)
        def upload(subject, context):
            for photo in discover(subject, context):
                try:
                    imported = import_photo(photo, subject)
                    if imported: return imported
                except Exception:
                    continue
            return None
        missing = []
        events = Event.objects.filter(Q(bg_image='') | Q(bg_image__isnull=True)).order_by('event_id')
        total=events.count(); updated=0
        for index, event in enumerate(events.iterator(), 1):
            if 'test event' in event.match_name.lower() or event.match_name.lower() == 'admin title':
                missing.append({'id':event.pk,'name':event.match_name})
                continue
            candidates={}
            for kind, subject in event_image_subjects(event):
                candidates.update(pools.get((kind, normalized(subject)), {}))
            if not candidates:
                candidates.update(pools.get(('tournament', normalized(event.tournament_name)), {}))
            chosen=None
            if candidates:
                values=list(candidates.values())
                chosen=values[int(hashlib.sha256(event.match_name.encode()).hexdigest(),16)%len(values)]
            elif options['web']:
                for subject, context in dict.fromkeys(event_web_subjects(event)):
                    if not subject or subject.lower() in ('admin title','tba','tbc','test event'): continue
                    chosen=upload(subject, context)
                    if chosen: break
            if chosen and assign_missing(event.pk, chosen['url']):
                report['events'][event.pk]={'name':event.match_name, **chosen}; updated+=1
            elif not chosen:
                missing.append({'id':event.pk,'name':event.match_name})
            if chosen or index%25==0 or index==total:
                report['missing']=missing
                tmp=report_path.with_suffix('.tmp');tmp.write_text(json.dumps(report,indent=2)+'\n');tmp.replace(report_path)
                self.stdout.write(f'{index}/{total}: updated={updated}, unresolved={len(missing)}')
        report['missing']=missing
        report_path.write_text(json.dumps(report,indent=2)+'\n')
        bump_public_cache()
        self.stdout.write(f'Done: updated={updated}, unresolved={len(missing)}. Existing backgrounds preserved.')
