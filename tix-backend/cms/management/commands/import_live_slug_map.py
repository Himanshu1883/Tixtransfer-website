"""Apply an explicitly supplied live-site ID/slug manifest; never guess identities."""
import json
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.core.exceptions import ValidationError
from django.core.validators import validate_slug
from cms.models import SitePage
from cms.slug_redirects import record_slug_redirects
from cms.seo_routes import page_path


class Command(BaseCommand):
    help = 'Import verified live slugs from JSON [{kind,id,en_slug,ar_slug}]. Dry-run unless --apply.'

    def add_arguments(self, parser):
        parser.add_argument('manifest')
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        with open(options['manifest'], encoding='utf-8') as source:
            rows = json.load(source)
        if not isinstance(rows, list):
            raise CommandError('Expected a JSON array.')
        planned = []
        seen = set()
        with transaction.atomic():
            for row in rows:
                slug = str(row.get('en_slug') or '')
                try:
                    validate_slug(slug)
                except ValidationError as exc:
                    raise CommandError(f'Invalid English slug: {slug}') from exc
                if row.get('ar_slug') not in (None, '', slug):
                    raise CommandError('Distinct Arabic slugs need an explicit localized routing map; refusing to silently discard them.')
                pages = SitePage.objects.select_for_update().filter(extra__entity_kind=row.get('kind'), extra__catalog_id=str(row.get('id')))
                if pages.count() != 1:
                    raise CommandError(f'Expected exactly one page for {row.get("kind")} {row.get("id")}.')
                page = pages.get()
                if slug in seen or SitePage.objects.filter(slug=slug).exclude(pk=page.pk).exists():
                    raise CommandError(f'Slug collision: {slug}')
                seen.add(slug)
                old = page_path(page)
                planned.append({'id': str(page.pk), 'from': old, 'to': '/' + slug})
                if options['apply']:
                    page.slug = slug
                    page.extra = {**(page.extra or {}), 'storefront_slug': slug, 'storefront_href': '/' + slug, 'seo': {**((page.extra or {}).get('seo') or {}), 'public_path': '/' + slug}}
                    page.save(update_fields=['slug', 'extra', 'updated_at'])
                    record_slug_redirects(page, old, '/' + slug)
            self.stdout.write(json.dumps({'applied': options['apply'], 'pages': planned}, indent=2))
