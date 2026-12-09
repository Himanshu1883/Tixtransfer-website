"""Homepage editorial choices use the existing CMS models, never catalog copies."""
from cms.models import SitePage, PageSection, SectionItem
from cms.ordering import next_sort_order
from .models import GuideEntry

PAGE_SLUG = 'tixtransfer-home'
SECTIONS = {
    'competitions': ('Top competitions', 'guides', 'competitions', 8),
    'trending': ('Trending events', 'events', '', 9),
    'recent': ('Recently viewed', 'personal', '', 6),
    'clubs': ('Top football clubs', 'guides', 'clubs', 8),
    'artists': ('Top artists', 'guides', 'artists', 8),
    'football': ('Top football matches', 'events', 'football', 8),
    'concerts': ('Artists on tour', 'events', 'music', 8),
    'sports': ('More live sports', 'events', 'sport', 8),
    'picks': ('Event picks', 'events', '', 12),
    'cities': ('Top cities', 'guides', 'cities', 8),
    'venues': ('Popular venues', 'guides', 'venues', 4),
    'categories': ('Browse by category', 'guides', 'sports', 12),
    'faq': ('Frequently asked questions', 'text', '', 12),
    'why': ('Why TixTransfer?', 'text', '', 6),
    'plan': ('Plan your event', 'text', '', 6),
    'hero': ('Find your next', 'text', '', 4),
    'header': ('Navigation', 'links', '', 12),
    'footer_explore': ('Explore', 'links', '', 12),
    'footer_support': ('Support', 'links', '', 12),
    'footer_legal': ('Legal', 'links', '', 12),
}
TEXT_DEFAULTS = {
 'faq': [
  ('How do I find an event?', 'Search for a team, artist or venue, or use the calendar to filter by city and date.'),
  ('Where can I check current ticket availability?', 'Open an event card to browse ticket options on TixTransfer.'),
  ('Where are my recently viewed guides?', 'Guides you visit in this browser appear under Recently viewed on the homepage.')],
 'why': [('Explore venues ↗', '/en/venues'), ('Browse destinations ↗', '/en/cities')],
 'plan': [('Find a fixture', 'Search by team, artist or competition.'), ('Choose your date', 'Explore dates and venues that fit your plans.'), ('Browse tickets', 'Continue to TixTransfer for current ticket options.')],
 'hero': [('Find your next', 'live event.'), ('From stadium to stage.', 'Find your tickets.')],
}
WHY_BODY = 'Plan a matchday or concert trip around your club, your artist or your destination.'


def competition_rank(name):
    names = ('champions league', 'premier league', 'serie a', 'la liga', 'bundesliga', 'ligue 1', 'europa league')
    value = name.casefold().removeprefix('uefa ')
    return (names.index(value) if value in names else len(names), name.casefold())


def section_specs():
    specs = dict(SECTIONS)
    for row in PageSection.objects.filter(page__slug=PAGE_SLUG, key__startswith='tt-custom-'):
        specs[row.key.removeprefix('tt-')] = (row.heading, 'text', '', 8)
    return specs


def ensure_section(key):
    SECTIONS = section_specs()
    title, kind, group, limit = SECTIONS[key]
    page, _ = SitePage.objects.get_or_create(slug=PAGE_SLUG, defaults={'title': 'Tixtransfer homepage', 'page_type': SitePage.TYPE_HOMEPAGE, 'is_published': True})
    section, _ = PageSection.objects.get_or_create(page=page, key='tt-' + key, defaults={
        'heading': title, 'sort_order': list(SECTIONS).index(key) * 10,
        'body': WHY_BODY if key == 'why' else '', 'extra': {'mode': 'automatic'}})
    return section


def event_kind(row):
    name = (row.get('category_name', '') + ' ' + row.get('parent_category_name', '')).casefold()
    if 'concert' in name or 'music' in name: return 'music'
    if 'football' in name or 'soccer' in name: return 'football'
    return 'sport' if 'sport' in name else 'other'


def guide_card(row):
    return {'ref': row.path, 'name': row.name, 'path': row.path, 'detail': row.detail, 'image': row.image}


def automatic_cards(key, events, specs=None):
    SECTIONS = specs if specs is not None else section_specs()
    title, kind, group, limit = SECTIONS[key]
    if kind == 'links':
        from .site_content import LINK_DEFAULTS
        return [{'ref': 'link:' + str(index), 'title': title, 'href': href} for index, (title, href) in enumerate(LINK_DEFAULTS[key])]
    if kind == 'guides':
        rows = list(GuideEntry.objects.filter(kind=group).order_by('name', 'pk'))
        if key == 'competitions': rows.sort(key=lambda row: competition_rank(row.name))
        if key == 'clubs':
            featured = ('real madrid', 'barcelona', 'liverpool', 'arsenal', 'manchester united', 'manchester city', 'bayern munich', 'juventus')
            rows.sort(key=lambda row: (featured.index(row.name.casefold()) if row.name.casefold() in featured else len(featured), row.name.casefold()))
        cards = [guide_card(row) for row in rows[:limit]]
        if key == 'categories': cards.append({'ref': 'directory:artists', 'name': 'Concerts', 'path': 'artists', 'detail': 'Music', 'image': ''})
        return cards[:limit]
    if kind == 'events':
        rows = [row for row in events if not group or event_kind(row) == group]
        if key == 'picks':
            rows = [row for category in ('football', 'music', 'sport') for row in rows if event_kind(row) == category][:limit]
            # Each tab receives its own records even when there are many football fixtures.
            rows = [row for category in ('football', 'music', 'sport') for row in [e for e in events if event_kind(e) == category][:4]]
        return [{'ref': str(row['event_id']), 'id': str(row['event_id']), 'title': row['match_name'], 'image': row.get('bg_image') or row.get('team_image_a', '')} for row in rows[:limit]]
    return [{'ref': 'text:' + str(index), 'title': title, 'body': body, 'image': ''}
        for index, (title, body) in enumerate(TEXT_DEFAULTS.get(key, []))]


def compose_home(data):
    SECTIONS = section_specs()
    from api.serializers import EventListSerializer
    from api.views.events import EventViewSet
    from cms.event_lifecycle import upcoming_events
    from .builders import project
    from .discovery import EVENT_FIELDS
    saved = {section.key.removeprefix('tt-'): section for section in PageSection.objects.filter(page__slug=PAGE_SLUG).prefetch_related('items')}
    manual_ids = {str(item.extra.get('ref', '')) for key, section in saved.items()
        if key in SECTIONS and SECTIONS[key][1] == 'events' and section.extra.get('mode') == 'manual'
        for item in section.items.all() if item.is_visible}
    existing = {str(row['event_id']) for row in data['events']}
    extra = project(EventListSerializer, upcoming_events(EventViewSet.queryset.all()).filter(pk__in=manual_ids - existing), EVENT_FIELDS)
    data['events'].extend(extra)
    by_id = {str(row['event_id']): row for row in data['events']}
    result = {}
    for key, (title, kind, group, limit) in SECTIONS.items():
        section = saved.get(key)
        mode = section.extra.get('mode', 'automatic') if section else 'automatic'
        cards = automatic_cards(key, data['events'], SECTIONS)
        if section and mode == 'manual':
            cards = []
            for item in section.items.all():
                if not item.is_visible: continue
                ref = str(item.extra.get('ref', ''))
                if kind == 'events':
                    row = by_id.get(ref)
                    if row is None: continue
                    cards.append({'ref': ref, 'id': ref, 'title': item.title or row['match_name'], 'image': item.image_url or row.get('bg_image', ''), 'image_override': bool(item.extra.get('image_override'))})
                elif kind == 'guides':
                    guide = GuideEntry.objects.filter(pk=ref).first()
                    if guide is None and ref != 'directory:artists': continue
                    card = guide_card(guide) if guide else {'ref': ref, 'name': 'Concerts', 'path': 'artists', 'detail': 'Music', 'image': ''}
                    card.update(name=item.title or card['name'], detail=item.subtitle or card['detail'], image=item.image_url or card['image'])
                    cards.append(card)
                else:
                    cards.append({'ref': ref, 'title': item.title, 'body': item.body, 'image': item.image_url, 'href': item.href})
        result[key] = {'heading': section.heading if section else title,
            'body': section.body if section else WHY_BODY if key == 'why' else '',
            'sort_order': section.sort_order if section else list(SECTIONS).index(key) * 10,
            'cta_label': section.cta_label if section else '', 'cta_href': section.cta_href if section else '',
            'visible': section.is_visible if section else True, 'mode': mode, 'kind': kind, 'items': cards[:limit]}
    data['sections'] = result
    from .site_content import site_content
    data['site'] = site_content()
    return data


def materialize(section, key, cards):
    if section.extra.get('mode') == 'manual': return
    section.items.all().delete()
    for index, card in enumerate(cards):
        SectionItem.objects.create(section=section, title=card.get('name') or card.get('title') or '',
            subtitle=card.get('detail', ''), body=card.get('body', ''), image_url=card.get('image', ''),
            sort_order=index * 10, href=card.get('href',''), extra={'ref': card['ref'], 'image_override': card.get('image_override',False)})
    section.extra = {**section.extra, 'mode': 'manual'}
    section.save(update_fields=['extra', 'updated_at'])
