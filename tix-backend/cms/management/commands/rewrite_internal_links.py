"""Rewrite imported www.1boxoffice.com links to site-relative storefront paths.

Imported copy (team, event, venue, tournament and city packs) links to our own pages with absolute
https://www.1boxoffice.com/en/... URLs, which send local and staging visitors to the live site. This
rewrites each one to its storefront path (`/track-order`), the storefront adding the visitor's locale.

Each link is checked against this environment's data the way the storefront's /<slug> route
resolves it. A link whose page exists is rewritten to it; one whose page does not exist points at
its listing page when there is a clear one (a World Cup team or stadium page -> the World Cup
page), and is otherwise dropped, its text kept as plain copy, so nothing keeps sending visitors to
the live site. Renamed pages are mapped in cms.internal_links.OLD_PATH_ALIASES. Admin-edited
(cms_preserved) content is rewritten too: only link targets change, never the copy. `source_url`
(where copy was imported from) is a record, not a link, and is left alone.

Dry run by default; pass --apply to save. Re-run after importing packs, which bring the absolute
URLs back. Resolving an event or team slug can create its CMS page, exactly as a storefront visit to
that URL would.
"""
from __future__ import annotations

import re
from collections import Counter

from django.core.management.base import BaseCommand
from django.db import transaction

from cms.internal_links import STOREFRONT_STATIC_PATHS, fallback_path, own_site_path
from cms.models import BlogPost, PageSection, SectionItem
from cms.public_cache import bump_public_cache

_STADIUM_TICKETS = re.compile(r'^(?P<name>[a-z0-9-]+)-stadium-tickets$')


class Command(BaseCommand):
    help = 'Rewrite absolute www.1boxoffice.com links in CMS content to storefront paths (dry run unless --apply).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Save the rewritten links.')
        parser.add_argument('--show', type=int, default=25, help='Listing-page and unlinked paths to list (default 25).')

    def handle(self, *args, **options):
        self._resolved: dict[str, str | None] = {}
        rewritten, redirected, dropped = Counter(), Counter(), Counter()
        UNLINK = ''

        def rewrite(href: str) -> str | None:
            """The new href ('' = drop the link), or None to leave `href` as it is."""
            parsed = own_site_path(href)
            if parsed is None:
                return None
            path, suffix = parsed
            target = self.storefront_path(path)
            if target is not None:
                rewritten[target] += 1
                return target + suffix
            fallback = fallback_path(path)
            if fallback is not None:
                redirected[f'{path} -> {fallback}'] += 1
                return fallback
            dropped[path] += 1
            return UNLINK

        sections, items = [], []
        for section in PageSection.objects.only('id', 'cta_href', 'extra').iterator(chunk_size=500):
            changed = []
            new_cta = rewrite(section.cta_href)
            if new_cta is not None:
                section.cta_href = new_cta
                changed.append('cta_href')
            extra = section.extra or {}
            blocks_changed = False
            for block in extra.get('blocks') or []:
                if not isinstance(block, dict) or not isinstance(block.get('links'), list):
                    continue
                kept = []
                for link in block['links']:
                    new_href = rewrite(link.get('href') or '') if isinstance(link, dict) else None
                    if new_href is None:
                        kept.append(link)
                        continue
                    blocks_changed = True
                    if new_href != UNLINK:
                        kept.append({**link, 'href': new_href})
                block['links'] = kept
            if blocks_changed:
                section.extra = extra
                changed.append('extra')
            if changed:
                sections.append((section, changed))
        for item in SectionItem.objects.only('id', 'href').iterator(chunk_size=500):
            new_href = rewrite(item.href)
            if new_href is not None:
                item.href = new_href
                items.append(item)

        self.stdout.write(f'Changed: {len(sections)} sections and {len(items)} items.')
        self.stdout.write(f'Rewritten to their page: {sum(rewritten.values())} links ({len(rewritten)} distinct pages).')
        self.stdout.write(f'Pointed at a listing page (no page of their own here): {sum(redirected.values())} links.')
        for row, count in redirected.most_common(options['show']):
            self.stdout.write(f'  {count:5}  {row}')
        self.stdout.write(f'Unlinked, text kept (no page or listing here): {sum(dropped.values())} links.')
        for path, count in dropped.most_common(options['show']):
            self.stdout.write(f'  {count:5}  {path}')

        if not options['apply']:
            self.stdout.write('Dry run: nothing saved. Re-run with --apply to save.')
            return
        with transaction.atomic():
            for section, fields in sections:
                # update(): leave updated_at alone, so admin "last saved" times do not move.
                PageSection.objects.filter(pk=section.pk).update(**{field: getattr(section, field) for field in fields})
            for item in items:
                SectionItem.objects.filter(pk=item.pk).update(href=item.href)
        bump_public_cache()
        self.stdout.write(self.style.SUCCESS(f'Saved {len(sections)} sections and {len(items)} items.'))

    def storefront_path(self, path: str) -> str | None:
        """`path` (or the storefront path an old one moved to) when this storefront has the page."""
        if path not in self._resolved:
            self._resolved[path] = self._resolve(path)
        return self._resolved[path]

    def _resolve(self, path: str) -> str | None:
        from cms.api.cities import published_city_page
        from cms.api.resolve import resolve_slug_kind
        from cms.venue_pages import resolve_venue_page

        if path in STOREFRONT_STATIC_PATHS:
            return path
        segments = path.strip('/').split('/')
        if len(segments) == 1:
            slug = segments[0]
            if resolve_slug_kind(slug):
                return path
            # Old stadium pages: /villa-park-stadium-tickets is the venue page /villa-park-tickets.
            match = _STADIUM_TICKETS.match(slug)
            if match and resolve_venue_page(f'{match["name"]}-tickets', 'detail'):
                return f'/{match["name"]}-tickets'
            return None
        if len(segments) == 2:
            section, slug = segments
            # Old seating plans: /villa-park-stadium/seating-plan is /villa-park-seating-plan (or
            # /tottenham-hotspur-stadium-seating-plan, where the venue slug keeps "stadium").
            if slug == 'seating-plan':
                for candidate in dict.fromkeys([f'{section}-seating-plan', f'{section.removesuffix("-stadium")}-seating-plan']):
                    if resolve_slug_kind(candidate):
                        return f'/{candidate}'
                return None
            if section == 'cities' and published_city_page(slug):
                return path
            if section == 'venues' and resolve_venue_page(slug, 'detail'):
                return path
            if section == 'blog' and BlogPost.objects.filter(slug=slug, is_published=True).exists():
                return path
        return None
