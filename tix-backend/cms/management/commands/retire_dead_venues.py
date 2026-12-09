"""SEO task 15: venues that no longer host events and have no written content (e.g. Highbury).

Lists published venue pages that are not indexable (no copy, no upcoming events). With --apply it
unpublishes them (detail and seating-plan pages), so they answer 404 and leave the sitemap. Pages
are unpublished, not deleted, so one can be restored from the admin if it hosts events again.

    python manage.py retire_dead_venues                         # report
    python manage.py retire_dead_venues --apply                 # unpublish all listed
    python manage.py retire_dead_venues --apply --only highbury # unpublish only these slugs
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from cms.models import SitePage
from cms.public_cache import bump_public_cache
from cms.venue_pages import venue_indexable


class Command(BaseCommand):
    help = 'Unpublish venue pages with no written content and no upcoming events (dry run unless --apply).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--only', nargs='*', default=None, help='Limit to these venue slugs.')

    def handle(self, *args, **options):
        only = set(options['only'] or [])
        dead = []
        for page in SitePage.objects.filter(is_published=True, extra__entity_kind='venue', extra__venue_view='detail').order_by('slug'):
            venue = str((page.extra or {}).get('venue_slug') or page.slug)
            if only and venue not in only and page.slug not in only:
                continue
            if not venue_indexable(page):
                dead.append((page, venue))
                self.stdout.write(f'{page.pk}\t{venue}\t{page.title}')
        if not options['apply']:
            self.stdout.write(self.style.WARNING(f'{len(dead)} venue(s) have no content and no upcoming events. Re-run with --apply.'))
            return
        with transaction.atomic():
            for page, venue in dead:
                SitePage.objects.filter(is_published=True, extra__entity_kind='venue', extra__venue_slug=venue).update(is_published=False)
        if dead:
            bump_public_cache()
        self.stdout.write(self.style.SUCCESS(f'Unpublished {len(dead)} venue(s) and their seating plans.'))
