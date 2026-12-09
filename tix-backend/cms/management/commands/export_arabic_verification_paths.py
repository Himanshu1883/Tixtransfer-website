"""Export the current published Arabic route inventory for read-only render checks."""
import json
from pathlib import Path
from django.core.management.base import BaseCommand
from cms.models import BlogPost, SitePage
from cms.seo_routes import PUBLIC_TYPES, is_private_path, page_path, route_catalog


class Command(BaseCommand):
    help = 'Write canonical published CMS/blog paths for scripts/verify_launch.py; no data changes.'

    def add_arguments(self, parser):
        parser.add_argument('--output', type=Path, required=True)

    def handle(self, *args, **options):
        pages = list(SitePage.objects.filter(is_published=True, page_type__in=PUBLIC_TYPES))
        catalog = route_catalog(pages)
        paths = set()
        for page in pages:
            path = page_path(page, catalog)
            if path and not is_private_path(path):
                paths.add('/ar' + path.rstrip('/'))
        paths.update('/ar/blog/' + slug for slug in BlogPost.objects.filter(is_published=True).values_list('slug', flat=True))
        options['output'].write_text(json.dumps(sorted(paths), ensure_ascii=False, indent=2) + '\n')
        self.stdout.write(f'Exported {len(paths)} published Arabic paths.')
