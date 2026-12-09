"""Undo the over-broad storefront slug repair (apostrophe / slash false aliases).

Keeps only real letter-drop redirects: bodglimt→bodo-glimt, lillestrm→lillestrom,
aap-rocky→asap-rocky. Dry-run unless --apply.
"""
from __future__ import annotations

import json
import re

from django.core.management.base import BaseCommand
from django.db import transaction

from cms.models import PageSection, SEOChange, SEORouteRule, SitePage
from cms.public_cache import bump_public_cache
from cms.slugs import dropped_character_slugs, storefront_slugify


LEGITIMATE_PAIRS = (
    ('bodglimt', 'bodo-glimt'),
    ('lillestrm', 'lillestrom'),
    ('aap-rocky', 'asap-rocky'),
)

STOP = frozenset({'', 'vs', 'the', 'and', 'tickets', 'of', 'a'})

# Hero/SEO bleed from the apostrophe repair (rugby → Olympics pages).
OLYMPICS_BLEED = re.compile(
    r'(Weightlifting|Cycling Track|Canoe Slalom|Canoe Sprint|Shooting Shotgun|'
    r'Rhythmic Gymnastics|Squash|BMX).{0,40}Summer Games 2028',
    re.I,
)


def _bare(path: str) -> str:
    value = (path or '').strip()
    for prefix in ('/en/', '/ar/', '/'):
        if value.startswith(prefix):
            value = value[len(prefix):]
            break
    return value.strip('/')


def _tokens(slug: str) -> set[str]:
    return {part for part in _bare(slug).replace('-tickets', '').split('-') if part not in STOP}


def _is_legitimate(source: str, destination: str) -> bool:
    src = _bare(source)
    dest = _bare(destination)
    return any(bad in src and good in dest for bad, good in LEGITIMATE_PAIRS)


def _is_apostrophe_or_slash_false_alias(source: str, destination: str) -> bool:
    src = _bare(source)
    dest = _bare(destination)
    variants = (
        (src.replace('mens', 'men-s').replace('womens', 'women-s'), dest),
        (src.replace('men-s', 'mens').replace('women-s', 'womens'), dest),
        (re.sub(r'(morning)(afternoon)', r'\1-\2', src), dest),
        (src.replace('morning-afternoon', 'morningafternoon'), dest),
        (re.sub(r'(fri)(sat)(sun)', r'\1-\2-\3', src), dest),
        (src.replace('fri-sat-sun', 'frisatsun'), dest),
    )
    return any(left == right for left, right in variants)


def _is_unrelated(source: str, destination: str) -> bool:
    left, right = _tokens(source), _tokens(destination)
    if not left or not right:
        return False
    overlap = len(left & right) / len(left | right)
    return overlap < 0.35


def _should_disable(rule: SEORouteRule) -> bool:
    if not rule.enabled:
        return False
    if 'slug changed:' not in (rule.reason or ''):
        return False
    if _is_legitimate(rule.source_path, rule.destination_path):
        return False
    # Keep admin / older non-system renames (bournemouth → afc-bournemouth, etc.).
    if (rule.actor_id or '') not in ('', 'system'):
        return False
    return (
        _is_apostrophe_or_slash_false_alias(rule.source_path, rule.destination_path)
        or _is_unrelated(rule.source_path, rule.destination_path)
    )


def _tickets(stem: str) -> str:
    stem = (stem or '').strip('-')
    if not stem:
        return ''
    return stem if stem.endswith('-tickets') else f'{stem}-tickets'


def _expected_live_slug(page: SitePage) -> str:
    from api.models import Event
    from cms.pages.event_slug import event_storefront_slug

    extra = page.extra or {}
    if extra.get('entity_kind') == 'event':
        event_id = str(extra.get('event_id') or extra.get('catalog_id') or '').strip()
        event = Event.objects.filter(event_id=event_id).only('event_id', 'match_name', 'tournament_name').first()
        if event is not None:
            return event_storefront_slug(event)
    name = str(extra.get('title') or page.title or '').replace(' Tickets', '').strip()
    return _tickets(storefront_slugify(name))


class Command(BaseCommand):
    help = 'Disable bad slug redirects from the apostrophe repair; restore pages. Dry-run unless --apply.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        apply = options['apply']
        disabled_rules = []
        restored_pages = []
        cleaned_aliases = []
        republished = []

        with transaction.atomic():
            for rule in SEORouteRule.objects.filter(enabled=True).order_by('pk'):
                if not _should_disable(rule):
                    continue
                disabled_rules.append((rule.source_path, rule.destination_path, rule.pk))
                if apply:
                    rule.enabled = False
                    rule.save(update_fields=['enabled', 'updated_at'])

            for change in SEOChange.objects.filter(source='slug-redirect', actor_id='system').order_by('pk'):
                for row in change.changes or []:
                    after = row.get('after') or {}
                    before = row.get('before')
                    if before is not None or not isinstance(after, dict) or after.get('status') != 301:
                        continue
                    source = row.get('field') or ''
                    dest = after.get('destination') or ''
                    if _is_legitimate(source, dest):
                        continue
                    if not (
                        _is_apostrophe_or_slash_false_alias(source, dest)
                        or _is_unrelated(source, dest)
                    ):
                        continue
                    old, new = _bare(source), _bare(dest)
                    if not old or not new or old == new:
                        continue
                    page = SitePage.objects.filter(pk=change.page_id).first()
                    if page is None or page.slug != new:
                        continue
                    if SitePage.objects.filter(slug=old).exclude(pk=page.pk).exists():
                        continue
                    # Alias binds also log source→dest with before=None on the *target* page.
                    # Only rename back when the page title agrees with the old slug — otherwise
                    # an Olympics page that received a rugby alias gets wrongly renamed to rugby.
                    title = str((page.extra or {}).get('title') or page.title or '')
                    title_tokens = _tokens(title)
                    if title_tokens and len(title_tokens & _tokens(old)) / max(len(title_tokens), 1) < 0.35:
                        continue
                    restored_pages.append((page.pk, new, old))
                    if apply:
                        page.slug = old
                        extra = dict(page.extra or {})
                        extra['storefront_slug'] = old
                        extra['storefront_href'] = '/' + old
                        aliases = extra.get('storefront_aliases') if isinstance(extra.get('storefront_aliases'), list) else []
                        extra['storefront_aliases'] = [href for href in aliases if _bare(href) != new]
                        page.extra = extra
                        page.is_published = True
                        page.save(update_fields=['slug', 'extra', 'is_published', 'updated_at'])

            for page in SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL).iterator():
                extra = dict(page.extra or {})
                aliases = extra.get('storefront_aliases')
                if not isinstance(aliases, list) or not aliases:
                    continue
                name = str(extra.get('title') or page.title or '').replace(' Tickets', '').strip()
                allowed = set(dropped_character_slugs(name))
                kept, removed = [], []
                for href in aliases:
                    bare = _bare(href)
                    if bare in allowed or any(bad in bare for bad, _good in LEGITIMATE_PAIRS):
                        kept.append(href)
                    else:
                        removed.append(href)
                if not removed:
                    continue
                cleaned_aliases.append((page.pk, removed))
                if apply:
                    extra['storefront_aliases'] = list(dict.fromkeys(kept))
                    page.extra = extra
                    page.save(update_fields=['extra', 'updated_at'])

            for page in SitePage.objects.filter(
                page_type=SitePage.TYPE_ENTITY_DETAIL,
                is_published=False,
            ).iterator():
                live = _expected_live_slug(page)
                name = str((page.extra or {}).get('title') or page.title or '').replace(' Tickets', '').strip()
                aliases = dropped_character_slugs(name)
                if page.slug in aliases and live and SitePage.objects.filter(slug=live, is_published=True).exists():
                    continue
                if any(bad in page.slug for bad, _good in LEGITIMATE_PAIRS):
                    if any(
                        SitePage.objects.filter(slug__contains=good, is_published=True).exists()
                        for bad, good in LEGITIMATE_PAIRS
                        if bad in page.slug
                    ):
                        continue
                republished.append((page.pk, page.slug))
                if apply:
                    page.is_published = True
                    page.save(update_fields=['is_published', 'updated_at'])

            restored_copy = []
            for page in SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL).iterator():
                title = (page.title or '').strip()
                if not title or 'Summer Games 2028' in title:
                    continue
                hero = PageSection.objects.filter(page_id=page.pk, key='hero').first()
                body = (hero.body if hero else '') or ''
                hero_extra = dict((hero.extra if hero else {}) or {})
                source = str(hero_extra.get('source_url') or '')
                blocks = hero_extra.get('blocks') if isinstance(hero_extra.get('blocks'), list) else []
                blob = ' '.join([body, source, json.dumps(blocks, ensure_ascii=False), page.seo_title or '', page.seo_description or ''])
                if not OLYMPICS_BLEED.search(blob) and not (
                    hero and hero.heading and OLYMPICS_BLEED.search(hero.heading)
                ):
                    continue
                restored_copy.append(page.pk)
                if not apply or hero is None:
                    continue
                wanted = f'Compare verified resale tickets for {title}.'
                hero.body = wanted
                hero_extra['blocks'] = [{'text': wanted, 'type': 'paragraph', 'level': None, 'links': []}]
                if 'summer-games-2028' in source.lower() or OLYMPICS_BLEED.search(source):
                    hero_extra.pop('source_url', None)
                    hero_extra['content_source'] = 'restored-after-slug-repair'
                if hero.heading and OLYMPICS_BLEED.search(hero.heading):
                    hero.heading = title if title.endswith('Tickets') else f'{title} Tickets'
                hero.extra = hero_extra
                hero.save(update_fields=['body', 'extra', 'heading', 'updated_at'])
                pextra = dict(page.extra or {})
                dirty = False
                src = pextra.get('event_storefront_source')
                if isinstance(src, dict) and OLYMPICS_BLEED.search(json.dumps(src)):
                    pextra.pop('event_storefront_source', None)
                    dirty = True
                if page.seo_title and OLYMPICS_BLEED.search(page.seo_title):
                    page.seo_title = ''
                    dirty = True
                if page.seo_description and OLYMPICS_BLEED.search(page.seo_description):
                    page.seo_description = ''
                    dirty = True
                if dirty:
                    page.extra = pextra
                    page.save(update_fields=['extra', 'seo_title', 'seo_description', 'updated_at'])

            if apply:
                transaction.on_commit(bump_public_cache)
            else:
                transaction.set_rollback(True)

        verb = 'applied' if apply else 'dry-run'
        self.stdout.write(f'{verb}: disable {len(disabled_rules)} redirects')
        for source, dest, _pk in disabled_rules[:40]:
            self.stdout.write(f'  {source} → {dest}')
        if len(disabled_rules) > 40:
            self.stdout.write(f'  … {len(disabled_rules) - 40} more')
        self.stdout.write(f'{verb}: restore {len(restored_pages)} page slugs')
        for pk, new, old in restored_pages[:20]:
            self.stdout.write(f'  page {pk}: /{new} → /{old}')
        self.stdout.write(f'{verb}: clean aliases on {len(cleaned_aliases)} pages')
        self.stdout.write(f'{verb}: re-publish {len(republished)} pages')
        self.stdout.write(f'{verb}: restore hero/SEO copy on {len(restored_copy)} pages')
