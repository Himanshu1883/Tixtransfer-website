from __future__ import annotations

from collections.abc import Callable
import time

from django.conf import settings
from cms.public_cache import batch_public_cache_invalidation

from django.db import close_old_connections, transaction
from api.services.catalog_import import catalog_import
from django.utils import timezone
from django.utils.text import slugify

from api.models import Category, Event, Performer, Tournament, Venue
from api.services.seatsbrokers import (
    SeatsBrokersClient,
    _extract_page_block,
    as_text,
    event_price,
    nested_categories,
    parse_api_datetime,
)
from api.services.venue_blocks import normalize_venue_blocks

LogFn = Callable[[str], None]

def _sync_batches(pages, client, *, tournaments=False, events=False):
    """Bound database work even when the provider ignores its page-size limit."""
    size = max(1, min(100, int(getattr(settings, 'CATALOG_SYNC_BATCH_SIZE', 100))))
    pause = max(0, min(10, float(getattr(settings, 'CATALOG_SYNC_BATCH_PAUSE_SECONDS', 0))))
    check = getattr(client, 'cancel_check', None)
    for rows, page, last in pages:
        if tournaments:
            flattened = []
            for category in rows:
                block = category.get('tournament')
                items = (block.get('data') or []) if isinstance(block, dict) else []
                # Retain categories even if they have no tournaments.
                for item in items or [None]:
                    flattened.append({**category, 'tournament': {
                        'data': [item] if item is not None else []}})
            rows = flattened
        for offset in range(0, max(1, len(rows)), size):
            if callable(check):
                check()
            from storefront.jobs import defer_rebuilds
            with defer_rebuilds():
                yield rows[offset:offset + size], page, last
            # No transaction is held during the pause; cancellation remains responsive.
            remaining = pause
            while remaining > 0:
                if callable(check):
                    check()
                delay = min(0.25, remaining)
                time.sleep(delay)
                remaining -= delay


EVENT_UPDATE_FIELDS = (
    'tournament',
    'category',
    'venue',
    'performer_a',
    'performer_b',
    'tournament_id_external',
    'stadium_id',
    'team_image_a',
    'team_image_b',
    'price_start_from',
    'match_name',
    'team_name_a',
    'team_name_b',
    'team_id_a',
    'team_id_b',
    'match_date',
    'match_time',
    'event_type',
    'category_name',
    'subcategory_name',
    'parent_category_name',
    'tournament_name',
    'stadium_name',
    'stadium_image',
    'country_name',
    'city_name',
    'timezone',
    'additional_time',
    'timezone_name',
    'timezone_offset',
    'additional_time_value',
    'price_with_symbol',
    'icon',
    'currency',
    'event_date_formatted',
    'event_date_utc',
    'event_date_utc_formatted',
    'event_date_expiry',
    'event_date_utc_expiry',
    'synced_at',
)


def _page_label(current_page: int, last_page: int | None) -> str:
    if last_page is not None:
        return f'{current_page}/{last_page}'
    return str(current_page)


def get_or_create_parent_category(name: str, external_id: str = '') -> Category | None:
    name = (name or '').strip()
    if not name:
        return None
    category = Category.objects.filter(parent__isnull=True, name=name).first()
    if category is None:
        return Category.objects.create(
            name=name,
            slug=slugify(name),
            parent=None,
            external_id=as_text(external_id),
        )
    updates = []
    if external_id and not category.external_id:
        category.external_id = as_text(external_id)
        updates.append('external_id')
    if not category.slug:
        category.slug = slugify(name)
        updates.append('slug')
    if updates:
        category.save(update_fields=updates + ['synced_at'])
    return category


def get_or_create_subcategory(
    name: str,
    parent: Category | None,
    *,
    encrypted_id: str = '',
    external_id: str = '',
    source_numeric_id=None,
) -> Category | None:
    name = (name or '').strip()
    if not name:
        return None
    category = Category.objects.filter(name=name, parent=parent).first()
    if category is None:
        return Category.objects.create(
            name=name,
            slug=slugify(name),
            parent=parent,
            encrypted_id=as_text(encrypted_id),
            external_id=as_text(external_id),
            source_numeric_id=source_numeric_id,
        )
    updates = []
    if encrypted_id and category.encrypted_id != encrypted_id:
        category.encrypted_id = as_text(encrypted_id)
        updates.append('encrypted_id')
    if external_id and not category.external_id:
        category.external_id = as_text(external_id)
        updates.append('external_id')
    if source_numeric_id and category.source_numeric_id != source_numeric_id:
        category.source_numeric_id = source_numeric_id
        updates.append('source_numeric_id')
    if updates:
        category.save(update_fields=updates + ['synced_at'])
    return category


class _CatalogIndex:
    def __init__(self) -> None:
        self.parents: dict[str, Category] = {}
        self.children: dict[tuple[int | None, str], Category] = {}
        self.venues: dict[str, Venue] = {}
        self.performers: dict[str, Performer] = {}
        self.tournaments: dict[str, Tournament] = {}
        self.dirty_venues: dict[str, Venue] = {}
        self.dirty_performers: dict[str, Performer] = {}
        self.dirty_tournaments: dict[str, Tournament] = {}

    def parent(self, name: str, external_id: str = '') -> Category | None:
        name = (name or '').strip()
        if not name:
            return None
        key = name.lower()
        category = self.parents.get(key)
        if category is None:
            from api.services.category_taxonomy import resolve_supplier_category
            category = resolve_supplier_category(name)
            self.parents[key] = category
        if external_id and not category.external_id:
            category.external_id = as_text(external_id)
            category.save(update_fields=['external_id', 'synced_at'])
        return category

    def child(
        self,
        name: str,
        parent: Category | None,
        *,
        encrypted_id: str = '',
        external_id: str = '',
        source_numeric_id=None,
    ) -> Category | None:
        name = (name or '').strip()
        if not name:
            return None
        key = (parent.pk if parent else None, name.lower())
        category = self.children.get(key)
        if category is None:
            from api.services.category_taxonomy import resolve_supplier_category
            category = resolve_supplier_category(name, parent.name if parent else '')
            changes = []
            for field, value in (('encrypted_id', encrypted_id), ('external_id', external_id),
                                 ('source_numeric_id', source_numeric_id)):
                if value and not getattr(category, field):
                    setattr(category, field, value)
                    changes.append(field)
            if changes:
                category.save(update_fields=changes)
            self.children[key] = category
        return category

    def venue(self, item: dict) -> Venue | None:
        venue_id = as_text(item.get('stadium_id'))
        if not venue_id:
            return None
        venue = self.venues.get(venue_id)
        if venue is None:
            venue = Venue.objects.only(
                'venue_id', 'name', 'image', 'image_locked', 'city_name', 'country_name'
            ).filter(pk=venue_id).first()
        if venue is None:
            venue = Venue(
                venue_id=venue_id,
                name=as_text(item.get('stadium_name')),
                image=as_text(item.get('stadium_image')),
                city_name=as_text(item.get('city_name')),
                country_name=as_text(item.get('country_name')),
            )
            self.dirty_venues[venue_id] = venue
        else:
            before = (venue.name, venue.image, venue.city_name, venue.country_name)
            venue.name = as_text(item.get('stadium_name')) or venue.name
            incoming_image = as_text(item.get('stadium_image'))
            if not venue.image_locked:
                venue.image = incoming_image or venue.image
            venue.city_name = as_text(item.get('city_name')) or venue.city_name
            venue.country_name = as_text(item.get('country_name')) or venue.country_name
            if before != (venue.name, venue.image, venue.city_name, venue.country_name):
                self.dirty_venues[venue_id] = venue
        self.venues[venue_id] = venue
        return venue

    def performer(self, performer_id: str, name: str, image: str) -> Performer | None:
        performer_id = as_text(performer_id)
        if not performer_id:
            return None
        performer = self.performers.get(performer_id)
        if performer is None:
            performer = Performer.objects.filter(pk=performer_id).first()
        if performer is None:
            performer = Performer(
                performer_id=performer_id,
                name=as_text(name),
                image=as_text(image),
            )
            self.performers[performer_id] = performer
        else:
            incoming_name = as_text(name)
            incoming_image = as_text(image)
            if not performer.name_locked:
                performer.name = incoming_name or performer.name
            if not performer.image_locked:
                performer.image = incoming_image or performer.image
        self.performers[performer_id] = performer
        self.dirty_performers[performer_id] = performer
        return performer

    def tournament(
        self,
        tournament_id: str,
        *,
        name: str,
        category: Category | None,
        parent_name: str,
        sub_name: str,
        image: str = '',
        total_match: int | None = None,
        category_group_id=None,
    ) -> Tournament | None:
        tournament_id = as_text(tournament_id)
        if not tournament_id:
            return None
        tournament = self.tournaments.get(tournament_id)
        if tournament is None:
            tournament = Tournament.objects.select_related('category').filter(pk=tournament_id).first()
        if tournament is None:
            tournament = Tournament(
                tournament_id=tournament_id,
                category=category,
                category_group_id=category_group_id,
                category_name=sub_name,
                parent_category_name=parent_name,
                tournament_name=name,
                tournament_image=as_text(image),
                total_match=total_match or 0,
            )
            self.tournaments[tournament_id] = tournament
        else:
            # The tournament endpoint owns taxonomy. Event payloads can only
            # contain the broad "Sports" group and must not erase Football.
            if category_group_id is not None or tournament.category_group_id is None:
                if category and (category_group_id is not None or not tournament.category_id
                                 or not tournament.category.parent_id
                                 or tournament.category_id == category.pk):
                    tournament.category = category
                if sub_name:
                    tournament.category_name = sub_name
                if parent_name:
                    tournament.parent_category_name = parent_name
            if name and (category_group_id is not None or not tournament.tournament_name):
                tournament.tournament_name = name
            if image:
                tournament.tournament_image = as_text(image)
            if total_match is not None:
                tournament.total_match = total_match
            if category_group_id is not None:
                tournament.category_group_id = category_group_id
        self.tournaments[tournament_id] = tournament
        self.dirty_tournaments[tournament_id] = tournament
        return tournament

    def persist_lookups(self) -> None:
        for venue in self.dirty_venues.values():
            defaults = {
                'name': venue.name,
                'image': venue.image,
                'city_name': venue.city_name,
                'country_name': venue.country_name,
            }
            Venue.objects.defer('blocks', 'block_categories', 'seat_categories').update_or_create(
                venue_id=venue.venue_id, defaults=defaults)
        existing_performers = Performer.objects.only(
            'name', 'image', 'name_locked', 'image_locked'
        ).in_bulk(self.dirty_performers)
        for performer in self.dirty_performers.values():
            defaults = {
                'name': performer.name,
                'image': performer.image,
                'name_locked': performer.name_locked,
                'image_locked': performer.image_locked,
            }
            existing = existing_performers.get(performer.pk)
            if existing:
                if existing.name_locked:
                    defaults['name'] = existing.name
                if existing.image_locked:
                    defaults['image'] = existing.image
                defaults['name_locked'] = existing.name_locked
                defaults['image_locked'] = existing.image_locked
                # A performer save refreshes linked events and CMS pages.
                # An unchanged supplier record needs neither operation.
                if all(getattr(existing, key) == value for key, value in defaults.items()):
                    continue
            Performer.objects.update_or_create(
                performer_id=performer.performer_id,
                defaults=defaults,
            )
        for tournament in self.dirty_tournaments.values():
            Tournament.objects.update_or_create(
                tournament_id=tournament.tournament_id,
                defaults={
                    'category': tournament.category,
                    'category_group_id': tournament.category_group_id,
                    'category_name': tournament.category_name,
                    'parent_category_name': tournament.parent_category_name,
                    'tournament_name': tournament.tournament_name,
                    'tournament_image': tournament.tournament_image,
                    'total_match': tournament.total_match,
                },
            )
        self.dirty_venues.clear()
        self.dirty_performers.clear()
        self.dirty_tournaments.clear()
        # Keep memory bounded to the current batch, including venue map payloads.
        self.venues.clear()
        self.performers.clear()
        self.tournaments.clear()
        self.parents.clear()
        self.children.clear()


def _event_from_item(item: dict, catalog: _CatalogIndex, now) -> Event | None:
    event_id = as_text(item.get('event_id'))
    if not event_id:
        return None
    nested = nested_categories(item)
    from api.services.category_taxonomy import competition_category
    parent_name = (as_text(nested.get('category')) or as_text(item.get('parent_category_name'))
                   or as_text(item.get('category_name')))
    sub_name = (as_text(nested.get('sub_category')) or as_text(item.get('subcategory_name'))
                or as_text(item.get('category_name')))
    # Broad payloads can use an identified competition; never infer from performer names.
    if sub_name.lower() in ('sports', ''):
        sub_name = competition_category(item.get('tournament_name')) or sub_name
    parent = catalog.parent(parent_name, as_text(nested.get('category_id')))
    category = catalog.child(sub_name, parent, external_id=as_text(nested.get('sub_category_id'))) if sub_name else None
    tournament_id = as_text(item.get('tournament_id'))
    tournament = catalog.tournament(
        tournament_id,
        name=as_text(item.get('tournament_name')),
        category=category,
        parent_name=parent_name,
        sub_name=sub_name,
    )
    venue = catalog.venue(item)
    performer_a = catalog.performer(
        as_text(item.get('team_id_a')),
        as_text(item.get('team_name_a')),
        as_text(item.get('team_image_a')),
    )
    performer_b = catalog.performer(
        as_text(item.get('team_id_b')),
        as_text(item.get('team_name_b')),
        as_text(item.get('team_image_b')),
    )
    team_name_a = as_text(item.get('team_name_a'))
    team_name_b = as_text(item.get('team_name_b'))
    team_image_a = as_text(item.get('team_image_a'))
    team_image_b = as_text(item.get('team_image_b'))
    if performer_a is not None:
        if performer_a.name_locked:
            team_name_a = performer_a.name
        if performer_a.image_locked:
            team_image_a = performer_a.image
    if performer_b is not None:
        if performer_b.name_locked:
            team_name_b = performer_b.name
        if performer_b.image_locked:
            team_image_b = performer_b.image
    return Event(
        event_id=event_id,
        tournament=tournament,
        category=category,
        venue=venue,
        performer_a=performer_a,
        performer_b=performer_b,
        tournament_id_external=tournament_id,
        stadium_id=as_text(item.get('stadium_id')),
        team_image_a=team_image_a,
        team_image_b=team_image_b,
        price_start_from=event_price(item),
        match_name=as_text(item.get('match_name')),
        team_name_a=team_name_a,
        team_name_b=team_name_b,
        team_id_a=as_text(item.get('team_id_a')),
        team_id_b=as_text(item.get('team_id_b')),
        match_date=parse_api_datetime(item.get('match_date')),
        match_time=as_text(item.get('match_time')),
        event_type=as_text(item.get('event_type')),
        category_name=as_text(item.get('category_name')) or as_text(nested.get('category')),
        subcategory_name=as_text(item.get('subcategory_name')) or as_text(nested.get('sub_category')),
        parent_category_name=parent_name,
        tournament_name=as_text(item.get('tournament_name')),
        stadium_name=as_text(item.get('stadium_name')),
        stadium_image=as_text(item.get('stadium_image')),
        country_name=as_text(item.get('country_name')),
        city_name=as_text(item.get('city_name')),
        timezone=as_text(item.get('timezone')),
        additional_time=item.get('additional_time'),
        timezone_name=item.get('timezone_name'),
        timezone_offset=as_text(item.get('timezone_offset')),
        additional_time_value=item.get('additional_time_value'),
        price_with_symbol=as_text(item.get('price_with_symbol')),
        icon=as_text(item.get('icon')),
        currency=as_text(item.get('currency')),
        event_date_formatted=as_text(item.get('event_date_formatted')),
        event_date_utc=parse_api_datetime(item.get('event_date_utc')),
        event_date_utc_formatted=as_text(item.get('event_date_utc_formatted')),
        event_date_expiry=parse_api_datetime(item.get('event_date_expiry')),
        event_date_utc_expiry=parse_api_datetime(item.get('event_date_utc_expiry')),
        synced_at=now,
    )


@catalog_import()
def sync_events(
    client: SeatsBrokersClient | None = None,
    log: LogFn | None = None,
    start_page: int = 1,
    on_unchanged: Callable[[int], None] | None = None,
    on_saved=None,
    tournament_id: str | None = None,
    all_events: bool = False,
) -> int:
    client = client or SeatsBrokersClient()
    start_page = max(1, int(start_page))
    if log:
        if start_page > 1:
            log(f'Starting events sync from page {start_page}…')
        else:
            log('Starting events sync…')

    fields = [Event._meta.get_field(name).attname for name in EVENT_UPDATE_FIELDS if name != 'synced_at']
    catalog = _CatalogIndex()
    seen: set[str] = set()
    count = 0
    skipped = 0

    def timed_pages():
        pages = iter(client.iter_all_event_pages(tournament_id, start_page=start_page)
                     if tournament_id or all_events else client.iter_event_pages(start_page=start_page))
        while True:
            started = time.monotonic()
            try:
                rows, page, last = next(pages)
            except StopIteration:
                return
            if log:
                log(f'Fetched events page {_page_label(page, last)}: {len(rows)} rows in '
                    f'{time.monotonic() - started:.1f}s. Saving to database…')
            yield rows, page, last

    for items, current_page, last_page in _sync_batches(timed_pages(), client, events=True):
        with batch_public_cache_invalidation():
            close_old_connections()
            now = timezone.now()
            page_count = 0
            page_events: list[Event] = []
            for item in items:
                event_id = as_text(item.get('event_id'))
                if not event_id or event_id in seen:
                    if not event_id:
                        skipped += 1
                    continue
                seen.add(event_id)
                event = _event_from_item(item, catalog, now)
                if event is None:
                    skipped += 1
                    continue
                page_events.append(event)
            catalog.persist_lookups()
            # A recent live ticket check beats the event list's "from" price (see recent_live_prices).
            from api.services.event_inventory import recent_live_prices
            live_prices = recent_live_prices([event.event_id for event in page_events])
            existing = Event.objects.only('catalog_locked', 'inventory_checked_at', *EVENT_UPDATE_FIELDS).in_bulk(
                [event.pk for event in page_events])
            unchanged = []
            additions, updates, membership = [], [], set()
            save_started = time.monotonic()
            for event in page_events:
                previous = existing.get(event.pk)
                if previous and previous.catalog_locked:
                    continue
                if previous and previous.category_id and (not event.category_id or
                        event.category.name in ('Sports', 'Music', 'Culture, Theatre & Arts')):
                    event.category_id = previous.category_id
                if previous and previous.inventory_checked_at:
                    event.price_start_from = previous.price_start_from
                    event.price_with_symbol = previous.price_with_symbol
                elif event.pk in live_prices:
                    event.price_start_from, event.price_with_symbol = live_prices[event.pk]
                if previous and all(getattr(previous, field) == getattr(event, field)
                                    for field in fields):
                    unchanged.append(event.pk)
                else:
                    if previous:
                        updates.append(event)
                    else:
                        from api.services.catalog_reset import preserve_before_create
                        preserve_before_create(Event, event)
                        additions.append(event)
                if event.category_id:
                    for performer_id in (event.performer_a_id, event.performer_b_id):
                        if performer_id:
                            membership.add((performer_id, event.category_id))
                count += 1
                page_count += 1
            with transaction.atomic():
                # Respect locks applied while the supplier page was being downloaded.
                writable = set(Event.objects.select_for_update().filter(
                    pk__in=[event.pk for event in updates], catalog_locked=False).values_list('pk', flat=True))
                updates = [event for event in updates if event.pk in writable]
                Event.objects.bulk_create(additions, batch_size=100)
                Event.objects.bulk_update(updates, EVENT_UPDATE_FIELDS, batch_size=100)
                through = Performer.categories.through
                if membership:
                    present = set(through.objects.filter(
                        performer_id__in={pid for pid, _ in membership},
                        category_id__in={cid for _, cid in membership}
                    ).values_list('performer_id', 'category_id'))
                    through.objects.bulk_create([through(performer_id=pid, category_id=cid)
                        for pid, cid in membership - present], ignore_conflicts=True, batch_size=100)
                if additions or updates:
                    from cms.public_cache import clear_stable_catalog_blobs, bump_public_cache
                    from storefront.jobs import request_rebuild
                    from api.services.event_listing_price import invalidate_event_card_price_cache
                    from api.services.inventory_invalidation import invalidate_event_inventory
                    for event in additions + updates:
                        invalidate_event_card_price_cache(event.pk)
                        # Preserve independently refreshed inventory when supplier content changes.
                        old = existing.get(event.pk)
                        if old and not old.inventory_checked_at and (
                            old.price_start_from != event.price_start_from or old.currency != event.currency):
                            invalidate_event_inventory(event.pk)
                    content_changed = bool(additions) or any(
                        any(getattr(existing[event.pk], field) != getattr(event, field)
                            for field in fields if field not in {'price_start_from', 'price_with_symbol', 'currency'})
                        for event in updates)
                    if content_changed:
                        clear_stable_catalog_blobs()
                        bump_public_cache()
                        request_rebuild()
                    else:
                        bump_public_cache(scope={'inventory': True})
            if on_saved:
                on_saved(len(additions), len(updates))
            if unchanged:
                touched = Event.objects.filter(pk__in=unchanged, catalog_locked=False).update(synced_at=now)
                if on_unchanged:
                    on_unchanged(touched)
            if log:
                log(
                    f'Events page {_page_label(current_page, last_page)}: '
                    f'+{page_count} synced in {time.monotonic() - save_started:.2f}s (total {count}, skipped {skipped})'
                )

    if log:
        log(f'Events sync finished: {count} synced, {skipped} skipped.')
    return count


def _venue_defaults(item, existing=None):
    blocks, block_categories, seat_categories = normalize_venue_blocks(item)
    try:
        external_numeric_id = int(item['s_id']) if item.get('s_id') is not None else None
    except (TypeError, ValueError):
        external_numeric_id = None
    return {
        'name': as_text(item.get('name')) or (existing.name if existing else ''),
        'image': (existing.image if existing and existing.image_locked else
                  as_text(item.get('venue_image')) or (existing.image if existing else '')),
        'blocks': blocks, 'block_categories': block_categories,
        'seat_categories': seat_categories, 'external_numeric_id': external_numeric_id,
    }


def upsert_venue(item: dict) -> Venue | None:
    venue_id = as_text(item.get('venue_id'))
    if not venue_id:
        return None
    existing = Venue.objects.filter(pk=venue_id).first()
    venue, _ = Venue.objects.update_or_create(venue_id=venue_id, defaults=_venue_defaults(item, existing))
    return venue


def _save_venue_batch(items):
    """One read and batched writes; preserve editorial columns and reset backups."""
    from api.services.catalog_reset import preserve_before_create
    unique = {as_text(item.get('venue_id')): item for item in items if as_text(item.get('venue_id'))}
    now = timezone.now()
    with transaction.atomic():
        existing = Venue.objects.select_for_update().defer('blocks', 'block_categories', 'seat_categories').in_bulk(unique)
        added, updated = [], []
        for pk, item in unique.items():
            row = existing.get(pk) or Venue(venue_id=pk)
            for field, value in _venue_defaults(item, existing.get(pk)).items():
                setattr(row, field, value)
            row.synced_at = now
            if pk in existing:
                updated.append(row)
            else:
                preserve_before_create(Venue, row)
                added.append(row)
        Venue.objects.bulk_create(added, batch_size=100)
        Venue.objects.bulk_update(updated, ['name', 'image', 'blocks', 'block_categories',
            'seat_categories', 'external_numeric_id', 'synced_at'], batch_size=100)
        if unique:
            from cms.public_cache import clear_stable_catalog_blobs, bump_public_cache
            from storefront.jobs import request_rebuild
            clear_stable_catalog_blobs()
            bump_public_cache()
            request_rebuild()
    return len(added), len(updated)


def sync_venue(venue_id: str, client: SeatsBrokersClient | None = None) -> Venue | None:
    """Re-sync a single venue (dashboard "Sync from SeatsBrokers"). None when SeatsBrokers has
    no venue with this id."""
    client = client or SeatsBrokersClient()
    payload = client._get_json('/api/venues', params={'venue_id': venue_id, 'category': 'true'})
    records = _extract_page_block(payload, list_key='data').get('data') or []
    item = next(
        (row for row in records if isinstance(row, dict) and as_text(row.get('venue_id')) == venue_id),
        None,
    )
    return upsert_venue(item) if item else None


@catalog_import()
def sync_venues(
    client: SeatsBrokersClient | None = None,
    log: LogFn | None = None,
    start_page: int = 1,
    on_saved=None,
) -> int:
    client = client or SeatsBrokersClient()
    count = 0
    skipped = 0
    start_page = max(1, int(start_page))

    if log:
        log(f'Starting venues sync from page {start_page}…')

    def timed_pages():
        pages = iter(client.iter_venue_pages(start_page=start_page, page_limit=50))
        while True:
            started = time.monotonic()
            try:
                items, page, last = next(pages)
            except StopIteration:
                return
            if log:
                log(f'Fetched venues page {_page_label(page, last)}: {len(items)} rows in {time.monotonic() - started:.1f}s. Saving…')
            yield items, page, last

    for items, current_page, last_page in _sync_batches(timed_pages(), client):
        with batch_public_cache_invalidation():
            close_old_connections()
            started = time.monotonic()
            added, replaced = _save_venue_batch(items)
            page_count = added + replaced
            skipped += sum(not as_text(item.get('venue_id')) for item in items)
            count += page_count
            if on_saved:
                on_saved(added, replaced, [as_text(item.get('venue_id')) for item in items if as_text(item.get('venue_id'))])
            if log:
                log(f'Venues page {_page_label(current_page, last_page)}: '
                    f'+{page_count} saved in {time.monotonic() - started:.2f}s (total {count}, skipped {skipped})')

    if log:
        log(f'Venues sync finished: {count} synced, {skipped} skipped.')
    return count


@catalog_import()
def sync_tournaments(client: SeatsBrokersClient | None = None, log: LogFn | None = None, *, categories_only=False) -> int:
    client = client or SeatsBrokersClient()
    count = 0
    skipped = 0

    if log:
        log('Starting tournaments sync…')

    catalog = _CatalogIndex()
    for categories, current_page, last_page in _sync_batches(client.iter_tournament_pages(), client, tournaments=True):
        with batch_public_cache_invalidation():
            page_count = 0
            for category_payload in categories:
                parent = catalog.parent(as_text(category_payload.get('parent_category_name')))
                subcategory = catalog.child(
                    as_text(category_payload.get('category_name')),
                    parent,
                    encrypted_id=as_text(category_payload.get('encrypted_id')),
                    source_numeric_id=category_payload.get('id'),
                )
                if categories_only:
                    count += 1
                    continue
                tournament_block = category_payload.get('tournament')
                items = tournament_block.get('data') if isinstance(tournament_block, dict) else []
                for item in items or []:
                    tournament_id = item.get('tournament_id')
                    if not tournament_id:
                        skipped += 1
                        continue
                    total = item.get('total_match', 0)
                    try:
                        total_match = int(total)
                    except (TypeError, ValueError):
                        total_match = 0
                    catalog.tournament(
                        tournament_id,
                        name=as_text(item.get('tournament_name')),
                        category=subcategory,
                        parent_name=as_text(category_payload.get('parent_category_name')),
                        sub_name=as_text(category_payload.get('category_name')),
                        image=as_text(item.get('tournament_image')),
                        total_match=total_match,
                        category_group_id=category_payload.get('id'),
                    )
                    count += 1
                    page_count += 1
            catalog.persist_lookups()
            if log:
                log(
                    f'Tournaments page {_page_label(current_page, last_page)}: '
                    f'+{page_count} synced (total {count}, skipped {skipped})'
                )

    if log:
        log(f'Tournaments sync finished: {count} synced, {skipped} skipped.')
    return count


@catalog_import()
def sync_performers(client=None, log=None):
    """The provider supplies performers inside event rows; save only performers."""
    client = client or SeatsBrokersClient()
    catalog = _CatalogIndex()
    for items, page, last in _sync_batches(client.iter_event_pages(start_page=1), client):
        with batch_public_cache_invalidation():
            for item in items:
                for side in ('a', 'b'):
                    catalog.performer(as_text(item.get(f'team_id_{side}')),
                                      as_text(item.get(f'team_name_{side}')),
                                      as_text(item.get(f'team_image_{side}')))
            catalog.persist_lookups()
        if log:
            log(f'Performers page {_page_label(page, last)} synced.')
