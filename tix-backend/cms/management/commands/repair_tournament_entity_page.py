from __future__ import annotations

from django.core.management.base import BaseCommand

from cms.models import SitePage
from cms.pages.kinds import ENTITY_TOURNAMENT
from cms.public_cache import bump_public_cache
from cms.content.force import seed_force_context
from cms.content.tournament_entity_page import apply_tournament_entity_copy


class Command(BaseCommand):
    help = (
        'Refresh a tournament entity CMS page (e.g. premier-league-tickets) from seed copy. '
        'Use --all --source-only to apply downloaded source packs without generic fallbacks.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--source-only', action='store_true', help='Only update pages with a downloaded storefront pack; preserve admin content.')
        parser.add_argument('--dry-run', action='store_true', help='List matching pages without writing.')
        parser.add_argument(
            '--slug',
            default='premier-league-tickets',
            help='Tournament entity page slug (default: premier-league-tickets).',
        )
        parser.add_argument(
            '--all',
            action='store_true',
            help='Refresh all published tournament entity pages from available seed packs.',
        )

    def handle(self, *args, **options):
        from cms.content.tournament_pack_registry import get_tournament_copy_pack

        def refresh(page):
            pack = get_tournament_copy_pack(page.slug, str((page.extra or {}).get('title') or page.title))
            if options['source_only'] and (not pack or pack.get('format') != 'storefront_sections_v1'):
                self.stdout.write(f'  skipped {page.slug}: no downloaded source pack')
                return False
            if not options['dry_run']:
                apply_tournament_entity_copy(page, force=True)
            self.stdout.write(f'  {"would update" if options["dry_run"] else "updated"} {page.slug}')
            return True

        with seed_force_context(True):
            if options.get('all'):
                pages = SitePage.objects.filter(
                    page_type=SitePage.TYPE_ENTITY_DETAIL,
                    extra__entity_kind=ENTITY_TOURNAMENT,
                    is_published=True,
                )
                count = 0
                for page in pages:
                    count += int(refresh(page))
                if not options['dry_run']:
                    bump_public_cache()
                self.stdout.write(self.style.SUCCESS(f'{"Matched" if options["dry_run"] else "Updated"} {count} tournament entity page(s).'))
                return

            slug = (options.get('slug') or 'premier-league-tickets').strip()
            page = SitePage.objects.filter(
                slug=slug,
                page_type=SitePage.TYPE_ENTITY_DETAIL,
                extra__entity_kind=ENTITY_TOURNAMENT,
            ).first()
            if page is None:
                self.stderr.write(self.style.ERROR(f'No tournament entity page found for slug={slug}'))
                return
            if not refresh(page):
                return
        if not options['dry_run']:
            bump_public_cache()
        self.stdout.write(
            self.style.SUCCESS(
                f'Tournament entity page (slug={page.slug}). API: /api/cms/tournaments/{page.slug}/'
            )
        )
