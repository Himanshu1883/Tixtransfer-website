"""Browse-all-teams directory (/teams) — aliases, filters, and API meta."""

from __future__ import annotations

from collections import Counter
from typing import Any

from cms.pages.kinds import DIRECTORY_FOOTBALL_TEAMS, ENTITY_TEAM
from cms.slugs import storefront_slugify
from cms.pages.tournament_directory import TOURNAMENT_DIRECTORY_SLUG_ALIASES

# Storefront path is /teams; CMS page slug remains football-teams.
DIRECTORY_TEAMS_STOREFRONT_SLUG = 'teams'

DIRECTORY_SLUG_ALIASES: dict[str, str] = {
    DIRECTORY_TEAMS_STOREFRONT_SLUG: DIRECTORY_FOOTBALL_TEAMS,
    **TOURNAMENT_DIRECTORY_SLUG_ALIASES,
}


def resolve_directory_page_slug(slug: str) -> str:
    needle = (slug or '').strip()
    return DIRECTORY_SLUG_ALIASES.get(needle, needle)


def team_storefront_slug(team_name: str) -> str:
    base = (team_name or '').strip().replace(' Tickets', '')
    return storefront_slugify(base)[:80] or 'team'


def classify_team_type(team_name: str) -> str:
    name = (team_name or '').strip().lower()
    if name.startswith('national ') or name.endswith(' national'):
        return 'national'
    if name in ('england', 'france', 'germany', 'spain', 'italy', 'brazil', 'argentina'):
        return 'national'
    return 'club'


def apply_team_bucket_fields(bucket: dict[str, Any], event: dict[str, Any], *, side: str) -> None:
    country = (event.get('country_name') or '').strip()
    tournament = (event.get('tournament_name') or '').strip()
    city = (event.get('city_name') or '').strip()
    stadium = (event.get('stadium_name') or '').strip()
    if country:
        bucket.setdefault('_countries', Counter())[country] += 1
    if tournament:
        bucket.setdefault('_tournaments', Counter())[tournament] += 1
    venue = stadium or city
    if venue and not bucket.get('venue'):
        bucket['venue'] = venue


def finalize_team_bucket_row(bucket: dict[str, Any]) -> dict[str, Any]:
    countries: Counter = bucket.pop('_countries', Counter())
    tournaments: Counter = bucket.pop('_tournaments', Counter())
    country_name = countries.most_common(1)[0][0] if countries else ''
    tournament_name = tournaments.most_common(1)[0][0] if tournaments else ''
    name = bucket['name']
    team_slug = team_storefront_slug(name)
    return {
        **bucket,
        'country_name': country_name,
        'tournament_name': tournament_name,
        'team_type': classify_team_type(name),
        'storefront_slug': team_slug,
        'href_path': f'/teams/{team_slug}',
    }


def _team_directory_href(row: dict[str, Any]) -> str:
    from cms.pages.entity_storefront_href import resolve_team_storefront_href

    return resolve_team_storefront_href(
        team_id=str(row.get('key') or ''),
        team_name=str(row.get('name') or ''),
        slug=row.get('storefront_slug'),
    )


def entity_row_from_team_bucket(row: dict[str, Any], cms_slug: str | None, *, enrich: bool = True) -> dict[str, Any]:
    from cms.catalog.team_cards import apply_team_card_catalog_fields
    from cms.pages.entity_catalog import _entity_row

    entity = _entity_row(
        kind=ENTITY_TEAM,
        entity_id=row['key'],
        title=row['name'],
        slug=row.get('storefront_slug') or team_storefront_slug(row['name']),
        href=row.get('href_path') or _team_directory_href(row),
        image_url=row.get('image') or '',
        subtitle=_team_subtitle(row),
        event_count=row.get('count', 0),
        ticket_count=row.get('ticket_count', 0),
        cms_page_slug=cms_slug or row.get('slug'),
    )
    enriched = apply_team_card_catalog_fields(entity, team_id=row['key'], team_name=row['name']) if enrich else entity
    enriched['country_name'] = row.get('country_name') or ''
    enriched['tournament_name'] = row.get('tournament_name') or ''
    enriched['team_type'] = row.get('team_type') or 'club'
    enriched['venue_name'] = row.get('venue') or ''
    extra = dict(enriched.get('extra') or {})
    extra.update(
        {
            'country_name': enriched['country_name'],
            'tournament_name': enriched['tournament_name'],
            'team_type': enriched['team_type'],
            'venue_name': enriched['venue_name'],
        }
    )
    enriched['extra'] = extra
    return enriched


def _team_subtitle(row: dict[str, Any]) -> str:
    venue = (row.get('venue') or '').strip()
    country = (row.get('country_name') or '').strip()
    if venue and country:
        return f'{venue}, {country}'
    return venue or country or ''


def filter_team_entities(entities: list[dict[str, Any]], params: dict[str, str]) -> list[dict[str, Any]]:
    country = (params.get('country') or '').strip().lower()
    tournament = (params.get('tournament') or '').strip().lower()
    team_type = (params.get('team_type') or '').strip().lower()

    def _match(row: dict[str, Any]) -> bool:
        if country:
            row_country = str(row.get('country_name') or '').lower()
            if country not in row_country and row_country != country:
                return False
        if tournament:
            row_tournament = str(row.get('tournament_name') or '').lower()
            if tournament not in row_tournament and row_tournament != tournament:
                return False
        if team_type in ('club', 'clubs'):
            if (row.get('team_type') or 'club') != 'club':
                return False
        elif team_type == 'national':
            if (row.get('team_type') or '') != 'national':
                return False
        return True

    return [row for row in entities if _match(row)]


def attach_teams_directory_meta(payload: dict[str, Any]) -> dict[str, Any]:
    from cms.pages.entity_catalog import build_teams_index

    entities = payload.get('entities')
    if not isinstance(entities, list) or not entities:
        entities = build_teams_index()
    countries = sorted({str(row.get('country_name') or '').strip() for row in entities if row.get('country_name')})
    tournaments = sorted(
        {str(row.get('tournament_name') or '').strip() for row in entities if row.get('tournament_name')}
    )
    meta = dict(payload.get('meta') or {})
    meta['total_teams'] = len(entities)
    meta['filters'] = {
        'countries': countries,
        'tournaments': tournaments,
        'team_types': [
            {'value': 'all', 'label': 'All teams'},
            {'value': 'clubs', 'label': 'Clubs'},
            {'value': 'national', 'label': 'National'},
        ],
    }
    payload['meta'] = meta
    payload['storefront_path'] = f'/{DIRECTORY_TEAMS_STOREFRONT_SLUG}'
    if not payload.get('entities'):
        payload['entities'] = []
    return payload
