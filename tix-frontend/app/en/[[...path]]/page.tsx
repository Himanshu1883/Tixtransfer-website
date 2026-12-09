import Link from "next/link";
import { notFound } from "next/navigation";
import {
  ArrowRight,
  ArrowUpRight,
  Search,
  CalendarDays,
  Ticket,
  Trophy,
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
import { getDiscoveryCatalog, getHomeCatalog } from "../../../lib/catalog";
import { CatalogProvider } from "../../catalog-provider";
import { GuideTiles } from "../../guide-tiles";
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
        <small className="catalogNote">
          {!available ? "Events are temporarily unavailable. Please try again shortly." : !events.length ? "New events are coming soon. Check back for upcoming dates." : "Explore upcoming events on TixTransfer."}
        </small>
        <section>
          <Head title="Top competitions" url="/en/competitions" />
          <div className="competitionGrid">
            {groups.competitions.filter(e => e.name.trim()).slice(0, 8).map(e => (
              <Link className="competitionCard" href={"/en/" + e.path} key={e.path}>
                <span className="competitionMark" aria-hidden="true">
                  {e.image ? <img src={e.image} alt="" loading="lazy" /> : <Trophy size={21} />}
                </span>
                <span className="competitionCopy">
                  {e.detail && <small>{e.detail}</small>}
                  <strong>{e.name}</strong>
                </span>
                <ArrowUpRight className="competitionArrow" size={17} aria-hidden="true" />
              </Link>
            ))}
          </div>
        </section>
        <EventRail
          title="Trending events"
          items={mixed(events).slice(0, 9)}
          url="/en/events"
        />
        <Recent />
        <section>
          <Head title="Top football clubs" url="/en/clubs" />
          <Tiles items={groups.clubs.slice(0, 8)} />
        </section>
        <section>
          <Head title="Top artists" url="/en/artists" />
          <Tiles items={groups.artists.slice(0, 8)} />
        </section>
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
        <section>
          <Head title="Top cities" url="/en/cities" />
          <Tiles items={groups.cities.slice(0, 8)} />
        </section>
        <section>
          <Head title="Popular venues" url="/en/venues" />
          <Tiles items={groups.venues.slice(0, 4)} />
        </section>
        <section>
          <Head title="Browse by category" />
          <Tiles
            items={[
              ...groups.sports,
              { name: "Concerts", path: "artists", detail: "Music" },
            ]}
          />
        </section>
        <section className="homeFaq">
          <h2>Frequently asked questions</h2>
          {[
            [
              "How do I find an event?",
              "Search for a team, artist or venue, or use the calendar to filter by city and date.",
            ],
            [
              "Where can I check current ticket availability?",
              "Open an event card to browse ticket options on TixTransfer.",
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
  Trophy,
                "Browse tickets",
                "Continue to TixTransfer for current ticket options.",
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
  const { path = [] } = await params;
  if (!path.length) return {};
  const { entries } = await getDiscoveryCatalog(new URLSearchParams({path: path.join('/')}).toString());
  return {
    title:
      entries.find((e) => e.path === path.join("/"))?.name ||
      sections[path[0]] ||
      "Event calendar",
  };
}
export default async function Page(props: Props) {
  const { path = [] } = await props.params;
  const search = await props.searchParams;
  const catalog = await (path.length ? getDiscoveryCatalog(new URLSearchParams({path: path.join('/'), q: search.q || '', category: search.category || ''}).toString()) : getHomeCatalog());
  return <CatalogProvider catalog={catalog}><PageContent {...props} catalog={catalog} /></CatalogProvider>;
}
async function PageContent({ params, searchParams, catalog }: Props & { catalog: Catalog }) {
  const { entries, events, groups } = catalog;
  const { path = [] } = await params;
  if (!path.length) return <Home catalog={catalog} />;
  if (!catalog.available) return <main className="wrap inner"><h1>Events temporarily unavailable</h1><p>Please try again shortly.</p><a href="/en/events">Try again</a></main>;
  const [kind] = path,
    entity = entries.find((e) => e.path === path.join("/"));
  if (
    path.length > 2 ||
    (!entity && (path.length > 1 || (!groups[kind] && kind !== "events")))
  )
    notFound();
  const title = entity?.name || sections[kind] || "Find events";
  const items = events;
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
          <GuideTiles />
        )}
      </main>
    </>
  );
}
