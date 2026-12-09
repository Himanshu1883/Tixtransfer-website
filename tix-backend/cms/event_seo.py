"""Verified event SEO facts; reads stored inventory and never calls a supplier."""
from cms.derived_cache import cached_model_metadata, cached_value
from cms.inventory_snapshots import summaries
from cms.module_copy import event_timezone
from cms.event_lifecycle import effective_start
from cms.content_dates import content_date


def event_schema_type(event):
    """Classify from stored taxonomy, not from `other` or the venue name."""
    from api.services.category_taxonomy import ALIASES, PARENTS, norm, competition_category
    # Olympic sessions can arrive under the supplier's generic Concert category.
    # A recognized competition/discipline is stronger evidence than that fallback.
    if competition_category(event.tournament_name) or competition_category(event.match_name):
        return 'SportsEvent'
    labels = []
    category = event.category if event.category_id else None
    seen = set()
    while category and category.pk not in seen:
        seen.add(category.pk)
        labels.append(category.name)
        category = category.parent
    labels.extend([event.subcategory_name, event.category_name, event.parent_category_name])
    for label in labels:
        name = ALIASES.get(norm(label), label)
        visited = set()
        while True:
            # Schema spec: comedy, theatre and festivals have their own event types.
            if name in SPECIFIC_EVENT_TYPES:
                return SPECIFIC_EVENT_TYPES[name]
            if name in PARENTS and name not in visited:
                visited.add(name)
                name = PARENTS[name]
            else:
                break
        if name == 'Music':
            return 'MusicEvent'
        if name == 'Sports':
            return 'SportsEvent'
    return 'SportsEvent' if event.event_type == 'match' else 'Event'


SPECIFIC_EVENT_TYPES = {'Comedy': 'ComedyEvent', 'Theatre': 'TheaterEvent', 'Festivals': 'Festival'}
SPORT_LABELS = {'F1': 'Formula 1'}


def event_sport(event):
    """The named sport ("Football", "Rugby"), only when a stored category says so."""
    from api.services.category_taxonomy import ALIASES, PARENTS, norm
    labels = []
    category = event.category if event.category_id else None
    seen = set()
    while category and category.pk not in seen:
        seen.add(category.pk)
        labels.append(category.name)
        category = category.parent
    labels.extend([event.subcategory_name, event.category_name, event.parent_category_name])
    for label in labels:
        name = ALIASES.get(norm(label), label)
        if PARENTS.get(name) == 'Sports':
            return SPORT_LABELS.get(name, name)
    return ''


def venue_schema_type(name, event_type=None):
    """StadiumOrArena, MusicVenue or Place: chosen from the venue name and the event kind.

    `event_type` None is a venue page with no single event kind: unknown names stay stadiums."""
    import re
    label = (name or '').lower()
    if re.search(r'circuit|speedway|raceway|autodrom|golf|course|museum|tower|palace|castle|garden|beach|bridge|cathedral', label):
        return 'Place'
    if event_type in (None, 'MusicEvent', 'Festival', 'ComedyEvent', 'TheaterEvent') and re.search(
            r'\bhall\b|theatre|theater|opera|club|ballroom|auditorium|palladium|forum', label):
        return 'MusicVenue'
    if re.search(r'stadium|arena|stade|estadio|stadion|field|dome|ground|park|bowl|olympi|coliseum|centre|center', label):
        return 'StadiumOrArena'
    return {None: 'StadiumOrArena', 'SportsEvent': 'StadiumOrArena', 'MusicEvent': 'MusicVenue', 'Festival': 'MusicVenue'}.get(event_type, 'Place')


def entity_sport(kind, catalog_id):
    """The sport of a club or competition, from its stored categories; '' when none says so."""
    from api.models import Performer, Tournament
    from api.services.category_taxonomy import ALIASES, PARENTS, norm
    if not catalog_id:
        return ''
    if kind == 'tournament':
        row = Tournament.objects.filter(pk=str(catalog_id)).select_related('category').first()
        labels = [row.category.name if row and row.category_id else '', row.category_name if row else '']
    else:
        row = Performer.objects.filter(pk=str(catalog_id)).first()
        labels = list(row.categories.values_list('name', flat=True)) if row else []
    for label in labels:
        name = ALIASES.get(norm(label), label)
        if PARENTS.get(name) == 'Sports':
            return SPORT_LABELS.get(name, name)
    return ''


def published_page_url(kind, catalog_id, locale='en'):
    return cached_value('published-url', [kind, str(catalog_id), locale],
        lambda: _published_page_url(kind, catalog_id, locale))


def _published_page_url(kind, catalog_id, locale='en'):
    """The public URL of the published CMS page for a catalogue entity, or ''."""
    from cms.seo import canonical_url, localized_storefront_url, page_config
    from cms.seo_routes import first_entity_page
    if not catalog_id:
        return ''
    page = first_entity_page((kind,), catalog_id)
    if not page:
        return ''
    return localized_storefront_url(canonical_url(page_config(page), page), locale)


def venue_schema_facts(venue):
    if not venue:
        return {}
    address = {key: value for key, value in {
        'streetAddress': venue.address, 'addressLocality': venue.city_name,
        'addressRegion': venue.address_region,
        'addressCountry': venue.country_code or venue.country_name,
        'postalCode': venue.postal_code,
    }.items() if value}
    # Imported venue pages can reference a different supplier venue ID than
    # their displayed events. Use the same exact stadium-name identity only
    # when all populated catalogue locations agree; never guess an address.
    if venue.name and ('addressLocality' not in address or 'addressCountry' not in address):
        from api.models import Event
        from django.db.models import Q
        events = Event.objects.filter(Q(venue_id=venue.pk) | Q(stadium_name__iexact=venue.name.strip()))
        for field, key in [('city_name', 'addressLocality'), ('country_name', 'addressCountry')]:
            values = list(events.exclude(**{field: ''}).order_by().values_list(field, flat=True).distinct()[:2])
            if key not in address and len(values) == 1:
                address[key] = values[0]
    facts = {'address': {'@type': 'PostalAddress', **address}} if address else {}
    if venue.latitude is not None and venue.longitude is not None:
        facts['geo'] = {'@type': 'GeoCoordinates', 'latitude': float(venue.latitude), 'longitude': float(venue.longitude)}
    if venue.capacity:
        facts['maximumAttendeeCapacity'] = venue.capacity
    return facts


def performer_schema_facts(event, locale='en'):
    """Use the linked identity and its published CMS page, never a guessed route."""
    from cms.seo import absolute_url, localized_storefront_url, site_url
    from cms.seo_routes import first_entity_page
    from cms.pages.performer_pages import artist_schema_type
    result, seen = [], set()
    sport_event = event_schema_type(event) == 'SportsEvent'
    for performer in (event.performer_a, event.performer_b):
        if not performer or not performer.name or performer.pk in seen:
            continue
        seen.add(performer.pk)
        page = first_entity_page(('team', 'artist'), performer.pk)
        kind = {'person': 'Person', 'music_group': 'MusicGroup', 'sports_team': 'SportsTeam'}.get(performer.schema_type)
        if page and page.extra.get('entity_kind') == 'artist':
            kind = artist_schema_type(page)
        if not kind and page:
            kind = 'SportsTeam' if page.extra.get('entity_kind') == 'team' else artist_schema_type(page)
        kind = kind or 'PerformingGroup'
        if sport_event and kind == 'PerformingGroup':
            kind = 'SportsTeam'
        node = {'@type': kind, 'name': performer.name}
        image = performer.image or performer.bg_image
        if page:
            extra = page.extra or {}
            path = performer.storefront_href or extra.get('storefront_href') or extra.get('public_href') or '/' + page.slug
            url = localized_storefront_url(absolute_url(path, site_url()), locale)
            node.update({'url': url, '@id': url + '#entity'})
            hero = page.sections.filter(key='hero', is_visible=True).first()
            image = image or (hero.background_image_url if hero else '') or page.seo_image_url
        if image:
            node['image'] = absolute_url(image, site_url())
        result.append(node)
    return result


@cached_model_metadata('event-seo', ttl=15, event=True)
def event_seo_facts(event, locale='en'):
    start = effective_start(event)
    zone = event_timezone(event)
    local = start.astimezone(zone) if start and zone else start
    venue = event.venue if event.venue_id else None
    snapshot = summaries([event.pk]).get(str(event.pk), {})
    currencies = snapshot.get('currencies') or {}
    currency = event.currency if event.currency in currencies else next(iter(currencies), '')
    price = currencies.get(currency, {})
    from cms.models import EditorialContentState
    dates = dict(EditorialContentState.objects.filter(object_id=str(event.pk),
        object_type__in=['api.event_inventory', 'api.event']).values_list('object_type', 'modified_at'))
    inventory_modified = dates.get('api.event_inventory')
    modified = max(filter(None, dates.values()), default=None)
    performers = performer_schema_facts(event, locale)
    schema_type = event_schema_type(event)
    venue_name = (venue.name if venue else '') or event.stadium_name or ''
    schema_venue = None
    if venue_name and venue_name.strip().lower() not in ('tba', 'tbc'):
        schema_venue = {'@type': venue_schema_type(venue_name, schema_type), 'name': venue_name}
        venue_url = published_page_url('venue', venue.pk if venue else '', locale)
        if venue_url:
            schema_venue.update({'url': venue_url, '@id': venue_url + '#entity'})
        schema_venue.update({key: value for key, value in venue_schema_facts(venue).items() if key in ('geo', 'maximumAttendeeCapacity')})
    schema_tournament = None
    if event.tournament_name:
        schema_tournament = {'@type': 'SportsOrganization' if schema_type == 'SportsEvent' else 'Organization',
                             'name': event.tournament_name}
        tournament_url = published_page_url('tournament', event.tournament_id, locale)
        if tournament_url:
            schema_tournament.update({'url': tournament_url, '@id': tournament_url + '#entity'})
    return {
        'schema_type': schema_type,
        'schema_sport': event_sport(event) if schema_type == 'SportsEvent' else '',
        'schema_venue': schema_venue,
        'schema_tournament': schema_tournament,
        'schema_currency': currency or event.currency or '',
        'schema_inventory_state': snapshot.get('state', 'unknown'),
        'schema_performers': performers,
        'external_numeric_id': event.external_numeric_id,
        'is_olympic_session': event.is_olympic_session,
        'session_label': event.session_label,
        'start_date': local.isoformat() if local else None,
        'venue_timezone': str(zone) if zone else '',
        'venue_address': {key: value for key, value in {
            '@type': 'PostalAddress', 'streetAddress': venue.address if venue else '',
            'addressRegion': venue.address_region if venue else '',
            'addressLocality': event.city_name or (venue.city_name if venue else ''),
            'postalCode': venue.postal_code if venue else '',
            'addressCountry': (venue.country_code or venue.country_name or event.country_name) if venue else event.country_name,
        }.items() if value},
        'organizer': None,  # Participation does not establish the event organizer.
        'ticket_summary': {'currency': currency, **price} if price and snapshot.get('state') == 'live' else None,
        'seo_offer': {'price': price['minimum_price'], 'lowPrice': price['minimum_price'],
            'highPrice': price.get('maximum_price') or price['minimum_price'],
            'offerCount': price.get('listing_count') or 1, 'priceCurrency': currency,
            'availability': 'https://schema.org/InStock'} if price.get('fees_included') and snapshot.get('state') == 'live' else None,
        'prices_updated_at': inventory_modified.isoformat() if price and inventory_modified else None,
        'prices_checked_at': snapshot.get('captured_at') if price else None,
        'date_modified': modified.isoformat() if modified else None,
    }


def olympic_session_page(page, *, event_lookup=None):
    """Recognize imported session routes even before the catalog flag is populated."""
    import re
    from api.models import Event
    extra = page.extra or {}
    values = [page.slug, extra.get('storefront_slug'), extra.get('storefront_href'),
              extra.get('public_href')]
    route = next((str(value) for value in values if value
                  and re.search(r'summer-games-2028', str(value), re.I)
                  and re.search(r'(?:^|[-/])[a-z]{3}\d{1,3}(?=[-/]|$)', str(value), re.I)), '')
    event = None
    if extra.get('entity_kind') == 'event':
        identity = str(extra.get('catalog_id') or extra.get('event_id') or '')
        event = event_lookup.get(identity) if event_lookup is not None else Event.objects.filter(pk=identity).first()
    if not route and not (event and event.is_olympic_session):
        return None
    # Prefer the actual event name; URL identity also protects incorrectly linked imports.
    if event and event.match_name and (event.is_olympic_session or
            re.search(r'summer games 2028', event.match_name, re.I)):
        return event.match_name
    label = route.strip('/').split('/')[-1].removesuffix('-tickets').replace('-', ' ').title()
    return re.sub(r'\b[a-z]{3}\d{1,3}\b', lambda match: match[0].upper(), label, flags=re.I)
