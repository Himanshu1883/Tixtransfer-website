"""Shared all-events catalogue rows for the public API and CMS editor."""
from api.models import Tournament
from cms.pages.catalogs.homepage import _upcoming_events, _tournament_to_section_item
from cms.pages.catalogs.entity_detail import _event_item


def catalog_rows(section):
    role = (section.extra or {}).get('template_key') or section.key
    if role == 'tournaments':
        from cms.catalog.event_counts import batch_tournament_event_counts
        from django.core.cache import cache
        from cms.public_cache import cache_version
        cache_key = f'cms:all-events:tournaments:v3:{cache_version()}'
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
        from cms.placeholder_text import public_catalog_title
        from itertools import islice
        candidates = Tournament.objects.order_by('-total_match', 'tournament_name').iterator(chunk_size=100)
        tournaments = list(islice((row for row in candidates if public_catalog_title(row.tournament_name)), 24))
        counts = batch_tournament_event_counts([row.pk for row in tournaments])
        rows = [_tournament_to_section_item(row, '', i, event_counts=counts) for i, row in enumerate(tournaments)]
        cache.set(cache_key, rows, 15)
        return rows
    if role == 'upcoming-events':
        return [_event_item(row, i) for i, row in enumerate(_upcoming_events()[:100])]
    return []


def populate_tournament_sections(payload, page):
    """Restore catalog cards on full responses, including the paginated first page."""
    from cms.catalog.curation import merge_catalog_with_cms_items
    for section in payload.get('sections', []):
        role = (section.get('extra') or {}).get('template_key') or section['key']
        if role == 'tournaments' and (section.get('extra') or {}).get('source') == 'catalog':
            model = page.sections.get(pk=section['id'])
            section['items'] = merge_catalog_with_cms_items(catalog_rows(model), model, include_hidden=False)
    return payload
