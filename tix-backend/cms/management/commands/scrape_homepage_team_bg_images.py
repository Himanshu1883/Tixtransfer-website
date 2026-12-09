from __future__ import annotations

from django.core.management.base import BaseCommand

from cms.event_bg_scraper import is_poor_event_bg_url
from cms.models import PageSection, SitePage
from cms.pages.catalogs.homepage import build_teams_section_items
from cms.public_cache import bump_public_cache
from cms.team_bg_scraper import (
    ensure_performer_for_team,
    import_team_bg_to_cms,
    resolve_team_bg_source_url,
)


def homepage_teams_section_items() -> list[dict]:
    page = SitePage.objects.filter(
        slug='1boxoffice',
        page_type=SitePage.TYPE_HOMEPAGE,
    ).first()
    if page is None:
        return []
    section = PageSection.objects.filter(page_id=page.pk, key='teams').first()
    extra = dict(section.extra or {}) if section else {}
    return build_teams_section_items(extra)


class Command(BaseCommand):
    help = (
        'For teams on GET /api/cms/homepage/ (teams section), scrape card backgrounds '
        '(manifest action photos / Wikipedia), upload to S3, and set Performer.bg_image.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Print resolved source URLs without downloading or updating performers.',
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Re-import even when bg_image is already set.',
        )
        parser.add_argument(
            '--limit',
            type=int,
            default=0,
            help='Max teams to process (0 = all homepage catalog teams).',
        )
        parser.add_argument(
            '--team-id',
            action='append',
            dest='team_ids',
            default=[],
            help='Only process these catalog team ids (can repeat).',
        )

    def handle(self, *args, **options):
        dry_run = bool(options['dry_run'])
        force = bool(options['force'])
        limit = int(options['limit'] or 0)
        filter_ids = {str(t).strip() for t in (options['team_ids'] or []) if str(t).strip()}

        items = homepage_teams_section_items()
        if filter_ids:
            items = [row for row in items if str(row.get('id') or '') in filter_ids]
        if limit > 0:
            items = items[:limit]

        if not items:
            self.stdout.write(self.style.WARNING('No homepage teams to process.'))
            return

        self.stdout.write(f'Homepage teams to process: {len(items)}')

        updated = 0
        skipped = 0
        failed = 0

        for row in items:
            team_id = str(row.get('id') or '').strip()
            team_name = str(row.get('title') or '').strip()
            if not team_id:
                skipped += 1
                continue

            performer = ensure_performer_for_team(team_id, team_name)
            existing_bg = (performer.bg_image or '').strip()
            if existing_bg and not force and not is_poor_event_bg_url(existing_bg):
                self.stdout.write(f'  skip {team_name} (bg_image already set)')
                skipped += 1
                continue

            source = resolve_team_bg_source_url(team_name)
            if not source:
                self.stdout.write(self.style.WARNING(f'  no source for {team_name} ({team_id})'))
                failed += 1
                continue

            if dry_run:
                self.stdout.write(f'  would import {team_name}: {source[:100]}')
                continue

            public_url = import_team_bg_to_cms(performer, source, force=force)
            if not public_url:
                self.stdout.write(self.style.ERROR(f'  import failed {team_name}'))
                failed += 1
                continue
            updated += 1
            self.stdout.write(self.style.SUCCESS(f'  {team_name} → {public_url[:90]}'))

        if not dry_run and updated:
            bump_public_cache()

        self.stdout.write(
            self.style.SUCCESS(
                f'Done. updated={updated} skipped={skipped} failed={failed} dry_run={dry_run}'
            )
        )
