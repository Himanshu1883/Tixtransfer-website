import 'server-only';
import { cache } from 'react';
import { backendFetch } from './backend';
import { emptyCatalog, slug, type Catalog, type Fixture } from '../app/data';

type Row = Record<string, unknown>;
const text = (r: Row, key: string) => r[key] == null ? '' : String(r[key]);
function image(r: Row, ...keys: string[]) {
  const value = keys.map(k => text(r, k)).find(Boolean);
  if (!value) return '';
  // Relative uploads are served by Django, not by Next's public directory.
  return new URL(value, process.env.BACKEND_PUBLIC_URL || process.env.BACKEND_URL).toString();
}

export function mapCatalog({events, tournaments, performers, venues, categories}: Record<string, Row[]>): Catalog {
    const result = emptyCatalog();
    const tournamentKeys = new Map(tournaments.map(t => [text(t, 'tournament_id'), text(t, 'slug') || slug(text(t, 'tournament_name'))]));
    const performerKeys = new Map(performers.map(p => [text(p, 'performer_id'), slug(text(p, 'name'))]));
    const artistIds = new Set(performers.filter(p => ['person', 'music_group'].includes(text(p, 'schema_type'))).map(p => text(p, 'performer_id')));
    result.events = events.map(e => {
      const a = text(e, 'team_id_a');
      const music = artistIds.has(a) || /concert|music/i.test(text(e, 'parent_category_name') + text(e, 'category_name'));
      return {
        id: text(e, 'event_id'), title: text(e, 'match_name'), slug: text(e, 'slug') || text(e, 'event_id'),
        competitionName: text(e, 'tournament_name'),
        competition: tournamentKeys.get(text(e, 'tournament_id')) || slug(text(e, 'tournament_name')),
        home: music ? '' : performerKeys.get(a) || slug(text(e, 'team_name_a')),
        away: music ? '' : performerKeys.get(text(e, 'team_id_b')) || slug(text(e, 'team_name_b')),
        artist: music ? performerKeys.get(a) || slug(text(e, 'team_name_a') || text(e, 'match_name')) : '',
        date: text(e, 'match_date').slice(0, 10), time: text(e, 'match_time').slice(0, 5),
        venue: text(e, 'stadium_name'), city: text(e, 'city_name'),
        image: image(e, 'bg_image', 'team_image_a') || '/images/optimized-stadium-3-1600.webp',
        category: slug(text(e, 'category_name') || text(e, 'parent_category_name')),
      } satisfies Fixture;
    });
    result.groups.competitions = tournaments.map(t => ({ name: text(t, 'tournament_name'), path: 'competitions/' + tournamentKeys.get(text(t, 'tournament_id')), detail: text(t, 'category_name'), image: image(t, 'bg_image', 'tournament_image') }));
    result.groups.clubs = performers.filter(p => text(p, 'schema_type') === 'sports_team').map(p => ({ name: text(p, 'name'), path: 'clubs/' + slug(text(p, 'name')), detail: 'Club', image: image(p, 'image', 'bg_image') }));
    result.groups.artists = performers.filter(p => artistIds.has(text(p, 'performer_id'))).map(p => ({ name: text(p, 'name'), path: 'artists/' + slug(text(p, 'name')), detail: 'Artist', image: image(p, 'image', 'bg_image') }));
    result.groups.venues = venues.map(v => ({ name: text(v, 'name'), path: 'venues/' + slug(text(v, 'name')), detail: text(v, 'city_name'), image: image(v, 'image', 'bg_image') }));
    result.groups.cities = [...new Set([...result.events.map(e => e.city), ...venues.map(v => text(v, 'city_name'))])].filter(Boolean).sort().map(city => ({ name: city, path: 'cities/' + slug(city), detail: 'City guide' }));
    result.groups.sports = categories.filter(c => !/concert|music/i.test(text(c, 'name'))).map(c => ({ name: text(c, 'name'), path: 'sports/' + slug(text(c, 'name')), detail: 'Category', image: image(c, 'bg_image') }));
    result.entries = Object.values(result.groups).flat();
    return result;
}

const getSnapshot = cache(async (path: string): Promise<Catalog> => {
  try {
    const response = await backendFetch(path, { signal: AbortSignal.timeout(3000) });
    if (!response.ok) throw new Error(`Storefront HTTP ${response.status}`);
    const { data } = await response.json();
    for (const key of ['events', 'tournaments', 'performers', 'venues', 'categories']) {
      if (!Array.isArray(data?.[key])) throw new Error('Invalid storefront snapshot');
    }
    return mapCatalog(data);
  } catch (error) {
    console.error('Storefront unavailable:', error instanceof Error ? error.message : 'unknown');
    return emptyCatalog(false);
  }
});
export const getLayoutCatalog = () => getSnapshot('public/layout/');
export const getHomeCatalog = () => getSnapshot('public/pages/home/');
export const getEventCatalog = cache(async (id: string): Promise<Catalog> => {
  try {
    const response = await backendFetch(`events/${encodeURIComponent(id)}/?view=ticket-header`);
    if (response.status === 404) return emptyCatalog();
    if (!response.ok) throw new Error(`Event HTTP ${response.status}`);
    const body = await response.json();
    return mapCatalog({events: [body.data ?? body], tournaments: [], performers: [], venues: [], categories: []});
  } catch {
    return emptyCatalog(false);
  }
});

export const getDiscoveryCatalog = cache(async (params: string): Promise<Catalog> => {
  try {
    const query = new URLSearchParams(params);
    const response = await backendFetch('app/discovery/?' + query, { signal: AbortSignal.timeout(5000) });
    if (response.status === 404) return emptyCatalog();
    if (!response.ok) throw new Error(`Discovery HTTP ${response.status}`);
    const body = await response.json();
    const catalog = mapCatalog(body.data);
    catalog.entries = body.entries.map((entry: {name: string; path: string; detail: string; image?: string}) => ({
      ...entry, image: entry.image ? new URL(entry.image, process.env.BACKEND_PUBLIC_URL || process.env.BACKEND_URL).toString() : '',
    }));
    catalog.groups = Object.fromEntries(Object.keys(catalog.groups).map(kind => [kind, catalog.entries.filter(e => e.path.startsWith(kind + '/'))]));
    catalog.discovery = {path: body.meta.path, query: query.get('q') || '', category: query.get('category') || '',
      nextOffset: body.meta.next_offset, cities: body.meta.cities};
    return catalog;
  } catch (error) {
    console.error('Discovery unavailable:', error instanceof Error ? error.message : 'unknown');
    return emptyCatalog(false);
  }
});
