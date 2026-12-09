"""Apply the catalogue clock at response time, including cached CMS payloads."""
from django.utils import timezone
from api.models import Event
from cms.catalog.curation import item_entity_ref


def event_ref(value):
    # Page metadata may have entity_kind=event; only card/navigation identities
    # are filtered here, never the containing CMS page itself.
    if (value.get('extra') or {}).get('entity_type') != 'event':
        return None
    return item_entity_ref(value)


def listed_event_ids(payload) -> set[str]:
    """Ids of the events a payload lists (cards and navigation entries)."""
    ids = set()
    def collect(value):
        if isinstance(value, dict):
            ref = event_ref(value)
            if ref and ref[0] == 'event':
                ids.add(ref[1])
            for child in value.values():
                collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)
    collect(payload)
    return ids


def next_listed_start(payload):
    """The earliest start, still to come, of any event the payload lists (None when it lists none).

    A cached payload is kept no longer than this, so it never outlives the start of an event it
    shows. Only the payload's own events count: an event elsewhere in the catalogue starting no
    longer expires every cached page at once."""
    ids = listed_event_ids(payload)
    if not ids:
        return None
    from cms.event_lifecycle import effective_start
    now = timezone.now()
    starts = []
    for event in Event.objects.select_related('seo_lifecycle').only(
            'event_id', 'match_date', 'seo_lifecycle').filter(pk__in=ids):
        starts += [date for date in (event.match_date, effective_start(event)) if date is not None and date > now]
    return min(starts, default=None)


def upcoming_payload(payload):
    ids = listed_event_ids(payload)
    from cms.event_lifecycle import public_state,effective_start
    # This pass only checks the event clock/status. Avoid decoding every catalog
    # field (images, prices, venue/team text) again for every cached response.
    events={str(event.pk):event for event in Event.objects.select_related('seo_lifecycle').only(
        'event_id', 'match_date', 'seo_lifecycle',
    ).filter(pk__in=ids)}
    dates={pk:effective_start(event) for pk,event in events.items()}
    now = timezone.now()
    purchasable = {pk: public_state(event, now=now)['can_purchase'] for pk, event in events.items()}
    def keep(value):
        if isinstance(value, dict):
            if value.get('@type') == 'Event' and value.get('startDate'):
                from django.utils.dateparse import parse_datetime
                date = parse_datetime(str(value['startDate']))
                if date is not None:
                    if timezone.is_naive(date):
                        date = timezone.make_aware(date)
                    if date <= now:
                        value={key:child for key,child in value.items() if key!='offers'}
            ref = event_ref(value)
            if ref and ref[0] == 'event':
                date = dates.get(ref[1])
                if ref[1] not in dates or not purchasable[ref[1]] or (date is not None and date <= now):
                    return None
            return {key: keep(child) for key, child in value.items()}
        if isinstance(value, list):
            return [clean for child in value if (clean := keep(child)) is not None]
        return value
    return keep(payload)
