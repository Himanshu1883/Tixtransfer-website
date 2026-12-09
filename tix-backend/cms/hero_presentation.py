"""CMS-owned hero copy and facts, evaluated against the complete catalogue scope."""
from datetime import date
from django.db.models import Count
from django.utils.formats import date_format
from django.utils.translation import override
from cms.dynamic_pricing import _scope_events
from cms.event_lifecycle import upcoming_events
from cms.pages.catalogs.tournament_banner import _next_match, banner_trust_badges


def attach_hero_presentation(page, payload, locale='en'):
    hero = next((s for s in payload.get('sections', []) if s.get('key') == 'hero'), None)
    if not hero:
        return payload
    extra = hero.setdefault('extra', {})
    banner = extra.get('banner') or {}
    ar = locale == 'ar'
    labels = dict(zip(
        ('upcoming_events', 'next_event', 'venues', 'cities', 'capacity', 'home_club', 'tickets_from', 'season'),
        ('الفعاليات القادمة', 'الفعالية القادمة', 'الملاعب', 'المدن', 'السعة', 'الفريق المضيف', 'التذاكر تبدأ من', 'الموسم') if ar else
        ('Upcoming events', 'Next event', 'Venues', 'Cities', 'Capacity', 'Home club', 'Tickets from', 'Season')))
    facts = {}
    def add(source, value, note=''):
        if value is not None and str(value).strip():
            facts[source] = {'label': labels[source], 'value': str(value), 'note': str(note or '')}
    from cms.catalog.event_filters import apply_catalog_extra_to_event_qs
    fixture_section = next((s for s in payload.get('sections', []) if s.get('key') in ('upcoming-fixtures', 'popular-events')), {})
    is_place_directory = getattr(page, 'page_type', '') == 'directory' and page.slug in ('venues', 'cities', 'countries')
    if is_place_directory:
        from api.models import Event
        scope = Event.objects.all()
    else:
        scope = _scope_events(page)
    qs = upcoming_events(apply_catalog_extra_to_event_qs(scope, page.extra, fixture_section.get('extra')))
    counts = qs.aggregate(total=Count('pk', distinct=True))
    add('upcoming_events', counts['total'])
    # Ignore empty location names rather than reporting an unknown location as a venue.
    add('venues', qs.exclude(stadium_name='').exclude(stadium_name__isnull=True).values('stadium_name').distinct().count())
    add('cities', qs.exclude(city_name='').exclude(city_name__isnull=True).values('city_name').distinct().count())
    if is_place_directory and page.slug == 'venues':
        from cms.pages.directory import directory_entities
        venues = directory_entities(page)
        add('venues', len(venues))
        add('cities', len({str(row.get('city_name') or '').strip().casefold() for row in venues} - {''}))
    next_event = banner.get('next_match') or _next_match(qs)
    if next_event:
        with override(locale):
            next_date = date_format(date.fromisoformat(next_event['date']), 'j M Y')
        add('next_event', next_date, next_event.get('title'))
    price = banner.get('from_price') or {}
    add('tickets_from', price.get('label'), price.get('title'))
    season = banner.get('season') or {}
    add('season', season.get('years') or banner.get('season_label'), season.get('note'))
    for section in payload.get('sections', []):
        for block in (section.get('extra') or {}).get('blocks') or []:
            if not isinstance(block, dict) or block.get('type') != 'table':
                continue
            for row in block.get('rows') or []:
                if not isinstance(row, list) or len(row) < 2:
                    continue
                key = str(row[0]).strip().lower()
                if key in ('capacity', 'السعة'):
                    add('capacity', row[1])
                elif key in ('home club', 'home team', 'الفريق المضيف'):
                    add('home_club', row[1])
    defaults = ['upcoming_events', 'next_event', 'venues', 'cities']
    if banner:
        defaults = ['next_event', 'tickets_from', 'upcoming_events', 'season']
    elif (page.extra or {}).get('entity_kind') == 'venue':
        defaults = ['capacity' if 'capacity' in facts else 'venues', 'home_club' if 'home_club' in facts else 'cities', 'upcoming_events', 'next_event']
    config = extra.get('info_cards')
    if not isinstance(config, list):
        config = [{'source': source} for source in defaults]
    stats = []
    for card in config:
        if isinstance(card, dict) and card.get('source') in facts:
            fact = dict(facts[card['source']])
            if isinstance(card.get('label'), str) and card['label'].strip():
                fact['label'] = card['label'].strip()
            stats.append(fact)
    from cms.storefront_design import page_design, public_design
    extra['presentation'] = {
        'design': {**page_design(page), **public_design(extra.get('storefront_design'))},
        'badges': banner_trust_badges(extra, locale),
        'stats': [] if banner.get('show_stats') is False else stats,
    }
    if (page.extra or {}).get('entity_kind') == 'tournament':
        from api.models import Tournament
        identity = (page.extra or {}).get('catalog_id') or (page.extra or {}).get('entity_id')
        accent = Tournament.objects.filter(pk=identity).values_list('accent_color', flat=True).first() if identity else None
        if accent:
            extra['accent_color'] = accent
    return payload
