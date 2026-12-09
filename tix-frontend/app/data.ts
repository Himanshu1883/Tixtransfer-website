export const slug = (s: string) => s.toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
export type Entry = { href?: string; name: string; path: string; detail: string; image?: string };
export type Fixture = { id: string; title: string; slug: string; competition: string; home: string; away: string; artist: string; date: string; time: string; venue: string; city: string; image: string; category: string; imageOverride?: boolean; kind?: 'football' | 'music' | 'sport' | 'other' };
export type HomeCard = {ref: string; image_override?: boolean; href?: string; id?: string; title?: string; body?: string; image?: string; name?: string; path?: string; detail?: string};
export type HomeSection = {sort_order?: number; cta_label?: string; cta_href?: string; heading: string; body: string; visible: boolean; mode: string; kind: string; items: HomeCard[]};
export function sectionEvents(catalog: Catalog, key: string, fallback: Fixture[]): Fixture[] {
  const section = catalog.sections?.[key];
  if (!section) return fallback;
  return section.items.flatMap(card => {
    const event = catalog.events.find(e => e.id === card.id);
    return event ? [{...event, title: card.title || event.title, image: card.image || event.image, imageOverride: card.image_override}] : [];
  });
}
export function sectionGuides(catalog: Catalog, key: string, fallback: Entry[]): Entry[] {
  const section = catalog.sections?.[key];
  return section ? section.items.filter(card => card.path && card.name).map(card => ({name: card.name!, path: card.path!, detail: card.detail || '', image: card.image, href: card.href})) : fallback;
}
export type StorefrontSite = { [key: string]: string | Record<string, StorefrontMenu>; menus: Record<string, StorefrontMenu> };
export type StorefrontMenu = {heading: string; visible: boolean; items: {title: string; href: string}[]};
export type Catalog = {site?: StorefrontSite;  events: Fixture[]; groups: Record<string, Entry[]>; entries: Entry[]; available: boolean; sections?: Record<string, HomeSection>; discovery?: { path: string; query: string; category: string; nextOffset: number | null; cities: string[] } };
export const sections: Record<string, string> = { competitions: 'Competitions', clubs: 'Football clubs', artists: 'Artists', sports: 'Sports', cities: 'Cities', venues: 'Venues' };
export const hero = '/images/optimized-stadium-3-1600.webp';
export const live = 'https://www.tixtransfer.com/en';
export function emptyCatalog(available = true): Catalog {
  return { events: [], groups: Object.fromEntries(Object.keys(sections).map(k => [k, []])), entries: [], available };
}
export function related(path: string, e: Fixture) {
  const [kind, k] = path.split('/');
  switch (kind) {
    case 'competitions': return e.competition === k;
    case 'clubs': return e.home === k || e.away === k;
    case 'artists': return e.artist === k;
    case 'cities': return slug(e.city) === k;
    case 'venues': return slug(e.venue) === k;
    case 'sports': return e.category === k;
    default: return true;
  }
}
export function booking(e: Fixture) { return '/en/' + (e.slug || 'events/' + encodeURIComponent(e.id)); }
export function date(iso: string) {
  if (!iso) return 'Date to be confirmed';
  const value = new Date(iso + 'T12:00:00Z');
  if (Number.isNaN(value.getTime())) return 'Date to be confirmed';
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }).format(value);
}
