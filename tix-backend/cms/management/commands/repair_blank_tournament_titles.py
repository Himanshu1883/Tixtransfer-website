"""Name tournaments whose catalogue name is blank, from their own events.

A tournament page that has no name shows its raw catalogue id as its title (a 32-character hex code).
This command takes the name from the events that belong to it: the part of the match name before
' - Session ...' (e.g. 'ABN AMRO Open 2027 - Session 9' -> 'ABN AMRO Open 2027'). It changes only the
name, never the URL. A tournament whose events give no single clear name is skipped and listed.

Dry run unless --apply.
"""
import re

from django.core.management.base import BaseCommand
from django.db import transaction

from api.models import Event, Tournament
from cms.models import SitePage

HEX_ID = re.compile(r'^[0-9a-f]{32}$')
SESSION_SPLIT = re.compile(r'\s+-\s+(?:Session|Day|Round|Part)\b.*$', re.IGNORECASE)


def _name_from_events(tournament_id):
    names = set()
    for match_name in Event.objects.filter(tournament_id=tournament_id).values_list('match_name', flat=True):
        base = SESSION_SPLIT.sub('', (match_name or '').strip()).strip()
        if base:
            names.add(base)
    return names.pop() if len(names) == 1 else None


class Command(BaseCommand):
    help = 'Fill blank tournament names (shown as a hex id) from their events. Dry run unless --apply.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Write the names. Without it nothing changes.')

    def handle(self, *args, **options):
        changes, skipped = [], []
        pages = SitePage.objects.filter(page_type='entity_detail', extra__entity_kind='tournament')
        for page in pages:
            title = str((page.extra or {}).get('title') or page.title or '').strip()
            if not HEX_ID.match(title):
                continue
            tournament_id = str((page.extra or {}).get('catalog_id') or '').strip()
            row = Tournament.objects.filter(pk=tournament_id).first()
            name = _name_from_events(tournament_id) if row else None
            if not name:
                skipped.append(page.slug)
                continue
            changes.append((page, row, name))
            self.stdout.write(f'{page.slug}: {title} -> {name}')

        for skip in skipped:
            self.stdout.write(self.style.WARNING(f'skipped (no single clear name from events): {skip}'))
        if not options['apply']:
            self.stdout.write(self.style.WARNING(f'Dry run. {len(changes)} name(s) would change. Add --apply to write.'))
            return

        with transaction.atomic():
            for page, row, name in changes:
                row.tournament_name = name
                row.save(update_fields=['tournament_name'])
                extra = dict(page.extra or {})
                extra['title'] = name
                page.extra = extra
                if HEX_ID.match(page.title or ''):
                    page.title = name
                page.save(update_fields=['extra', 'title'])
        self.stdout.write(self.style.SUCCESS(f'Named {len(changes)} tournament(s).'))
