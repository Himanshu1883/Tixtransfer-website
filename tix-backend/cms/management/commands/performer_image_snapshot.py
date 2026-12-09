"""Apply checked-in performer image URLs without searching or uploading on deployment."""
import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from cms.models import SitePage
from cms.public_cache import bump_public_cache

DEFAULT_FILE = Path(__file__).resolve().parents[2] / 'content' / 'performer_section_images.json'


class Command(BaseCommand):
    help = 'Fill missing performer section images from the S3 snapshot; preserve existing images and text.'

    def add_arguments(self, parser):
        parser.add_argument('--file', default=str(DEFAULT_FILE))

    @transaction.atomic
    def handle(self, *args, **options):
        data = json.loads(Path(options['file']).read_text())
        if data.get('format') != 'performer-images-v1':
            raise CommandError('Invalid performer image snapshot.')
        updated = preserved = missing = 0
        for row in data['pages']:
            pages = SitePage.objects.filter(page_type='entity_detail')
            matches = pages.filter(extra__performer_source_slug=row.get('source_slug')) if row.get('source_slug') else pages.none()
            if not matches.exists() and row.get('catalog_id'):
                matches = pages.filter(extra__entity_kind=row['entity_kind'], extra__catalog_id=row['catalog_id'])
            if not matches.exists():
                matches = pages.filter(slug=row['slug'], extra__entity_kind=row['entity_kind'])
            if matches.count() != 1:
                missing += len(row['sections'])
                self.stderr.write(f'{row["slug"]}: missing or ambiguous CMS page; skipped.')
                continue
            page = matches.first()
            for image in row['sections']:
                section = page.sections.select_for_update().filter(key=image['key']).first()
                if section is None:
                    missing += 1
                    continue
                if section.background_image_url:
                    preserved += 1
                    continue
                url = image['url']
                if not url.startswith('https://'):
                    raise CommandError('Expected an HTTPS image URL.')
                section.background_image_url = url
                section.extra = {**(section.extra or {}), **{k:v for k,v in image.get('extra', {}).items()
                    if k in ('image_alt','image_credit','image_import')}}
                section.save(update_fields=['background_image_url','extra','updated_at'])
                updated += 1
        bump_public_cache()
        self.stdout.write(f'Updated {updated}; preserved {preserved}; missing sections/pages {missing}. No uploads or scraping.')
