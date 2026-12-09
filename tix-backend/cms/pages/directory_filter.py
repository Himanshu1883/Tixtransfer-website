"""Filter directory CMS payloads by ?q= or ?search= (teams, tournaments, artists)."""

from __future__ import annotations

from typing import Any


def directory_list_query(request) -> str:
    return (request.query_params.get('q') or request.query_params.get('search') or '').strip()


def _field_matches(query: str, value: str) -> bool:
    text = (value or '').strip().lower()
    if not text:
        return False
    q = query.lower()
    if q in text:
        return True
    if q.replace('-', ' ') in text:
        return True
    if q.replace(' ', '-') in text.replace(' ', '-'):
        return True
    return False


def entity_matches_query(row: dict[str, Any], query: str) -> bool:
    if not query:
        return True
    for key in ('title', 'slug', 'id', 'subtitle', 'body', 'cms_page_slug'):
        if _field_matches(query, str(row.get(key) or '')):
            return True
    return False


def directory_filter_params(request) -> dict[str, str]:
    return {
        key: (request.query_params.get(key) or '').strip()
        for key in ('country', 'tournament', 'team_type', 'category', 'competition', 'sort')
        if (request.query_params.get(key) or '').strip()
    }


def apply_directory_entity_filters(payload: dict[str, Any], request) -> dict[str, Any]:
    """Query filters for teams and tournaments browse directories."""
    from cms.pages.kinds import DIRECTORY_FOOTBALL_TEAMS, DIRECTORY_FOOTBALL_TOURNAMENTS
    from cms.pages.teams_directory import filter_team_entities
    from cms.pages.tournament_directory import filter_tournament_entities

    slug = str(payload.get('slug') or '')
    if slug == DIRECTORY_FOOTBALL_TOURNAMENTS:
        params = directory_filter_params(request)
        params['q'] = (request.query_params.get('q') or request.query_params.get('search') or '').strip()
        if not any(params.get(k) for k in ('country', 'category', 'competition', 'q', 'search')):
            return payload
        entities = payload.get('entities')
        if isinstance(entities, list):
            filtered = filter_tournament_entities(entities, params)
            if (params.get('sort') or '').lower() in ('name', 'name_asc', 'a-z'):
                filtered = sorted(filtered, key=lambda row: (row.get('title') or '').lower())
            payload['entities'] = filtered
            payload.setdefault('meta', {})
            if isinstance(payload['meta'], dict):
                payload['meta']['active_filters'] = params
                payload['meta']['total_tournaments'] = len(filtered)
        sections = payload.get('sections')
        if isinstance(sections, list):
            entity_ids = {str(row.get('id')) for row in payload.get('entities') or []}
            for section in sections:
                if section.get('key') != 'entity-grid':
                    continue
                items = section.get('items')
                if not isinstance(items, list):
                    continue
                section['items'] = [item for item in items if str(item.get('id')) in entity_ids]
        return payload

    if slug != DIRECTORY_FOOTBALL_TEAMS:
        return payload
    params = directory_filter_params(request)
    if not any(params.get(k) for k in ('country', 'tournament', 'team_type')):
        return payload

    entities = payload.get('entities')
    if isinstance(entities, list):
        filtered = filter_team_entities(entities, params)
        if (params.get('sort') or '').lower() in ('name', 'name_asc', 'a-z'):
            filtered = sorted(filtered, key=lambda row: (row.get('title') or '').lower())
        payload['entities'] = filtered
        payload.setdefault('meta', {})
        if isinstance(payload['meta'], dict):
            payload['meta']['active_filters'] = params
            payload['meta']['total_teams'] = len(filtered)

    sections = payload.get('sections')
    if isinstance(sections, list):
        entity_ids = {str(row.get('id')) for row in payload.get('entities') or []}
        for section in sections:
            if section.get('key') != 'entity-grid':
                continue
            items = section.get('items')
            if not isinstance(items, list):
                continue
            section['items'] = [item for item in items if str(item.get('id')) in entity_ids]
    return payload


def filter_directory_payload(payload: dict[str, Any], query: str) -> dict[str, Any]:
    """Narrow entities + entity-grid items; add meta.search when query is set."""
    if not query:
        return payload

    entities = payload.get('entities')
    if isinstance(entities, list):
        filtered = [row for row in entities if entity_matches_query(row, query)]
        payload['entities'] = filtered
        payload.setdefault('meta', {})
        if isinstance(payload['meta'], dict):
            payload['meta']['search'] = {
                'query': query,
                'total': len(filtered),
            }
            if len(filtered) == 1:
                row = filtered[0]
                payload['meta']['search']['match'] = {
                    'id': row.get('id'),
                    'slug': row.get('slug') or row.get('cms_page_slug'),
                    'cms_page_slug': row.get('cms_page_slug'),
                    'api_href': row.get('api_href'),
                    'title': row.get('title'),
                }

    sections = payload.get('sections')
    if isinstance(sections, list):
        for section in sections:
            if section.get('key') != 'entity-grid':
                continue
            items = section.get('items')
            if not isinstance(items, list):
                continue
            section['items'] = [
                item
                for item in items
                if entity_matches_query(
                    {
                        'title': item.get('title'),
                        'slug': item.get('slug'),
                        'id': item.get('id'),
                        'subtitle': item.get('subtitle'),
                        'body': item.get('body'),
                        'cms_page_slug': (item.get('extra') or {}).get('cms_page_slug'),
                    },
                    query,
                )
            ]
    return payload
