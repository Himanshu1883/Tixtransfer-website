"""Portable tournament content snapshots, keyed by slug rather than database IDs."""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from cms.models import CmsMediaAsset, PageSection, SectionItem, SitePage
from cms.public_cache import bump_public_cache


def fields(obj):
    return {
        field.name: str(field.value_from_object(obj)) if field.get_internal_type() == 'FileField' else field.value_from_object(obj)
        for field in obj._meta.concrete_fields
        if not field.primary_key and not field.is_relation
        and field.name not in ('created_at', 'updated_at')
    }


def export_snapshot():
    pages = []
    for page in SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind='tournament').order_by('slug').prefetch_related('sections__items'):
        row = fields(page)
        row['sections'] = []
        for section in page.sections.order_by('sort_order', 'id'):
            data = fields(section)
            data['items'] = [fields(item) for item in section.items.order_by('sort_order', 'id')]
            row['sections'].append(data)
        pages.append(row)
    serialized = json.dumps(pages)
    assets = []
    for asset in CmsMediaAsset.objects.all():
        if asset.file and asset.public_url in serialized:
            assets.append(fields(asset))
    return {'format': 'tournament-snapshot-v1', 'pages': pages, 'media_assets': assets}


@transaction.atomic
def import_snapshot(data, *, skip_conflicts=False, skipped=None):
    if data.get('format') != 'tournament-snapshot-v1' or not isinstance(data.get('pages'), list):
        raise CommandError('Invalid tournament snapshot.')
    # Preflight before changing anything. Never take over another type of page.
    slugs = set()
    accepted = []
    for row in data['pages']:
        slug = row.get('slug')
        if not slug or slug in slugs or row.get('page_type') != SitePage.TYPE_ENTITY_DETAIL or row.get('extra', {}).get('entity_kind') != 'tournament':
            raise CommandError('Invalid or duplicate tournament page in snapshot.')
        slugs.add(slug)
        existing = SitePage.objects.filter(slug=slug).first()
        if existing and (existing.page_type != SitePage.TYPE_ENTITY_DETAIL or (existing.extra or {}).get('entity_kind') != 'tournament'):
            if skip_conflicts:
                if skipped is not None:
                    skipped.append(slug)
                continue
            raise CommandError(f'{slug} already belongs to a non-tournament page. Use --skip-conflicts to preserve it and import the remaining pages.')
        accepted.append(row)
    if not accepted:
        return 0
    for asset in data.get('media_assets', []):
        values = dict(asset)
        library_path = values.get('library_path')
        lookup = {'library_path': library_path} if library_path else {'file': values['file']}
        CmsMediaAsset.objects.update_or_create(**lookup, defaults=values)
    for row in accepted:
        values = dict(row)
        sections = values.pop('sections')
        slug = values.pop('slug')
        page, _ = SitePage.objects.update_or_create(slug=slug, defaults=values)
        keys = []
        for section_row in sections:
            values = dict(section_row)
            items = values.pop('items')
            key = values.pop('key')
            keys.append(key)
            if key == 'reviews' or values.get('extra', {}).get('template_key') == 'reviews':
                values['is_visible'] = False
            section, _ = PageSection.objects.update_or_create(page=page, key=key, defaults=values)
            # Item IDs are database-local. Reconcile by stable display order.
            existing = list(section.items.order_by('sort_order', 'id'))
            for index, item in enumerate(items):
                if index < len(existing):
                    obj = existing[index]
                    for name, value in item.items():
                        setattr(obj, name, value)
                    obj.save()
                else:
                    SectionItem.objects.create(section=section, **item)
            section.items.filter(pk__in=[obj.pk for obj in existing[len(items):]]).delete()
        page.sections.exclude(key__in=keys).delete()
    from cms.pages.entity_storefront_href import clear_entity_page_href_index_cache
    clear_entity_page_href_index_cache()
    transaction.on_commit(bump_public_cache)
    return len(accepted)


class Command(BaseCommand):
    help = 'Export/import exact tournament CMS content and existing S3 references; leaves catalog, users and orders unchanged.'

    def add_arguments(self, parser):
        parser.add_argument('action', choices=('export', 'import'))
        parser.add_argument('--file', required=True)
        parser.add_argument('--skip-conflicts', action='store_true', help='Keep existing non-tournament pages and report their slugs instead of aborting.')
        parser.add_argument('--replace', action='store_true', help='Required for import: replace matching tournament pages, sections and items with snapshot content.')

    def handle(self, *args, **options):
        path = Path(options['file'])
        if options['action'] == 'export':
            data = export_snapshot()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
            self.stdout.write(self.style.SUCCESS(f'Exported {len(data["pages"])} tournament pages and {len(data["media_assets"])} media references to {path}.'))
            return
        if not options['replace']:
            raise CommandError('Import replaces matching tournament content. Export a server backup first, then pass --replace.')
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError) as error:
            raise CommandError(str(error)) from error
        skipped = []
        count = import_snapshot(data, skip_conflicts=options['skip_conflicts'], skipped=skipped)
        for slug in skipped:
            self.stdout.write(self.style.WARNING(f'Skipped {slug}: existing non-tournament page preserved.'))
        self.stdout.write(self.style.SUCCESS(f'Imported {count} tournament pages. Existing S3 objects reused; no uploads or scraping. Restart API workers to clear process-local caches.'))
