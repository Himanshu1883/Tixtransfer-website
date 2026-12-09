"""Non-destructive upgrade of music CMS presentation and category directory."""
import json
from pathlib import Path
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from cms.models import SitePage, PageSection, SectionItem
from cms.public_cache import bump_public_cache

class Command(BaseCommand):
    help = 'Add missing music UI labels and enable the published category directory without replacing admin copy.'

    @transaction.atomic
    def handle(self, *args, **options):
        labels = json.loads((Path(__file__).resolve().parents[2] / 'content/music_ui_labels.json').read_text())
        pages = SitePage.objects.filter(Q(slug='music-show-tickets') | Q(extra__entity_kind='music_show_category'))
        count = 0
        for page in pages:
            extra = dict(page.extra or {})
            for crumb in extra.get('breadcrumbs', []):
                if isinstance(crumb, dict) and crumb.get('href') == '/music-show-tickets':
                    crumb['href'] = '/music-and-show-tickets'
            extra['labels'] = {**labels, **(extra.get('labels') or {})}
            page.extra = extra
            page.save(update_fields=['extra', 'updated_at'])
            if page.slug == 'music-show-tickets':
                section, created = PageSection.objects.get_or_create(page=page, key='major-leagues', defaults={'heading':'Music & Show Categories', 'sort_order':50, 'extra':{'source':'catalog'}})
                # Existing hand-curated CMS cards are retained; automatic lists use published pages.
                stats = page.sections.filter(key='stats').first()
                if stats and (stats.extra or {}).get('source') != 'cms':
                    if not stats.items.exists():
                        for i, (value, title) in enumerate([('2,400+', 'Verified sellers'), ('12,000+', 'Concerts & shows listed'), ('1M+', 'Fans served since 2006'), ('4.8/5', 'Average review score')]):
                            SectionItem.objects.create(section=stats, title=title, sort_order=i*10, extra={'value':value})
                    stats.extra = {**(stats.extra or {}), 'source':'cms'}
                    stats.save(update_fields=['extra'])
            count += 1
        transaction.on_commit(bump_public_cache)
        self.stdout.write(self.style.SUCCESS(f'Configured {count} music CMS pages; existing labels and content preserved.'))
