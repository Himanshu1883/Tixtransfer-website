"""Resolve reference-design ticket ranges from confirmed, fee-inclusive inventory."""
from decimal import Decimal

def attach_reference_prices(payload, events):
    def entries(event):
        inventory = getattr(event, '_cms_display_inventory', {})
        if not inventory.get('available') or inventory.get('currency') != 'GBP':
            return {}
        from api.services.event_inventory import active_tickets
        rows = [r for r in active_tickets(inventory.get('tickets', [])) if r.get('currency_code') == 'GBP']
        amounts = [Decimal(str(r['price'])) for r in rows]
        categories = {}
        for row in rows:
            category = row.get('category_name') or row.get('seat_category') or ''
            if category: categories[category] = min(categories.get(category, Decimal(str(row['price']))), Decimal(str(row['price'])))
        vip = [Decimal(str(r['price'])) for r in rows if r.get('is_vip') is True]
        return {'minimum_price':min(amounts) if amounts else inventory.get('minimum_price'),
                'maximum_price':max(amounts) if amounts else inventory.get('minimum_price'),
                'vip_minimum':min(vip) if vip else None,'category_minima':categories}
    def label(lo, hi):
        return f'£{lo:,.2f}' if lo == hi else f'£{lo:,.2f} – £{hi:,.2f}'
    for section in payload.get('sections', []):
        design = (section.get('extra') or {}).get('reference_design')
        if not isinstance(design, dict): continue
        if design.get('kind') == 'range':
            for row in design.get('ranges', []):
                title = row.get('l', '').lower(); selected = []
                for event in events:
                    tournament = (event.tournament_name or '').lower(); match = (event.match_name or '').lower()
                    is_premium = any(n in match for n in ('liverpool','manchester city','manchester united'))
                    if 'standard' in title: applies = 'premier league' in tournament and not is_premium and 'tottenham' not in match
                    elif 'liverpool' in title: applies = 'premier league' in tournament and is_premium
                    elif 'derby' in title: applies = 'tottenham' in match
                    elif 'fa cup' in title: applies = any(n in tournament for n in ('fa cup','carabao','efl cup'))
                    elif 'champions' in title: applies = 'champions league' in tournament
                    else: applies = True
                    if not applies: continue
                    summary = entries(event)
                    if 'hospitality' in title:
                        values = [summary.get('vip_minimum')]
                    else: values = [summary.get('minimum_price'), summary.get('maximum_price')]
                    selected.extend(Decimal(str(v)) for v in values if v is not None)
                if selected:
                    lo, hi = min(selected), max(selected)
                    row.update(txt=label(lo,hi),lo=float(lo),hi=float(hi))
                else: row.update(txt='N/A',lo=0,hi=0)
            design['max'] = max([row.get('hi',0) for row in design.get('ranges',[])]+[1])
        if design.get('kind') == 'hosp':
            for card in design.get('cards',[]):
                terms = [word.strip().lower().removeprefix('the ') for word in card.get('k','').split(' and ')]
                values = [Decimal(str(amount)) for event in events for category, amount in entries(event).get('category_minima',{}).items() if any(term in category.lower() for term in terms)]
                card['v'] = label(min(values),max(values)) if values else 'N/A'
