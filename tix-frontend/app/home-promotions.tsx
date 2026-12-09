"use client";
import { guideHref, publicHref, directoryKey } from "./urls";
import Link from "next/link";
import { EventImage } from "./catalog-image";
import { useState, useRef } from "react";
import {
  ChevronLeft,
  ChevronRight,
  ArrowRight,
  CalendarDays,
  MapPin,
} from "lucide-react";
import { Finder } from "./discovery";
import { hero, booking, date, sectionEvents, type Fixture, type HomeCard } from "./data";
import { useCatalog } from "./catalog-provider";
export function HomeHero() {
  const { groups, sections, site } = useCatalog();
  const selected: HomeCard | undefined = sections?.hero?.items?.[0] || (sections?.hero ? undefined : {ref:'text:0',title:'Find your next',body:'live event.'});
  if (sections?.hero?.visible === false || !selected) return null;
  return (
    <section
      className="hero spotlight centeredHero"
      style={{ backgroundImage: "var(--shade),url(" + (selected.image || hero) + ")" }}
      aria-label="Event search"
    >
      <div className="wrap stage">
        <p className="kicker">{typeof site?.hero_kicker === 'string' ? site.hero_kicker : 'Football · Concerts · Live events'}</p>
        <h1>{selected.title}<br /><em>{selected.body}</em></h1>
        <Finder />
        <div className="popular">
          <span>Popular</span>
          {groups.competitions.slice(0, 4).map(e => [e.name, guideHref(e)]).map(([n, p]) => (
            <Link href={p} key={p}>
              {n}
            </Link>
          ))}
        </div>
      </div>
    </section>
  );
}
export function EventRail({
  title,
  items,
  url,
  linkLabel = "View all",
}: {
  title: string;
  items: Fixture[];
  url: string;
  linkLabel?: string;
}) {
  const rail = useRef<HTMLDivElement>(null);
  function move(direction: number) {
    rail.current?.scrollBy({
      left: direction * (rail.current.clientWidth * 0.8),
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
    });
  }
  return (
    <section>
      <div className="head">
        <h2>{title}</h2>
        <div className="railTools">
          <Link href={publicHref(url)}>
            {linkLabel} <ArrowRight size={14} />
          </Link>
          <button aria-label={"Previous " + title} onClick={() => move(-1)}>
            <ChevronLeft size={16} />
          </button>
          <button aria-label={"Next " + title} onClick={() => move(1)}>
            <ChevronRight size={16} />
          </button>
        </div>
      </div>
      <div ref={rail} className="promoRail">
        {items.map((e) => (
          <a key={e.slug} href={booking(e)}>
            <div className="eventPhoto"><EventImage event={e} /><span className="eventCategory">{e.category ? e.category.replaceAll('-', ' ') : 'Live event'}</span></div>
            <div className="eventInfo">
              <time className="eventDate" dateTime={e.date}><CalendarDays size={14} aria-hidden="true"/>{date(e.date)}{e.time && " · "+e.time}</time>
              <h3>{e.title}</h3>
              <p><MapPin size={14} aria-hidden="true"/><span>{[e.venue, e.city].filter(Boolean).join(" · ") || "Venue to be confirmed"}</span></p>
            </div>
          </a>
        ))}
      </div>
    </section>
  );
}
export function Picks() {
  const catalog = useCatalog();
  const [tab, choose] = useState("Football");
  const events = sectionEvents(catalog, 'picks', catalog.events);
  const picks = events.filter((e) =>
    tab === "Concerts"
      ? e.artist
      : tab === "Other sports"
        ? e.kind === "sport"
        : e.kind === "football",
  );
  if (catalog.sections?.picks?.visible === false) return null;
  return (
    <section className="eventPicks">
      <div className="head">
        <h2>{catalog.sections?.picks?.heading ?? 'Event picks'}</h2>
        <Link href={publicHref(catalog.sections?.picks?.cta_href || '/en/events')}>{catalog.sections?.picks?.cta_label || 'Event calendar'} →</Link>
      </div>
      <div className="picktabs" role="group" aria-label="Event category">
        {["Football", "Concerts", "Other sports"].map((k) => (
          <button key={k} aria-pressed={tab === k} onClick={() => choose(k)}>
            {k}
          </button>
        ))}
      </div>
      <div className="pickgrid">
        {picks.slice(0, tab === "Concerts" ? 12 : 16).map((e) => (
          <Link key={e.id} href={booking(e)}>
            <div className="pickPhoto"><EventImage event={e}/><span className="pickCategory">{tab}</span></div>
            <div className="pickCardBody">
              <time className="pickCardDate" dateTime={e.date}><CalendarDays size={14} aria-hidden="true"/>{date(e.date)}{e.time && ' · '+e.time}</time>
              <strong>{e.title}</strong>
              <small><MapPin size={14} aria-hidden="true"/><span>{[e.venue,e.city].filter(Boolean).join(' · ') || 'Venue to be confirmed'}</span></small>
            </div>
          </Link>
        ))}
      </div>
      {!picks.length && <p className="picksEmpty" role="status">No {tab.toLowerCase()} picks yet. <Link href="/en/advance-search">Explore the event calendar →</Link></p>}
    </section>
  );
}
