"""Point dropped-character duplicates at the live slug (ø→o, $→s). Dry-run unless --apply.

Only rewrites pages that currently live on a Django-dropped slug (bodglimt, aap-rocky).
Apostrophe-only differences (men's → mens) are not aliases and must not redirect.
"""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import IntegrityError, transaction

from api.models import Event, Performer
from cms.hub_slugs import RESERVED_SITE_SLUGS
from cms.models import SitePage
from cms.pages.event_slug import event_storefront_slug
from cms.pages.kinds import ENTITY_ARTIST, ENTITY_EVENT, ENTITY_SPORTS_CATEGORY, ENTITY_TEAM, ENTITY_TOURNAMENT
from cms.slug_redirects import record_slug_redirects
from cms.slugs import dropped_character_slugs, storefront_slugify


ENTITY_KINDS = (ENTITY_TEAM, ENTITY_ARTIST, ENTITY_TOURNAMENT, ENTITY_EVENT)


def _tickets_slug(stem: str) -> str:
    stem = (stem or '').strip('-')
    if not stem:
        return ''
    return stem if stem.endswith('-tickets') else f'{stem}-tickets'


def _page_name(page: SitePage) -> str:
    extra = page.extra or {}
    return str(extra.get('title') or page.title or '').replace(' Tickets', '').strip()


def _live_slug(page: SitePage) -> str:
    extra = page.extra or {}
    kind = extra.get('entity_kind')
    if kind == ENTITY_EVENT:
        event_id = str(extra.get('event_id') or extra.get('catalog_id') or '').strip()
        event = Event.objects.filter(event_id=event_id).only('event_id', 'match_name', 'tournament_name').first()
        if event is not None:
            return event_storefront_slug(event)
    return _tickets_slug(storefront_slugify(_page_name(page)))


def _alias_slugs(page: SitePage) -> list[str]:
    """Django-dropped forms of this page's name (aap-rocky, bodglimt). Empty when the name has none."""
    extra = page.extra or {}
    names = [_page_name(page)]
    if extra.get('entity_kind') == ENTITY_EVENT:
        event_id = str(extra.get('event_id') or extra.get('catalog_id') or '').strip()
        event = Event.objects.filter(event_id=event_id).only('match_name', 'tournament_name').first()
        if event is not None:
            names.append(event.match_name or '')
            names.append(f'{event.tournament_name} {event.match_name}')
    aliases: list[str] = []
    for name in names:
        aliases.extend(dropped_character_slugs(name))
    return list(dict.fromkeys(aliases))


def _page_on_dropped_slug(page: SitePage, aliases: list[str]) -> bool:
    href = str((page.extra or {}).get('storefront_href') or '').strip('/')
    stored = str((page.extra or {}).get('storefront_slug') or '')
    return page.slug in aliases or href in aliases or stored in aliases


def _occupier(slug: str) -> SitePage | None:
    return SitePage.objects.filter(slug=slug).first()


def _can_use_live_slug(page: SitePage, live: str) -> SitePage | None:
    """The page that should own `live`, or None when that slug is not ours to take."""
    if live in RESERVED_SITE_SLUGS:
        return None
    occupier = _occupier(live)
    if occupier is None:
        return page
    if occupier.pk == page.pk:
        return occupier
    extra = occupier.extra or {}
    kind = extra.get('entity_kind')
    if occupier.page_type != SitePage.TYPE_ENTITY_DETAIL:
        return None
    if kind == ENTITY_SPORTS_CATEGORY or kind not in ENTITY_KINDS:
        return None
    page_kind = (page.extra or {}).get('entity_kind')
    if kind != page_kind:
        return None
    return occupier


def _bind_aliases(target: SitePage, live: str, sources: list[str]) -> None:
    extra = dict(target.extra or {})
    aliases = extra.get('storefront_aliases') if isinstance(extra.get('storefront_aliases'), list) else []
    extra['storefront_slug'] = live
    extra['storefront_href'] = '/' + live
    extra['storefront_aliases'] = list(dict.fromkeys([*aliases, *[f'/{slug}' for slug in sources]]))
    target.extra = extra
    if target.slug != live:
        old = '/' + target.slug
        target.slug = live
        target.save(update_fields=['slug', 'extra', 'updated_at'])
        record_slug_redirects(target, old, '/' + live)
    else:
        target.save(update_fields=['extra', 'updated_at'])
    for slug in sources:
        record_slug_redirects(target, '/' + slug, '/' + live)


class Command(BaseCommand):
    help = '308 Django-dropped slugs (aap-rocky, bodglimt) onto the live storefront slug. Dry-run unless --apply.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        apply = options['apply']
        planned = []
        skipped = []
        with transaction.atomic():
            pages = list(
                SitePage.objects.filter(
                    page_type=SitePage.TYPE_ENTITY_DETAIL,
                    extra__entity_kind__in=ENTITY_KINDS,
                ).order_by('pk')
            )
            handled = set()
            for page in pages:
                live = _live_slug(page)
                aliases = _alias_slugs(page)
                if not live or not aliases:
                    continue
                # Only pages that currently sit on a dropped slug. Owning the live
                # slug already is fine; we still add redirects for the dropped forms.
                on_dropped = _page_on_dropped_slug(page, aliases)
                owns_live = page.slug == live
                if not on_dropped and not owns_live:
                    continue
                if live in handled:
                    continue
                target = _can_use_live_slug(page, live)
                if target is None:
                    skipped.append(live)
                    continue
                # Sources are only true dropped-character aliases — never an unrelated
                # page.slug that merely failed to match the computed live slug.
                sources = [slug for slug in aliases if slug != live]
                if on_dropped and page.slug != live and page.slug in aliases:
                    sources.append(page.slug)
                sources = list(dict.fromkeys(sources))
                if not sources:
                    continue
                handled.add(live)
                planned.append({'keep': live, 'redirect': sources, 'page': target.pk})
                if not apply:
                    continue
                try:
                    with transaction.atomic():
                        _bind_aliases(target, live, sources)
                except IntegrityError:
                    skipped.append(live)
                    planned.pop()
                    handled.discard(live)
                    continue
                for slug in sources:
                    duplicate = _occupier(slug)
                    if duplicate is not None and duplicate.pk != target.pk and duplicate.is_published:
                        duplicate.is_published = False
                        duplicate.save(update_fields=['is_published', 'updated_at'])
                Performer.objects.filter(storefront_href__in=[f'/{slug}' for slug in sources]).update(
                    storefront_href='/' + live,
                )
            if not apply:
                transaction.set_rollback(True)
        self.stdout.write(f"{'applied' if apply else 'dry-run'} {len(planned)} pages")
        for row in planned[:50]:
            self.stdout.write(f"  /{row['keep']} <= {', '.join('/' + slug for slug in row['redirect'])}")
        if len(planned) > 50:
            self.stdout.write(f"  … {len(planned) - 50} more")
        if skipped:
            self.stdout.write(self.style.WARNING(
                f"skipped {len(skipped)} live slugs already owned by another page: {', '.join(skipped[:12])}"
            ))
