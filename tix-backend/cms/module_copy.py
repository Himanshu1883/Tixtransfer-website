"""Localised module tokens. Missing inventory removes copy, never fabricates a value."""
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from cms.editorial import EditorialError

TOKEN = re.compile(r"\{([a-z_]+)\}")
TOKENS = {'event_name','event_date','event_time','venue','competition','min_price','ticket_count',
          'listing_count','vip_count','vip_min_price','away_count','cheapest_category','season','days_to_event'}


def validate_copy(value):
    for token in TOKEN.findall(value):
        if token not in TOKENS:
            raise EditorialError('Unknown live token: {' + token + '}.')
    if '{' in TOKEN.sub('',value) or '}' in TOKEN.sub('',value):
        raise EditorialError('Use a supported live token inside single braces.')


def event_timezone(event):
    for name in (getattr(event.venue, 'timezone', '') if event.venue_id else '', event.timezone_name, event.timezone):
        if not name: continue
        try: return ZoneInfo(name)
        except (ZoneInfoNotFoundError,ValueError): pass
    return None


def resolve_copy(template, event, season=''):
    values = {'event_name':event['title'],'event_date':event.get('date_text'),
        'event_time':event.get('time_text'), 'venue':event['venue'],'competition':event['competition'],
        'min_price':event.get('amount_text'), 'ticket_count':event.get('ticket_count'),
        'listing_count':event.get('listing_count'),'vip_count':event.get('vip_ticket_count'),
        'vip_min_price':event.get('vip_price_text'),'away_count':event.get('away_ticket_count'),
        'cheapest_category':event.get('cheapest_category'),'season':season,'days_to_event':event.get('days')}
    if any(values.get(key) in (None,'') or (values.get(key)==0 and key!='days_to_event') for key in TOKEN.findall(template)):
        return ''
    return TOKEN.sub(lambda m:str(values[m[1]]),template)
