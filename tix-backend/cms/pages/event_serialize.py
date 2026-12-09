from __future__ import annotations

from api.models import Event
from api.serializers import EventDetailSerializer
from cms.pages.event_slug import event_page_slug, event_public_href


def serialize_event_for_cms(event: Event, *, locale: str = 'en', slug: str | None = None) -> dict:
    """Full catalog event record for CMS event detail responses."""
    page_slug = slug or event_page_slug(event)
    serializer = EventDetailSerializer(event, context={'locale': locale, 'request': None})
    payload = dict(serializer.data)
    payload['slug'] = page_slug
    payload['href'] = event_public_href(event, page_slug)
    if event.venue_id:
        payload['venue'] = {
            'venue_id': event.venue_id,
            'name': event.stadium_name or (event.venue.name if event.venue else ''),
            'image': event.stadium_image or (event.venue.image if event.venue else ''),
            'city_name': event.city_name or (event.venue.city_name if event.venue else ''),
            'country_name': event.country_name or (event.venue.country_name if event.venue else ''),
        }
    if event.tournament_id:
        payload['tournament'] = {
            'tournament_id': event.tournament.tournament_id,
            'name': event.tournament_name or event.tournament.tournament_name,
            'image': event.tournament.tournament_image if event.tournament else '',
        }
    from api.event_performers import event_side_display

    performers = []
    for side in ('a', 'b'):
        row = event_side_display(event, side)
        if row.name or row.performer_id or row.image:
            performers.append(
                {
                    'performer_id': row.performer_id,
                    'name': row.name,
                    'image': row.image,
                    'side': side,
                }
            )
    if performers:
        payload['performers'] = performers
    from cms.catalog.event_cards import event_seat_categories

    payload['seat_categories'] = event_seat_categories(event)
    # SEO task 17: the frontend builds titles from these instead of typed dates in SEO fields.
    payload.update(event_season_fields(event))
    from cms.event_seo import event_seo_facts
    payload.update(event_seo_facts(event, locale=locale))
    return payload


def football_season(day) -> str:
    start = day.year if day.month >= 7 else day.year - 1
    return f'{start}/{str(start + 1)[-2:]}'


def event_season_fields(event: Event) -> dict:
    """{'event_date': 'YYYY-MM-DD', 'season': '2026/27', 'season_short': '26/27', 'event_year': 2026}.

    Football seasons run August to May, so a match from July onwards belongs to the season that
    starts that year. Empty values when the event has no date."""
    value = getattr(event, 'match_date', None)
    day = value.date() if hasattr(value, 'date') and callable(value.date) else value
    if not day or not hasattr(day, 'year'):
        return {'event_date': '', 'season': '', 'season_short': '', 'event_year': None}
    start = day.year if day.month >= 7 else day.year - 1
    return {
        'event_date': day.isoformat(),
        'season': football_season(day),
        'season_short': f'{str(start)[-2:]}/{str(start + 1)[-2:]}',
        'event_year': day.year,
    }
