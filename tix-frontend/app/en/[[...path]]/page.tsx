import Link from "next/link";
import { notFound } from "next/navigation";
import {
  ArrowRight,
  ArrowUpRight,
  Search,
  CalendarDays,
  Ticket,
} from "lucide-react";
import {
  sections,
  related,
  hero,
  Entry,
  booking,
  date,
  Fixture,
  live,
} from "../../data";
import { Finder, Recent, Schedule, SearchResults } from "../../discovery";
import { HomeHero, EventRail, Picks } from "../../home-promotions";
import { getCatalog } from "../../../lib/catalog";
import type { Catalog } from "../../data";
type Props = {
  params: Promise<{ path?: string[] }>;
  searchParams: Promise<{ q?: string; category?: string }>;
};
function Head({ title, url }: { title: string; url?: string }) {
  return (
    <div className="head">
      <h2>{title}</h2>
      {url && (
        <Link href={url}>
          View all <ArrowRight size={15} />
        </Link>
      )}
    </div>
  );
}
function Tiles({ items }: { items: Entry[] }) {
  return (
    <div className="tiles">
      {items.map((e) => (
        <Link href={"/en/" + e.path} key={e.path}>
          {e.image && <img alt="" src={e.image} loading="lazy" />}
          <div>
            <small>{e.detail}</small>
            <strong>{e.name}</strong>
          </div>
          <ArrowUpRight size={16} />
        </Link>
      ))}
    </div>
  );
}
function Home({ catalog }: { catalog: Catalog }) {
  const { events, groups, available } = catalog;
  const concerts = events.filter((e) => e.artist);
  const sports = events.filter((e) =>
    ["wimbledon", "formula-1", "six-nations"].includes(e.competition),
  );
  const mixed = (items: Fixture[]) => [
    ...items.filter(
      (e, i) => items.findIndex((x) => x.competition === e.competition) === i,
    ),
    ...items.filter(
      (e, i) => items.findIndex((x) => x.competition === e.competition) !== i,
    ),
  ];
  return (
    <>
      <HomeHero />
      <main className="wrap promoHome">
        {(!available || !events.length) && (
          <section className="emptyCatalog" aria-label="Catalog status">
            <CalendarDays aria-hidden="true" />
            <div>
              <h2>
                {available
                  ? "More moments are on their way"
                  : "We’ll be back shortly"}
              </h2>
              <p>
                {available
                  ? "New events are coming soon. Check back for upcoming dates."
                  : "We couldn’t load the events. Please try again in a moment."}
              </p>
            </div>
            <Link href="/en/events">
              Explore events <span aria-hidden="true">→</span>
            </Link>
          </section>
        )}
        {groups.competitions.length > 0 && (
          <section>
            <Head title="Top competitions" url="/en/competitions" />
            <Tiles items={groups.competitions.slice(0, 8)} />
          </section>
        )}
        <EventRail
          title="Trending events"
          items={mixed(events).slice(0, 9)}
          url="/en/events"
        />
        <Recent />
        {groups.clubs.length > 0 && (
          <section>
            <Head title="Top football clubs" url="/en/clubs" />
            <Tiles items={groups.clubs.slice(0, 8)} />
          </section>
        )}
        {groups.artists.length > 0 && (
          <section>
            <Head title="Top artists" url="/en/artists" />
            <Tiles items={groups.artists.slice(0, 8)} />
          </section>
        )}
        <EventRail
          title="Top football matches"
          items={events.filter((e) => e.home).slice(0, 8)}
          url="/en/sports/football"
        />
        <EventRail
          title="Artists on tour"
          items={mixed(concerts)}
          url="/en/events?category=concerts"
        />
        <EventRail
          title="More live sports"
          items={mixed(sports)}
          url="/en/events?category=sports"
        />
        <Picks />
        {groups.cities.length > 0 && (
          <section>
            <Head title="Top cities" url="/en/cities" />
            <Tiles items={groups.cities.slice(0, 8)} />
          </section>
        )}
        {groups.venues.length > 0 && (
          <section>
            <Head title="Popular venues" url="/en/venues" />
            <Tiles items={groups.venues.slice(0, 4)} />
          </section>
        )}
        {(groups.sports.length > 0 || groups.artists.length > 0) && (
          <section>
            <Head title="Browse by category" />
            <Tiles
              items={[
                ...groups.sports,
                ...(groups.artists.length
                  ? [{ name: "Concerts", path: "artists", detail: "Music" }]
                  : []),
              ]}
            />
          </section>
        )}
        <section className="homeFaq">
          <h2>Frequently asked questions</h2>
          {[
            [
              "How do I find an event?",
              "Search for a team, artist or venue, or use the calendar to filter by city and date.",
            ],
            [
              "How do I request tickets?",
              "Open an event and send your preferred quantity and seating details. Our team will help with the available options.",
            ],
            [
              "Where are my recently viewed guides?",
              "Guides you visit in this browser appear under Recently viewed on the homepage.",
            ],
          ].map(([q, a]) => (
            <details key={q}>
              <summary>{q}</summary>
              <p>{a}</p>
            </details>
          ))}
        </section>
        <section className="whyPanel">
          <div>
            <h2>Why TixTransfer?</h2>
            <p>
              Plan a matchday or concert trip around your club, your artist or
              your destination.
            </p>
          </div>
          <div className="whyLinks">
            <Link href="/en/venues">Explore venues ↗</Link>
            <Link href="/en/cities">Browse destinations ↗</Link>
          </div>
        </section>
        <section className="plan">
          <h2>Plan your event</h2>
          <div>
            {[
              [
                Search,
                "Find a fixture",
                "Search by team, artist or competition.",
              ],
              [
                CalendarDays,
                "Choose your date",
                "Explore dates and venues that fit your plans.",
              ],
              [
                Ticket,
                "Browse tickets",
                "Open an event and send us your ticket requirements.",
              ],
            ].map(([I, title, body]) => {
              const Icon = I as typeof Search;
              return (
                <article key={String(title)}>
                  <Icon />
                  <h3>{String(title)}</h3>
                  <p>{String(body)}</p>
                </article>
              );
            })}
          </div>
        </section>
      </main>
    </>
  );
}
export async function generateMetadata({ params }: Props) {
  const { entries } = await getCatalog();
  const { path = [] } = await params;
  if (!path.length) return {};
  return {
    title:
      entries.find((e) => e.path === path.join("/"))?.name ||
      sections[path[0]] ||
      "Event calendar",
  };
}
export default async function Page({ params, searchParams }: Props) {
  const catalog = await getCatalog();
  const { entries, events, groups } = catalog;
  const { path = [] } = await params;
  if (!path.length) return <Home catalog={catalog} />;
  if (!catalog.available)
    return (
      <main className="wrap inner">
        <h1>Events temporarily unavailable</h1>
        <p>Please try again shortly.</p>
        <a href="/en/events">Try again</a>
      </main>
    );
  const [kind] = path,
    entity = entries.find((e) => e.path === path.join("/"));
  if (
    path.length > 2 ||
    (!entity && (path.length > 1 || (!groups[kind] && kind !== "events")))
  )
    notFound();
  const title = entity?.name || sections[kind] || "Find events";
  const items = entity ? events.filter((e) => related(entity.path, e)) : events;
  return (
    <>
      <div className="banner">
        <div className="wrap">
          <nav>
            <Link href="/en">Home</Link> /{" "}
            <Link href={"/en/" + kind}>{sections[kind] || "Events"}</Link>
          </nav>
          <h1>{title}</h1>
          {entity && <p>{entity.detail}</p>}
        </div>
      </div>
      <main className="wrap inner">
        {entity ? (
          <>
            <Recent entry={entity} />
            <Schedule items={items} />
            <section>
              <Head
                title={"More " + sections[kind].toLowerCase()}
                url={"/en/" + kind}
              />
              <Tiles
                items={groups[kind]
                  .filter((e) => e.path !== entity.path)
                  .slice(0, 4)}
              />
            </section>
          </>
        ) : kind === "events" ? (
          <SearchResults
            query={(await searchParams).q || ""}
            category={(await searchParams).category}
          />
        ) : (
          <Tiles items={groups[kind]} />
        )}
      </main>
    </>
  );
}
