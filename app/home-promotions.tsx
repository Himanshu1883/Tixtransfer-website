"use client";
import Link from "next/link";
import { useState, useRef } from "react";
import {
  ArrowUpRight,
  ChevronLeft,
  ChevronRight,
  ArrowRight,
} from "lucide-react";
import { Finder } from "./discovery";
import { hero, events, booking, date, type Fixture } from "./data";
export function HomeHero() {
  const [slide, setSlide] = useState(0);
  return (
    <section
      className={"hero spotlight slide" + slide}
      style={{ backgroundImage: "var(--shade),url(" + hero + ")" }}
      aria-label="Event search"
    >
      <div className="wrap stage">
        {slide === 0 ? (
          <>
            <p className="kicker">Football · Concerts · Live events</p>
            <h1>
              Find your next
              <br />
              <em>live event.</em>
            </h1>
          </>
        ) : (
          <>
            <h1>
              From stadium to stage.
              <br />
              <em>Find your tickets.</em>
            </h1>
            <p className="intro">
              Search by team, artist or city to find a date that fits your
              plans.
            </p>
          </>
        )}
        <Finder />
        <div className="popular">
          <span>Popular</span>
          {[
            ["Premier League", "competitions/premier-league"],
            ["Champions League", "competitions/champions-league"],
            ["Formula 1", "competitions/formula-1"],
            ["Wimbledon", "competitions/wimbledon"],
            ["Oasis", "artists/oasis"],
          ].map(([n, p]) => (
            <Link href={"/en/" + p} key={p}>
              {n}
            </Link>
          ))}
        </div>
      </div>
      <div className="slides">
        {["Event discovery", "Ticket search"].map((name, i) => (
          <button
            key={name}
            aria-label={name}
            aria-pressed={i === slide}
            onClick={() => setSlide(i)}
          />
        ))}
      </div>
    </section>
  );
}
export function EventRail({
  title,
  items,
  url,
}: {
  title: string;
  items: Fixture[];
  url: string;
}) {
  const rail = useRef<HTMLDivElement>(null);
  function move(direction: number) {
    rail.current?.scrollBy({
      left: direction * (rail.current.clientWidth * 0.8),
      behavior: "smooth",
    });
  }
  return (
    <section>
      <div className="head">
        <h2>{title}</h2>
        <div className="railTools">
          <Link href={url}>
            View all <ArrowRight size={14} />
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
            <img loading="lazy" alt="" src={e.image} />
            <div>
              <time className="eventDate" dateTime={e.date}>{date(e.date)}{e.time && " | "+e.time}</time>
              <h3>{e.title}</h3>
              <p>{[e.venue, e.city].filter(Boolean).join(" · ")}</p>
              <span className="ticketAction">Browse tickets <ArrowUpRight size={14}/></span>
            </div>
          </a>
        ))}
      </div>
    </section>
  );
}
export function Picks() {
  const [tab, choose] = useState("Football");
  const picks = events.filter((e) =>
    tab === "Concerts"
      ? e.artist
      : tab === "Other sports"
        ? ["wimbledon", "formula-1", "six-nations"].includes(e.competition)
        : e.home,
  );
  return (
    <section>
      <div className="head">
        <h2>Event picks</h2>
        <Link href="/en/events">Event calendar →</Link>
      </div>
      <div className="picktabs">
        {["Football", "Concerts", "Other sports"].map((k) => (
          <button key={k} aria-pressed={tab === k} onClick={() => choose(k)}>
            {k}
          </button>
        ))}
      </div>
      <div className="pickgrid">
        {picks.slice(0, 4).map((e) => (
          <a key={e.slug} href={booking(e)}>
            <time className="eventDate" dateTime={e.date}>{date(e.date)}</time>
            <div>
              <strong>{e.title}</strong>
              <small>{e.venue}</small>
            </div>
            <ArrowUpRight size={18} />
          </a>
        ))}
      </div>
    </section>
  );
}
