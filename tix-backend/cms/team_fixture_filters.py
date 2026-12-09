"""Team fixture controls, applied to the complete catalogue before pagination."""
from decimal import Decimal, InvalidOperation
from django.core.cache import cache
from rest_framework.exceptions import ValidationError


def supports_fixture_filters(page):
    if (page.extra or {}).get('entity_kind') in ('team', 'artist', 'performer', 'tournament'):
        return True
    from cms.pages.performer_pages import is_music_page
    return is_music_page(page)


def filter_options(qs):
    # One distinct projection replaces four full scans for every fixture tab.
    fields = ('tournament_name', 'stadium_name', 'city_name', 'country_name')
    names = ('tournaments', 'venues', 'cities', 'countries')
    values = [set() for _ in fields]
    for row in qs.order_by().values_list(*fields).distinct():
        for index, value in enumerate(row):
            if value:
                values[index].add(value)
    return {name: sorted(value) for name, value in zip(names, values)}


def ticket_matches(row, quantity=None, budget=None, together=False, currency='GBP', ticket_type=''):
    from api.services.event_inventory import active_tickets
    if not active_tickets([row]):
        return False
    if ticket_type:
        import re
        category = str(row.get('seat_category') or '').strip()
        # Use the catalogue's seat category, never its delivery method (e-ticket/paper).
        if not category:
            return False
        hospitality = bool(re.search(r'\b(hospitality|vip|lounge|suite|executive|club level)\b', category, re.I))
        if hospitality != (ticket_type == 'hospitality'):
            return False
    if quantity:
        if int(row['quantity']) < quantity:
            return False
        splits = row.get('split_list')
        if not isinstance(splits, list) or str(quantity) not in {str(x) for x in splits}:
            return False
    if together:
        notes = row.get('ticket_details') or []
        if int(row.get('maxSeatsTogether') or 0) < (quantity or 2) and not any('together' in str(n.get('ticket_name', '')).lower() and 'not ' not in str(n.get('ticket_name', '')).lower() for n in notes if isinstance(n, dict)):
            return False
    if budget is not None:
        payable = row.get('payable_price') or {}
        breakdown = row.get('price_brekdown') or {}
        amount = payable.get('amount') or breakdown.get('total_price') or row['price']
        from api.services.currency import convert
        converted = convert(amount, str(row.get('currency_code') or '').upper(), currency)
        if converted is None or converted > budget:
            return False
    return True


def apply_team_filters(qs, page, request):
    extra = page.extra or {}
    if not supports_fixture_filters(page):
        return qs
    params = request.query_params
    ticket_type = params.get('ticket_type', '')
    if ticket_type not in ('', 'standard', 'hospitality'):
        raise ValidationError({'ticket_type': 'Choose standard or hospitality.'})
    side = params.get('fixture_side', 'all')
    if side not in ('all', 'home', 'away'):
        raise ValidationError({'fixture_side': 'Choose all, home or away.'})
    if side != 'all' and extra.get('entity_kind') == 'team':
        from cms.pages.catalogs.event_fixture import _team_q
        qs = qs.filter(_team_q(str(extra.get('catalog_id') or extra.get('entity_id') or ''), str(extra.get('title') or page.title), home=side == 'home'))
    for param, field in [('fixture_tournament', 'tournament_name'), ('fixture_venue', 'stadium_name'), ('fixture_city', 'city_name'), ('fixture_country', 'country_name')]:
        if params.get(param):
            qs = qs.filter(**{field+'__iexact': params[param]})
    quantity = budget = None
    try:
        if params.get('fixture_quantity'):
            quantity = int(params['fixture_quantity'])
            if not 1 <= quantity <= 20: raise ValueError
        if params.get('fixture_budget'):
            budget = Decimal(params['fixture_budget'])
            if not budget.is_finite() or budget <= 0: raise ValueError
    except (ValueError, InvalidOperation):
        raise ValidationError({'fixture_filters': 'Use a quantity from 1 to 20 and a positive budget.'})
    together = params.get('fixture_together') == '1'
    if quantity is None and budget is None and not together and not ticket_type:
        return qs
    from collections import defaultdict
    from listings.models import Listing
    from listings.sales import public_ticket, service_fee_percent
    from django.utils import timezone
    ids = list(qs.values_list('event_id', flat=True))
    cached = cache.get_many([f'event:inventory:v1:{pk}' for pk in ids])
    # Fresh supplier inventory and current seller stock only; never infer seats from an event's from-price.
    local_by_event = defaultdict(list)
    listings = (Listing.objects.filter(event_id__in=ids, status=Listing.STATUS_ACTIVE, price__gt=0)
        .exclude(event_starts_at__lte=timezone.now())
        .only('id','event_id','quantity','quantity_sold','split','seating','ticket_type','price','currency','seat_category_id','seat_category','block','row')
        .select_related('split','seating','ticket_type').prefetch_related('disclosures','attributes'))
    fee = service_fee_percent()
    for listing in listings:
        local_by_event[listing.event_id].append(public_ticket(listing, fee=fee, category_colors={}))
    matching = []
    for pk in ids:
        local_rows = local_by_event[pk]
        # Supplier ticket IDs are numeric; local UUID tickets must be re-read for current holds.
        rows = [r for r in (cached.get(f'event:inventory:v1:{pk}') or {}).get('tickets', []) if str(r.get('ticket_id','')).isdigit()]
        rows += local_rows
        if any(ticket_matches(row, quantity, budget, together, params.get('fixture_currency', 'GBP').upper(), ticket_type) for row in rows):
            matching.append(pk)
    return qs.filter(event_id__in=matching)
