from django.core.management.base import BaseCommand
from django.db import transaction
from cms.models import SitePage, PageSection
from cms.pages.performer_pages import is_music_page
from cms.public_cache import bump_public_cache


class Command(BaseCommand):
    help = 'Add editable performer event empty states and catalog discovery slots without replacing admin content.'

    @transaction.atomic
    def handle(self, *args, **options):
        count = 0
        for page in SitePage.objects.filter(page_type='entity_detail'):
            if not is_music_page(page):
                continue
            section, _ = PageSection.objects.get_or_create(page=page, key='upcoming-events', defaults={
                'heading': 'Upcoming Events', 'sort_order': 10, 'extra': {'source': 'catalog'}})
            extra = dict(section.extra or {})
            for key, value in {'empty_heading': 'No upcoming events',
                               'empty_body': 'No dates or tickets are listed yet. Please check back soon, or request tickets and let us know what you are looking for.',
                               'request_ticket_label': 'Request tickets'}.items():
                extra.setdefault(key, value)
            section.extra = extra
            section.save(update_fields=['extra', 'updated_at'])
            for key, heading, order in [('browse-categories', 'Explore Music & Show Categories', 20),
                                        ('related-performers', 'Related Performers', 30)]:
                PageSection.objects.get_or_create(page=page, key=key, defaults={
                    'heading': heading, 'sort_order': order, 'extra': {'source': 'catalog'}})
            count += 1
        bump_public_cache()
        self.stdout.write(f'Configured {count} performer pages; existing copy and visibility preserved.')
