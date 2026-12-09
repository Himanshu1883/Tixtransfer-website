"""Redirect (301) or remove (410) specific public URLs, English and Arabic together.

Paths are given without the language prefix. Each one gets a rule for /en/<path> and /ar/<path>.
Same protections as the admin routing editor: the destination must be a published CMS page,
a route cannot point at itself or at another redirect, and rules that already pointed at the
old URL are moved to the new destination so visitors never see two hops.

Dry run unless --apply.

    manage.py redirect_pages --redirect /kanye-west-in-abu-dhabi-tickets=/kanye-west-tickets
    manage.py redirect_pages --gone /d41d8cd98f00b204e9800998ecf8427e-tickets --apply
"""
from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from cms.editorial import EditorialError
from cms.models import SEOChange, SEORouteRule, SitePage
from cms.public_cache import bump_public_cache
from cms.routing import route_path
from cms.seo_routes import page_for_path

LANGUAGES = ('/en', '/ar')


def _bare(value: str) -> str:
    """'/en/foo', '/ar/foo' or '/foo' -> '/foo'."""
    value = (value or '').strip()
    for prefix in LANGUAGES:
        if value == prefix or value.startswith(prefix + '/'):
            value = value[len(prefix):] or '/'
            break
    return route_path('/' + value.strip('/'))


class Command(BaseCommand):
    help = 'Redirect (301) or remove (410) public URLs in English and Arabic. Dry run unless --apply.'

    def add_arguments(self, parser):
        parser.add_argument('--redirect', action='append', default=[], metavar='SOURCE=DESTINATION',
                            help='301 from SOURCE to DESTINATION, for example /old-tickets=/new-tickets. Repeatable.')
        parser.add_argument('--gone', action='append', default=[], metavar='SOURCE',
                            help='Return 410 Gone for SOURCE. Repeatable.')
        parser.add_argument('--reason', default='Removed by request: wrong or unwanted URL')
        parser.add_argument('--apply', action='store_true', help='Write the rules. Without it nothing changes.')

    def handle(self, *args, **options):
        plan = []  # (source, destination or '', status)
        for item in options['redirect']:
            if '=' not in item:
                raise CommandError(f'--redirect needs SOURCE=DESTINATION, got {item!r}')
            source, destination = (part.strip() for part in item.split('=', 1))
            plan.append((_bare(source), _bare(destination), 301))
        for source in options['gone']:
            plan.append((_bare(source), '', 410))
        if not plan:
            raise CommandError('Nothing to do. Pass --redirect SOURCE=DESTINATION and/or --gone SOURCE.')

        try:
            rows = self._plan(plan)
        except EditorialError as exc:
            raise CommandError(str(exc)) from exc

        for row in rows:
            self.stdout.write(f"{row['source']:60} -> {row['destination'] or '410 Gone':50} [{row['status']}] {row['note']}")
        if not options['apply']:
            self.stdout.write(self.style.WARNING('Dry run. Add --apply to write these rules.'))
            return
        self._apply(rows, options['reason'])
        self.stdout.write(self.style.SUCCESS(f'Applied {len(rows)} rule(s).'))

    # -- planning -----------------------------------------------------------
    def _plan(self, plan):
        rows = []
        sources = {source for source, _, _ in plan}
        for source, destination, status in plan:
            if destination:
                if source == destination:
                    raise EditorialError(f'{source} cannot redirect to itself.')
                if destination in sources:
                    raise EditorialError(f'{destination} is also being redirected or removed. Choose its final live URL.')
                for prefix in LANGUAGES:
                    page = page_for_path(prefix + destination)
                    if page is None:
                        raise EditorialError(f'{prefix + destination} is not a CMS page. Check the destination.')
                    if not page.is_published:
                        raise EditorialError(f'{prefix + destination} is not published, so it cannot be a redirect destination.')
                    if page_for_path(prefix + source) == page:
                        raise EditorialError(f'{prefix + source} is the same page as the destination.')
            for prefix in LANGUAGES:
                src = prefix + source
                dst = prefix + destination if destination else ''
                existing = SEORouteRule.objects.filter(source_path=src).first()
                note = ''
                if existing and existing.enabled:
                    note = f'replaces rule {existing.status_code} -> {existing.destination_path or "gone"}'
                if dst and SEORouteRule.objects.filter(source_path=dst, enabled=True).exists():
                    raise EditorialError(f'{dst} already redirects or returns 410. Choose its final live URL.')
                pointing = list(SEORouteRule.objects.filter(destination_path=src, enabled=True))
                if pointing and not dst:
                    raise EditorialError(f'Other routes point to {src}: {[r.source_path for r in pointing]}. Redirect them first.')
                if pointing:
                    note = (note + ' ' if note else '') + f'moves {len(pointing)} rule(s) that pointed here'
                rows.append({'source': src, 'destination': dst, 'status': status, 'note': note})
        return rows

    # -- writing ------------------------------------------------------------
    @transaction.atomic
    def _apply(self, rows, reason):
        lock = SitePage.objects.select_for_update().order_by('pk').first()
        if lock is None:
            raise CommandError('Create a CMS page before managing routes.')
        changes = []
        for row in rows:
            src, dst, status = row['source'], row['destination'], row['status']
            before = SEORouteRule.objects.filter(source_path=src).first()
            before_state = {'destination': before.destination_path, 'status': before.status_code, 'enabled': before.enabled} if before else None
            for rule in SEORouteRule.objects.select_for_update().filter(destination_path=src, enabled=True):
                changes.append({'field': rule.source_path, 'before': {'destination': rule.destination_path, 'status': rule.status_code},
                                'after': {'destination': dst, 'status': 301}})
                rule.destination_path = dst
                rule.status_code = 301
                rule.save(update_fields=['destination_path', 'status_code', 'updated_at'])
            SEORouteRule.objects.update_or_create(source_path=src, defaults={
                'destination_path': dst, 'status_code': status, 'reason': reason[:500], 'actor_id': 'system', 'enabled': True})
            changes.append({'field': src, 'before': before_state, 'after': {'destination': dst, 'status': status, 'reason': reason}})
        SEOChange.objects.create(page_id=lock.pk, actor_id='system', source='redirect-pages', before_revision='',
                                 after_revision='', changes=changes)
        transaction.on_commit(bump_public_cache)
