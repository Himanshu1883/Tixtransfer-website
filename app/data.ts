import catalog from "../catalog.json";
export const { events, competitions, artists, teams, venues, hero } = catalog;
export const slug = (s: string) =>
  s
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
export type Entry = {
  name: string;
  path: string;
  detail: string;
  image?: string;
};
export const sections: Record<string, string> = {
  competitions: "Competitions",
  clubs: "Football clubs",
  artists: "Artists",
  sports: "Sports",
  cities: "Cities",
  venues: "Venues",
};
export const groups: Record<string, Entry[]> = {
  competitions: competitions.map((c) => ({
    name: c.name,
    path: "competitions/" + c.slug,
    detail: c.category,
    image: c.image,
  })),
  clubs: teams.map((t) => ({
    name: t.name,
    path: "clubs/" + t.slug,
    detail: t.city,
  })),
  artists: artists.map((a) => ({
    name: a.name,
    path: "artists/" + a.slug,
    detail: "Artist",
    image: a.image,
  })),
  cities: Array.from(
    new Set([...events, ...teams, ...venues].map((x) => x.city)),
  )
    .sort()
    .map((city) => ({
      name: city,
      path: "cities/" + slug(city),
      detail: "City guide",
    })),
  venues: venues.map((v) => ({
    name: v.name,
    path: "venues/" + v.slug,
    detail: v.city,
    image: v.image,
  })),
  sports: ["Football", "Motorsport", "Rugby", "Tennis"].map((name) => ({
    name,
    path: "sports/" + slug(name),
    detail: "Sport",
  })),
};
export const entries = Object.values(groups).flat();
export type Fixture = (typeof events)[number];
export function related(path: string, e: Fixture) {
  let [kind, k] = path.split("/");
  switch (kind) {
    case "competitions":
      return e.competition === k;
    case "clubs":
      return e.home === k || e.away === k;
    case "artists":
      return e.artist === k;
    case "cities":
      return slug(e.city) === k;
    case "venues":
      return e.venue === venues.find((v) => v.slug === k)?.name;
    case "sports":
      return competitions.find((c) => c.slug === e.competition)?.category === k;
    default:
      return true;
  }
}
export const live = "https://www.tixtransfer.com/en";
const destinations: Record<string, string> = {
  laliga: "la-liga",
  "formula-1": "f1",
  "six-nations": "six-nations",
};
export function booking(e: Fixture) {
  if (e.artist && !["oasis", "celine-dion"].includes(e.artist))
    return live + "/concert-tickets";
  return (
    live + "/" + (destinations[e.competition] || e.competition) + "-tickets"
  );
}
export function date(iso: string) {
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(iso + "T12:00:00Z"));
}
