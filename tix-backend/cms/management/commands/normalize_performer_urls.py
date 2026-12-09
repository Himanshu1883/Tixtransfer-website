from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from cms.models import SitePage, NavItem
from cms.pages.performer_pages import is_music_page
from cms.catalog.music_hrefs import performer_ticket_slug
from cms.catalog.navigation import music_performer_href
from cms.public_cache import bump_public_cache

class Command(BaseCommand):
    help = 'Normalize music performer CMS slugs and navigation URLs to flat -tickets paths.'

    @transaction.atomic
    def handle(self, *args, **options):
        pages = [p for p in SitePage.objects.filter(page_type='entity_detail') if is_music_page(p)]
        for page in pages:
            target=performer_ticket_slug(page.slug)
            if SitePage.objects.filter(slug=target).exclude(pk=page.pk).exists():
                raise CommandError('Slug conflict: '+target+'; no changes saved.')
        for page in pages:
            old=page.slug;page.slug=performer_ticket_slug(old)
            if old != page.slug: page._admin_old_slug=old
            page.save()
        count=0
        for item in NavItem.objects.filter(extra__nav_role='music_performer'):
            href=music_performer_href(item.href,slug=item.slug)
            target=performer_ticket_slug(item.slug)
            if NavItem.objects.filter(menu=item.menu,slug=target).exclude(pk=item.pk).exists():
                raise CommandError('Navigation slug conflict: '+target+'; no changes saved.')
            item.slug=target;item.href=href;item.save(update_fields=['slug','href','updated_at']);count+=1
        transaction.on_commit(bump_public_cache)
        self.stdout.write(f'Normalized {len(pages)} performer pages and {count} navigation links.')
