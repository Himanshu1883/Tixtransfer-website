"""SEO task 04: football clubs and national teams are teams only, never also artists.

Older artist imports created music (entity_kind=artist) pages for clubs. This lists every artist
page whose slug belongs to a team and, with --apply, unpublishes it (EN and AR share the page).
The team page itself is not touched. Dry run by default.

    python manage.py unpublish_team_artist_pages            # report only
    python manage.py unpublish_team_artist_pages --apply    # unpublish them
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from cms.models import SitePage
from cms.pages.performer_pages import is_team_slug


class Command(BaseCommand):
    help = 'Unpublish artist pages whose slug is a football club or national team.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Unpublish them (default: report only).')

    def handle(self, *args, **options):
        pages = [page for page in SitePage.objects.filter(extra__entity_kind='artist', is_published=True).order_by('slug')
                 if is_team_slug(page.slug)]
        for page in pages:
            self.stdout.write(f'{page.pk}\t{page.slug}\t{page.title}')
        if not options['apply']:
            self.stdout.write(self.style.WARNING(f'{len(pages)} artist page(s) are teams. Re-run with --apply to unpublish them.'))
            return
        with transaction.atomic():
            for page in pages:
                page.is_published = False
                page.save(update_fields=['is_published'])
        self.stdout.write(self.style.SUCCESS(f'Unpublished {len(pages)} artist page(s).'))
