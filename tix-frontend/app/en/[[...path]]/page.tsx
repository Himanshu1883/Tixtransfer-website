import { EventDetail } from "../../event-detail";
import { Fragment, type ReactNode } from "react";
import { guideHref, publicHref, directoryKey } from "../../urls";
import { GuideImage } from "../../catalog-image";
import Link from "next/link";
import { notFound, permanentRedirect } from "next/navigation";
import {
  ArrowRight,
  ArrowUpRight,
  Search,
  CalendarDays,
  Ticket,
} from "lucide-react";
import {
  sections,
  sectionEvents,
  sectionGuides,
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
import { getDiscoveryCatalog, getHomeCatalog, getPublicRoute, getEventCatalog } from "../../../lib/catalog";
import { CatalogProvider } from "../../catalog-provider";
import { GuideTiles } from "../../guide-tiles";
import type { Catalog } from "../../data";
type Props = {
  params: Promise<{ path?: string[] }>;
  searchParams: Promise<{ q?: string; category?: string }>;
};
function Head({ title, url, label = "View all" }: { title: string; url?: string; label?: string }) {
  return (
    <div className="head">
      <h2>{title}</h2>
      {url && (
        <Link href={publicHref(url)}>
          {label} <ArrowRight size={15} />
        </Link>
      )}
    </div>
  );
}
function Tiles({ items }: { items: Entry[] }) {
  return (
    <div className="tiles">
      {items.map((e) => (
        <Link href={guideHref(e)} key={e.path}>
          <GuideImage src={e.image} path={e.path} />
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
function PhotoGuides({ items, kind }: { items: Entry[]; kind: "cities" | "venues" | "categories" }) {
  const photos = kind === "categories"
    ? ["coverage-fans.jpg", "hero-crowd-tiers.jpg", "hero-stadium-wide.jpg"]
    : ["optimized-stadium-1-640.webp", "optimized-stadium-4-640.webp", "optimized-stadium-2-640.webp", "optimized-stadium-6-640.webp"];
  return <div className={"photoGuides " + kind}>
    {items.map((entry, index) => <Link href={"/en/" + entry.path} key={entry.path}>
      <span className="guidePhoto" style={{backgroundImage: `url("/images/${photos[index % photos.length]}")`}}>
        {entry.image && <GuideImage src={entry.image} path={entry.path} />}
      </span>
      <span className="photoCaption"><small>{entry.detail}</small><strong>{entry.name}</strong></span>
      <ArrowUpRight size={16} aria-hidden="true" />
    </Link>)}
  </div>;
}
function Home({ catalog }: { catalog: Catalog }) {
  const { events, groups, available } = catalog;
  const heading = (key: string, fallback: string) => catalog.sections?.[key]?.heading ?? fallback;
  const show = (key: string) => catalog.sections?.[key]?.visible !== false;
  const guides = (key: string, fallback: Entry[]) => sectionGuides(catalog, key, fallback);
  const fixtures = (key: string, fallback: Fixture[]) => sectionEvents(catalog, key, fallback);
  const mixed = (items: Fixture[]) => [...items.filter((e,i) => items.findIndex(x => x.competition === e.competition) === i), ...items.filter((e,i) => items.findIndex(x => x.competition === e.competition) !== i)];
  const faq = catalog.sections?.faq?.items || [
    {title: 'How do I find an event?', body: 'Search for a team, artist or venue, or use the calendar to filter by city and date.'},
    {title: 'Where can I check current ticket availability?', body: 'Open an event card to browse ticket options on TixTransfer.'},
    {title: 'Where are my recently viewed guides?', body: 'Guides you visit in this browser appear under Recently viewed on the homepage.'},
  ];
  const plan = catalog.sections?.plan?.items || [
    {title: 'Find a fixture', body: 'Search by team, artist or competition.'},
    {title: 'Choose your date', body: 'Explore dates and venues that fit your plans.'},
    {title: 'Browse tickets', body: 'Continue to TixTransfer for current ticket options.'},
  ];
  const why = catalog.sections?.why?.items || [{title: 'Explore venues ↗', body: '/en/venues'}, {title: 'Browse destinations ↗', body: '/en/cities'}];
  const blocks: {key: string; node: ReactNode; order: number}[] = [
    {key: 'competitions', order: catalog.sections?.['competitions']?.sort_order ?? 0, node: (show('competitions') && <section><Head label={catalog.sections?.['competitions']?.cta_label || 'View all'} title={heading('competitions','Top competitions')} url={catalog.sections?.['competitions']?.cta_href || '/en/competitions'} /><Tiles items={guides('competitions',groups.competitions.slice(0,8))} /></section>)},
    {key: 'trending', order: catalog.sections?.['trending']?.sort_order ?? 10, node: (show('trending') && <EventRail linkLabel={catalog.sections?.['trending']?.cta_label || 'View all'} title={heading('trending','Trending events')} items={fixtures('trending',mixed(events).slice(0,9))} url={catalog.sections?.['trending']?.cta_href || '/en/events'} />)},
    {key: 'recent', order: catalog.sections?.['recent']?.sort_order ?? 20, node: (<Recent />)},
    {key: 'clubs', order: catalog.sections?.['clubs']?.sort_order ?? 30, node: (show('clubs') && <section><Head label={catalog.sections?.['clubs']?.cta_label || 'View all'} title={heading('clubs','Top football clubs')} url={catalog.sections?.['clubs']?.cta_href || '/en/clubs'} /><Tiles items={guides('clubs',groups.clubs.slice(0,8))} /></section>)},
    {key: 'artists', order: catalog.sections?.['artists']?.sort_order ?? 40, node: (show('artists') && <section><Head label={catalog.sections?.['artists']?.cta_label || 'View all'} title={heading('artists','Top artists')} url={catalog.sections?.['artists']?.cta_href || '/en/artists'} /><Tiles items={guides('artists',groups.artists.slice(0,8))} /></section>)},
    {key: 'football', order: catalog.sections?.['football']?.sort_order ?? 50, node: (show('football') && <EventRail linkLabel={catalog.sections?.['football']?.cta_label || 'View all'} title={heading('football','Top football matches')} items={fixtures('football',events.filter(e => e.kind === 'football').slice(0,8))} url={catalog.sections?.['football']?.cta_href || '/en/sports/football'} />)},
    {key: 'concerts', order: catalog.sections?.['concerts']?.sort_order ?? 60, node: (show('concerts') && <EventRail linkLabel={catalog.sections?.['concerts']?.cta_label || 'View all'} title={heading('concerts','Artists on tour')} items={fixtures('concerts',mixed(events.filter(e => e.artist)))} url={catalog.sections?.['concerts']?.cta_href || '/en/events?category=concerts'} />)},
    {key: 'sports', order: catalog.sections?.['sports']?.sort_order ?? 70, node: (show('sports') && <EventRail linkLabel={catalog.sections?.['sports']?.cta_label || 'View all'} title={heading('sports','More live sports')} items={fixtures('sports',mixed(events.filter(e => e.kind === 'sport')))} url={catalog.sections?.['sports']?.cta_href || '/en/events?category=sports'} />)},
    {key: 'picks', order: catalog.sections?.['picks']?.sort_order ?? 80, node: (<Picks />)},
    {key: 'cities', order: catalog.sections?.['cities']?.sort_order ?? 90, node: (show('cities') && <section><Head label={catalog.sections?.['cities']?.cta_label || 'View all'} title={heading('cities','Top cities')} url={catalog.sections?.['cities']?.cta_href || '/en/cities'} /><PhotoGuides kind="cities" items={guides('cities',groups.cities.slice(0,8))} /></section>)},
    {key: 'venues', order: catalog.sections?.['venues']?.sort_order ?? 100, node: (show('venues') && <section><Head label={catalog.sections?.['venues']?.cta_label || 'View all'} title={heading('venues','Popular venues')} url={catalog.sections?.['venues']?.cta_href || '/en/venues'} /><PhotoGuides kind="venues" items={guides('venues',groups.venues.slice(0,4))} /></section>)},
    {key: 'categories', order: catalog.sections?.['categories']?.sort_order ?? 110, node: (show('categories') && <section><Head label={catalog.sections?.['categories']?.cta_label || 'View all'} title={heading('categories','Browse by category')} url={catalog.sections?.categories?.cta_href || undefined} /><PhotoGuides kind="categories" items={guides('categories',[...groups.sports,{name:'Concerts',path:'artists',detail:'Music'}])} /></section>)},
    {key: 'faq', order: catalog.sections?.['faq']?.sort_order ?? 120, node: (show('faq') && <section className="homeFaq"><h2>{heading('faq','Frequently asked questions')}</h2>{faq.map((card,index) => <details key={index}><summary>{card.title}</summary><p>{card.body}</p></details>)}</section>)},
    {key: 'why', order: catalog.sections?.['why']?.sort_order ?? 130, node: (show('why') && <section className="whyPanel"><div><h2>{heading('why','Why TixTransfer?')}</h2><p>{catalog.sections?.why?.body ?? 'Plan a matchday or concert trip around your club, your artist or your destination.'}</p></div><div className="whyLinks">{why.map((card,index) => <Link key={index} href={publicHref(card.body || '/en')}>{card.title}</Link>)}</div></section>)},
    {key: 'plan', order: catalog.sections?.['plan']?.sort_order ?? 140, node: (show('plan') && <section className="plan"><h2>{heading('plan','Plan your event')}</h2><div>{plan.map((card,index) => {const Icon=[Search,CalendarDays,Ticket][index % 3];return <article key={index}><Icon /><h3>{card.title}</h3><p>{card.body}</p></article>;})}</div></section>)}
  ];
  for (const [key,section] of Object.entries(catalog.sections || {})) {
    if (!key.startsWith('custom-') || !section.visible) continue;
    blocks.push({key,order:section.sort_order ?? 160,node:<section><Head title={section.heading} url={section.cta_href || undefined} label={section.cta_label || 'Read more'} />{section.body && <p>{section.body}</p>}<div className="pickgrid">{section.items.map(card => <article key={card.ref}>{card.image && <img src={card.image} alt="" loading="lazy" style={{width:'100%',maxHeight:220,objectFit:'cover',borderRadius:12}} />}<h3>{card.title}</h3><p>{card.body}</p></article>)}</div></section>});
  }
  return <><HomeHero /><main id="main-content" tabIndex={-1} className="wrap promoHome">
    <small className="catalogNote">{!available ? "Events are temporarily unavailable. Please try again shortly." : !events.length ? "New events are coming soon. Check back for upcoming dates." : typeof catalog.site?.catalog_note === 'string' ? catalog.site.catalog_note : "Explore upcoming events on TixTransfer."}</small>
    {blocks.sort((a,b) => a.order - b.order).map(block => <Fragment key={block.key}>{block.node}</Fragment>)}
  </main></>;
}
export async function generateMetadata({ params }: Props) {
  const {path=[]}=await params;
  if(!path.length)return {alternates:{canonical:'/en'}};
  const route=await getPublicRoute(path.join('/'));
  if(!route)return {};
  const catalog=route.kind==='event' ? await getEventCatalog(route.target) : await getDiscoveryCatalog(new URLSearchParams({path:route.target}).toString());
  return {title:route.kind==='event' ? catalog.events[0]?.title : catalog.entries.find(e=>e.path===route.target)?.name || sections[route.target] || 'Event calendar',alternates:{canonical:route.canonical}};
}
export default async function Page(props: Props) {
  const {path=[]}=await props.params;
  const search=await props.searchParams;
  if(!path.length){const catalog=await getHomeCatalog();return <CatalogProvider catalog={catalog}><Home catalog={catalog}/></CatalogProvider>;}
  const route=await getPublicRoute(path.join('/'));
  if(!route)notFound();
  if(route.canonical!=='/en/'+path.join('/')){
    const query=new URLSearchParams();
    for(const [key,value] of Object.entries(search))if(typeof value==='string')query.set(key,value);
    permanentRedirect(route.canonical+(query.size?'?'+query:''));
  }
  if(route.kind==='event')return <EventDetail id={route.target}/>;
  const catalog=await getDiscoveryCatalog(new URLSearchParams({path:route.target,q:search.q||'',category:search.category||''}).toString());
  return <CatalogProvider catalog={catalog}><PageContent {...props} params={Promise.resolve({path:route.target.split('/')})} catalog={catalog}/></CatalogProvider>;
}
async function PageContent({ params, searchParams, catalog }: Props & { catalog: Catalog }) {
  const { entries, events, groups } = catalog;
  const { path = [] } = await params;
  if (!path.length) return <Home catalog={catalog} />;
  if (!catalog.available) return <main id="main-content" tabIndex={-1} className="wrap inner"><h1>Events temporarily unavailable</h1><p>Please try again shortly.</p><a href="/en/advance-search">Try again</a></main>;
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
            <Link href={publicHref("/en/" + kind)}>{sections[kind] || "Events"}</Link>
          </nav>
          <h1>{title}</h1>
          {entity && <p>{entity.detail}</p>}
        </div>
      </div>
      <main id="main-content" tabIndex={-1} className="wrap inner">
        {entity ? (
          <>
            <Recent entry={entity} />
            <Schedule items={items} />
            <section>
              <Head
                title={"More " + sections[kind].toLowerCase()}
                url={publicHref("/en/" + kind)}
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
