"""Put event CMS pages back on their catalog slug and clear crossed rugby/Olympics copy.

The over-broad slug repair + undo left some pages on the wrong slug (Olympics page
renamed to a rugby path, or rugby hero still pointing at a Summer Games source URL).
Dry-run unless --apply.
"""
from __future__ import annotations

import json
import re

from django.core.management.base import BaseCommand
from django.db import IntegrityError, transaction

from api.models import Event
from cms.models import PageSection, SitePage
from cms.pages.event_slug import event_page_slug, event_storefront_slug
from cms.pages.kinds import ENTITY_EVENT
from cms.public_cache import bump_public_cache
from cms.slugs import storefront_slugify


OLYMPICS = re.compile(r'summer-games-2028|weightlifting|cycling-track|canoe-slalom|canoe-sprint|shooting-shotgun', re.I)
STOP = frozenset({'', 'vs', 'the', 'and', 'tickets', 'of', 'a', 'pool'})


def _tokens(value: str) -> set[str]:
    return {part for part in storefront_slugify(value or '').split('-') if part not in STOP}


def _overlap(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _wanted_hero(title: str) -> str:
    return title if title.endswith('Tickets') else f'{title} Tickets'


class Command(BaseCommand):
    help = 'Restore event page slugs/hero from catalog Event rows. Dry-run unless --apply.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        apply = options['apply']
        moved = []
        copy_fixed = []
        skipped = []

        with transaction.atomic():
            pages = list(
                SitePage.objects.filter(
                    page_type=SitePage.TYPE_ENTITY_DETAIL,
                    extra__entity_kind=ENTITY_EVENT,
                ).order_by('pk')
            )
            for page in pages:
                extra = dict(page.extra or {})
                event_id = str(extra.get('event_id') or extra.get('catalog_id') or '').strip()
                if not event_id:
                    continue
                event = Event.objects.filter(event_id=event_id).only(
                    'event_id', 'match_name', 'tournament_name',
                ).first()
                if event is None:
                    continue

                # CMS SitePage.slug is max 80 chars; long live URLs live in storefront_href.
                cms_slug = (event_page_slug(event) or '')[:80]
                storefront = event_storefront_slug(event)
                title = (event.match_name or page.title or '').strip()
                if not cms_slug or not title:
                    continue

                title_tokens = _tokens(title)
                slug_tokens = _tokens(page.slug)
                live_tokens = _tokens(storefront) | _tokens(cms_slug)
                slug_mismatch = page.slug not in {cms_slug, storefront[:80]} and _overlap(title_tokens, slug_tokens) < 0.35
                olympics_slug_wrong = bool(OLYMPICS.search(page.slug)) and not OLYMPICS.search(
                    f'{event.tournament_name or ""} {event.match_name or ""}'
                )
                needs_move = page.slug != cms_slug and (
                    slug_mismatch or olympics_slug_wrong or _overlap(title_tokens, live_tokens) >= 0.5
                )

                if needs_move:
                    occupier = SitePage.objects.filter(slug=cms_slug).exclude(pk=page.pk).first()
                    if occupier is not None:
                        other_id = str((occupier.extra or {}).get('event_id') or (occupier.extra or {}).get('catalog_id') or '')
                        if other_id and other_id != event_id:
                            skipped.append((page.pk, page.slug, cms_slug, 'live slug owned'))
                            needs_move = False
                        elif apply:
                            park = f'parked-{occupier.pk}'[:80]
                            occupier.slug = park
                            occupier.save(update_fields=['slug', 'updated_at'])

                if needs_move:
                    moved.append((page.pk, page.slug, cms_slug, title))
                    if apply:
                        try:
                            with transaction.atomic():
                                page.slug = cms_slug
                                extra['storefront_slug'] = storefront
                                extra['storefront_href'] = '/' + storefront
                                extra['title'] = title
                                page.title = title
                                page.extra = extra
                                page.is_published = True
                                page.save(update_fields=['slug', 'title', 'extra', 'is_published', 'updated_at'])
                        except IntegrityError:
                            skipped.append((page.pk, page.slug, cms_slug, 'integrity'))
                            moved.pop()
                            continue

                # Hero / SEO: heading and body must match this event, not a crossed Olympics scrape.
                hero = PageSection.objects.filter(page_id=page.pk, key='hero').first()
                hero_dirty = False
                page_dirty = False
                if hero is not None:
                    heading = hero.heading or ''
                    body = hero.body or ''
                    hero_extra = dict(hero.extra or {})
                    source = str(hero_extra.get('source_url') or '')
                    heading_bad = heading and _overlap(title_tokens, _tokens(heading)) < 0.35
                    body_bad = bool(OLYMPICS.search(body) or OLYMPICS.search(source)) and not OLYMPICS.search(title)
                    source_bad = bool(source) and _overlap(title_tokens, _tokens(source)) < 0.25
                    if heading_bad or body_bad or source_bad:
                        copy_fixed.append(page.pk)
                        if apply:
                            hero.heading = _wanted_hero(title)
                            wanted = f'Compare verified resale tickets for {title}.'
                            hero.body = wanted
                            hero_extra['blocks'] = [{'text': wanted, 'type': 'paragraph', 'level': None, 'links': []}]
                            if source_bad or body_bad:
                                hero_extra.pop('source_url', None)
                                hero_extra['content_source'] = 'restored-from-catalog-event'
                            hero.extra = hero_extra
                            hero.save(update_fields=['heading', 'body', 'extra', 'updated_at'])
                            hero_dirty = True

                seo_title = page.seo_title or ''
                seo_desc = page.seo_description or ''
                if (seo_title and _overlap(title_tokens, _tokens(seo_title)) < 0.35) or (
                    seo_desc and OLYMPICS.search(seo_desc) and not OLYMPICS.search(title)
                ):
                    if page.pk not in copy_fixed:
                        copy_fixed.append(page.pk)
                    if apply:
                        page.seo_title = ''
                        page.seo_description = ''
                        page_dirty = True

                if apply and page_dirty and not needs_move:
                    page.save(update_fields=['seo_title', 'seo_description', 'updated_at'])
                elif apply and page_dirty and needs_move:
                    page.save(update_fields=['seo_title', 'seo_description', 'updated_at'])

                if apply and (needs_move or hero_dirty or page_dirty):
                    extra = dict(page.extra or {})
                    if extra.get('storefront_slug') != storefront or extra.get('storefront_href') != '/' + storefront:
                        extra['storefront_slug'] = storefront
                        extra['storefront_href'] = '/' + storefront
                        extra['title'] = title
                        page.extra = extra
                        page.title = title
                        page.save(update_fields=['title', 'extra', 'updated_at'])

            if apply:
                transaction.on_commit(bump_public_cache)
            else:
                transaction.set_rollback(True)

        verb = 'applied' if apply else 'dry-run'
        self.stdout.write(f'{verb}: move {len(moved)} event pages onto catalog slugs')
        for pk, old, new, title in moved[:30]:
            self.stdout.write(f'  page {pk}: /{old} → /{new} ({title})')
        if len(moved) > 30:
            self.stdout.write(f'  … {len(moved) - 30} more')
        self.stdout.write(f'{verb}: fix hero/SEO on {len(copy_fixed)} pages')
        if skipped:
            self.stdout.write(self.style.WARNING(f'{verb}: skipped {len(skipped)}'))
            for row in skipped[:12]:
                self.stdout.write(f'  page {row[0]}: /{row[1]} → /{row[2]} ({row[3]})')
