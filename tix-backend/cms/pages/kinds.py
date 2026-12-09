"""CMS entity kinds for directory listings and detail pages."""

ENTITY_TEAM = 'team'
ENTITY_TOURNAMENT = 'tournament'
ENTITY_ARTIST = 'artist'
ENTITY_EVENT = 'event'
ENTITY_VENUE = 'venue'
ENTITY_CITY = 'city'
ENTITY_COUNTRY = 'country'
# A sports category page (/sports-tickets/<slug>), e.g. basketball-tickets.
ENTITY_SPORTS_CATEGORY = 'sports_category'

DIRECTORY_FOOTBALL_TEAMS = 'football-teams'
DIRECTORY_FOOTBALL_TOURNAMENTS = 'football-tournaments'
DIRECTORY_ARTISTS = 'artists'
DIRECTORY_VENUES = 'venues'
DIRECTORY_CITIES = 'cities'
DIRECTORY_COUNTRIES = 'countries'

DIRECTORY_ENTITY_KIND = {
    DIRECTORY_FOOTBALL_TEAMS: ENTITY_TEAM,
    DIRECTORY_FOOTBALL_TOURNAMENTS: ENTITY_TOURNAMENT,
    DIRECTORY_ARTISTS: ENTITY_ARTIST,
    DIRECTORY_VENUES: ENTITY_VENUE,
    DIRECTORY_CITIES: ENTITY_CITY,
    DIRECTORY_COUNTRIES: ENTITY_COUNTRY,
}
