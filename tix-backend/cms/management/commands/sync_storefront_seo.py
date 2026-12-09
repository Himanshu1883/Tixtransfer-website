"""Register existing frontend routes without overwriting CMS edits."""
import json
from hashlib import sha256
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from cms.models import SitePage
from cms.public_cache import bump_public_cache
from cms.seo_routes import is_private_path, normalize_path, route_registry


class Command(BaseCommand):
    help = 'Import an export-seo-routes.cjs JSON manifest. Existing CMS metadata is always preserved.'

    def add_arguments(self, parser):
        parser.add_argument('manifest')
        parser.add_argument('--dry-run', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            rows = json.loads(Path(options['manifest']).read_text())
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        if not isinstance(rows, list):
            raise CommandError('The manifest must be an array of page records.')
        registry = route_registry()['by_path']
        count = skipped = 0
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get('path'), str) or not row['path'].startswith('/') or row['path'].startswith('//'):
                raise CommandError('Every record needs a relative public path.')
            path = normalize_path(row['path'])
            if is_private_path(path) or '[' in path or '..' in path.split('/'):
                raise CommandError(f'Not a public page: {path}')
            if path in registry:
                skipped += 1
                continue
            if not options['dry_run']:
                page, created = SitePage.objects.get_or_create(slug='seo-route-' + sha256(path.encode()).hexdigest()[:24], defaults={
                    'title': str(row.get('title') or path)[:255], 'page_type': SitePage.TYPE_CONTENT,
                    'seo_title': str(row.get('title') or path)[:255], 'seo_description': str(row.get('description') or ''),
                    'extra': {'seo_only': True, 'cms_preserved': True, 'seo': {'public_path': path}},
                })
                registry[path] = page.pk
                count += created
            else:
                count += 1
        if not options['dry_run']:
            transaction.on_commit(bump_public_cache)
        self.stdout.write(self.style.SUCCESS(f'{"Would register" if options["dry_run"] else "Registered"} {count} pages; preserved {skipped} existing CMS routes.'))
