"""Team market panels use catalogue identities and successful inventory snapshots only."""
from types import SimpleNamespace
from collections import defaultdict
from cms.dynamic_pricing import _scope_events, _attach_prices
from cms.inventory_snapshots import money
from django.core.cache import cache
from api.services.event_inventory import _summary_key
from cms.event_lifecycle import upcoming_events, effective_start
from cms.pages.catalogs.entity_detail import _is_home_event
from cms.pages.event_slug import event_public_href, event_page_slug


def attach_team_market(payload, locale='en'):
    extra = payload.get('extra') or {}
    if extra.get('entity_kind') != 'team':
        return payload
    from cms.models import SitePage
    stored = SitePage.objects.filter(slug=payload.get('slug')).first()
    if not stored:
        return payload
    # Use canonical English identity, never the translated page title to match records.
    page = SimpleNamespace(extra=stored.extra or {}, title=stored.title)
    identity = str(page.extra.get('catalog_id') or page.extra.get('entity_id') or '')
    name = page.extra.get('title') or page.title
    events = _attach_prices(upcoming_events(_scope_events(page)).order_by('lifecycle_start', 'event_id'))
    ids = [str(event.pk) for event in events]
    # Exactly the same live payload/summary used by fixture cards. SEO snapshots contain
    # fee-inclusive prices and must not be mixed with the storefront listing price.
    known = cache.get_many([key for pk in ids for key in (f'event:inventory:v1:{pk}', _summary_key(pk))])
    from cms.models import EditorialContentState
    updated = dict(EditorialContentState.objects.filter(object_type='api.event_inventory', object_id__in=ids).values_list('object_id', 'modified_at'))
    rows = []
    for event in events:
        inventory = known.get(f'event:inventory:v1:{event.pk}') or known.get(_summary_key(str(event.pk))) or {}
        event._cms_display_inventory = inventory
        amount = money(inventory.get('minimum_price')) if inventory.get('available') else None
        if amount is not None and amount <= 0:
            amount = None
        home = _is_home_event(event, name, identity)
        start = effective_start(event)
        from cms.module_copy import event_timezone
        zone = event_timezone(event)
        rows.append({'id': str(event.pk), 'title': event.match_name, 'subtitle': event.team_name_b if home else event.team_name_a,
            'home': home, 'team_name_a': event.team_name_a, 'team_name_b': event.team_name_b,
            'home_logo': event.team_image_a or '', 'away_logo': event.team_image_b or '',
            'date': start.isoformat() if start else None, 'venue_timezone': str(zone) if zone else 'UTC',
            'tournament_name': event.tournament_name or '',
            'href': event_public_href(event, event_page_slug(event)),
            'amount': str(amount) if amount is not None else None, 'currency': (inventory.get('currency') or event.currency or 'GBP').upper(),
            'prices_updated_at': updated[str(event.pk)].isoformat() if amount and updated.get(str(event.pk)) else None,
            'has_listings': bool(amount), 'inventory_known': bool(inventory)})
    # A mixed-currency minimum is undefined without an explicit exchange-rate source.
    def minimum(items):
        priced = [r for r in items if r['amount'] is not None]
        if not priced or len({r['currency'] for r in priced}) != 1:
            return None
        from decimal import Decimal
        return min(priced, key=lambda r: Decimal(r['amount']))
    grouped = defaultdict(list)
    for row in rows:
        grouped[row['tournament_name']].append(row)
    sections = {s.get('key'): s for s in payload.get('sections', [])}
    price_section = sections.get('live-team-prices')
    pricing = None
    if price_section and price_section.get('is_visible', True):
        pricing = {'heading': price_section.get('heading'), 'kicker': price_section.get('subheading'), 'body': price_section.get('body'),
            'lowest': minimum(rows), 'home': minimum([r for r in rows if r['home']]), 'away': minimum([r for r in rows if not r['home']]),
            'total': len(rows), 'available': sum(r['has_listings'] for r in rows), 'next': rows[0] if rows else None,
            'fixtures': rows, 'competitions': [{'name': key, 'count': len(items), 'lowest': minimum(items)} for key, items in grouped.items()],
            'premier_league': any(key.lower() in ('premier league', 'english premier league') for key in grouped)}
    from cms.team_reference_prices import attach_reference_prices
    attach_reference_prices(payload, events)
    popular_section = stored.sections.filter(key='popular-fixtures', is_visible=True).first()
    popular = None
    if popular_section:
        selected = [str((item.extra or {}).get('entity_id') or (item.extra or {}).get('event_id') or '') for item in popular_section.items.filter(is_visible=True).order_by('sort_order', 'pk')]
        by_id = {row['id']: row for row in rows}
        public_section = sections.get('popular-fixtures') or {}
        popular = {'heading': public_section.get('heading') or popular_section.heading,
                   'fixtures': [by_id[key] for key in dict.fromkeys(selected) if key in by_id][:12]}
    return {**payload, 'extra': {**extra, 'team_market': {'pricing': pricing, 'popular': popular}}}
