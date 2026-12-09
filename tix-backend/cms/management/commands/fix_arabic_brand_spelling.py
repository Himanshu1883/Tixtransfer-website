"""Normalize the Arabic brand to the spelling requested in the launch report."""

from django.core.management.base import BaseCommand
from django.db import transaction

from cms.models import BlogPost, LocaleString, PageSection, SectionItem, SitePage
from cms.public_cache import bump_public_cache

from cms.arabic_brand import BRAND, fixed

TARGETS = (
    (LocaleString, ('value',), {'locale': 'ar'}),
    (BlogPost, ('title', 'excerpt', 'content_html', 'seo_title', 'seo_description', 'author_bio'), {}),
    (PageSection, ('heading', 'subheading', 'body'), {}),
    (SectionItem, ('title', 'subtitle', 'body'), {}),
    (SitePage, ('title', 'seo_title', 'seo_description'), {}),
)




class Command(BaseCommand):
    help = 'Replace Arabic brand-name variants with وان بوكس أوفيس (dry run unless --apply).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Save the changes (default: report only).')

    def handle(self, *args, **options):
        changes = []
        for model, fields, filters in TARGETS:
            for obj in model.objects.filter(**filters).iterator():
                updated = [name for name in fields if fixed(getattr(obj, name)) != (getattr(obj, name) or '')]
                if updated:
                    changes.append((obj, updated))
                    self.stdout.write(f'{model.__name__} {obj.pk}: {", ".join(updated)}')
        if not options['apply']:
            self.stdout.write(self.style.WARNING(f'{len(changes)} record(s) would change. Re-run with --apply.'))
            return
        with transaction.atomic():
            for obj, updated in changes:
                for name in updated:
                    setattr(obj, name, fixed(getattr(obj, name)))
                obj.save(update_fields=updated)
        if changes:
            bump_public_cache()
        self.stdout.write(self.style.SUCCESS(f'Updated {len(changes)} record(s).'))
