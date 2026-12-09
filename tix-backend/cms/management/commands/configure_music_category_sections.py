from django.core.management.base import BaseCommand
from django.db import transaction
from cms.models import SitePage
from cms.pages.music_category_pages import KIND, configure_event_empty_state
from cms.public_cache import bump_public_cache


class Command(BaseCommand):
    help = 'Add editable empty event messages to music categories; preserve admin text and visibility.'

    @transaction.atomic
    def handle(self, *args, **options):
        pages = SitePage.objects.filter(extra__entity_kind=KIND)
        count = 0
        for page in pages:
            configure_event_empty_state(page)
            count += 1
        bump_public_cache()
        self.stdout.write(f'Configured {count} music category pages.')
