from django.core.management.base import BaseCommand
from django.db import transaction
from cms.models import NavItem, PageSection, SectionItem, SitePage
from cms.catalog.music_hrefs import canonical_music_href, canonical_music_links
from cms.cache_invalidation import invalidate_public_cms_cache


class Command(BaseCommand):
    help = 'Normalize legacy concert category links in navigation, footer and CMS content. Does not reseed content.'

    @transaction.atomic
    def handle(self, *args, **options):
        count = 0
        for model, fields in [(NavItem, ['href', 'extra']), (SectionItem, ['href', 'extra']), (PageSection, ['cta_href', 'extra']), (SitePage, ['extra'])]:
            for row in model.objects.all().iterator():
                changed = []
                for field in fields:
                    before = getattr(row, field)
                    after = canonical_music_links(before) if field == 'extra' else canonical_music_href(before)
                    if before != after:
                        setattr(row, field, after)
                        changed.append(field)
                if changed:
                    row.save(update_fields=changed + ['updated_at'])
                    count += 1
        transaction.on_commit(invalidate_public_cms_cache)
        self.stdout.write(f'Updated {count} CMS records to /concert-tickets.')
