"""Portable image-only team CMS seed; never replaces section text or admin images."""
import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from cms.models import CmsMediaAsset, PageSection, SitePage
from cms.preserve import is_cms_preserved
from cms.public_cache import bump_public_cache
from cms.management.commands.tournament_snapshot import fields

IMAGE_KEYS = ('image_alt', 'image_credit', 'image_import')

def export_images():
    rows=[]
    for section in PageSection.objects.filter(page__page_type='entity_detail',page__extra__entity_kind='team').exclude(background_image_url='').select_related('page').order_by('page__slug','key'):
        rows.append({'team_id': str((section.page.extra or {}).get('catalog_id') or (section.page.extra or {}).get('entity_id') or ''), 'slug':section.page.slug,'key':section.key,'url':section.background_image_url,'extra':{k:section.extra[k] for k in IMAGE_KEYS if k in (section.extra or {})}})
    urls={r['url'] for r in rows}
    assets=[fields(a) for a in CmsMediaAsset.objects.all() if a.file and a.public_url in urls]
    return {'format':'team-images-v1','sections':rows,'media_assets':assets}

@transaction.atomic
def import_images(data):
    if data.get('format') != 'team-images-v1' or not isinstance(data.get('sections'),list):
        raise CommandError('Invalid team image snapshot.')
    for row in data['sections']:
        if not all(isinstance(row.get(k),str) and row[k] for k in ('slug','key','url')) or not row['url'].startswith('https://'):
            raise CommandError('Invalid team image record.')
    for values in data.get('media_assets',[]):
        lookup={'library_path':values['library_path']} if values.get('library_path') else {'file':values['file']}
        CmsMediaAsset.objects.get_or_create(**lookup,defaults=values)
    counts={'updated':0,'preserved':0,'missing_sections':0,'ambiguous_teams':[]}
    pages = list(SitePage.objects.filter(page_type='entity_detail', extra__entity_kind='team'))
    resolved = {}
    for row in data['sections']:
        identity = (row.get('team_id', ''), row['slug'])
        if identity in resolved:
            continue
        team_id, slug = identity
        matches = [p for p in pages if team_id and str((p.extra or {}).get('catalog_id') or (p.extra or {}).get('entity_id') or '') == team_id]
        if not matches:
            aliases = {slug, slug[:-8] if slug.endswith('-tickets') else slug + '-tickets'}
            matches = [p for p in pages if p.slug in aliases]
        # Several CMS URLs may deliberately refer to the same catalog team.
        # Populate each of those pages; never choose an arbitrary first result.
        if len(matches) > 1 and not (team_id and all(
            str((p.extra or {}).get('catalog_id') or (p.extra or {}).get('entity_id') or '') == team_id
            for p in matches
        )):
            counts['ambiguous_teams'].append(slug)
            matches = []
        resolved[identity] = [p.pk for p in matches]
    for row in data['sections']:
        page_ids = resolved[(row.get('team_id', ''), row['slug'])]
        sections = list(PageSection.objects.select_for_update().filter(page_id__in=page_ids, key=row['key']))
        counts['missing_sections'] += max(1, len(page_ids)) - len(sections)
        for section in sections:
            if section.background_image_url or is_cms_preserved(section.extra):
                counts['preserved']+=1
            else:
                section.background_image_url=row['url']
                section.extra={**(section.extra or {}),**{k:v for k,v in row.get('extra',{}).items() if k in IMAGE_KEYS}}
                section.save(update_fields=['background_image_url','extra','updated_at'])
                counts['updated']+=1
    transaction.on_commit(bump_public_cache)
    return counts

class Command(BaseCommand):
    help='Export/import team section image URLs and media references, preserving existing CMS edits.'
    def add_arguments(self,parser):
        parser.add_argument('action',choices=['export','import'])
        parser.add_argument('--file',default='cms/content/team_section_images.json')
    def handle(self,*args,**options):
        path=Path(options['file'])
        if options['action']=='export':
            data=export_images()
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
            self.stdout.write(f"Exported {len(data['sections'])} section images and {len(data['media_assets'])} media references.")
        else:
            try: data=json.loads(path.read_text())
            except (OSError,ValueError) as exc: raise CommandError(str(exc)) from exc
            counts=import_images(data)
            if counts['ambiguous_teams']:
                self.stderr.write(self.style.WARNING('Skipped ambiguous teams: ' + ', '.join(counts['ambiguous_teams'])))
            if counts['missing_sections']:
                self.stderr.write(self.style.WARNING('Some destinations were not found. Confirm team pages and source sections exist on this server.'))
            self.stdout.write(f"Updated {counts['updated']}; preserved {counts['preserved']}; missing sections {counts['missing_sections']}. Restart API workers if using process-local caches.")
