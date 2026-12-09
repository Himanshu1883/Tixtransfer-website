"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import {
  Search,
  ArrowRight,
  ArrowUpRight,
  MapPin,
  CalendarDays,
} from "lucide-react";
import { booking, date, Fixture, Entry } from "./data";
import { useCatalog } from "./catalog-provider";
export function Finder() {
  const { entries } = useCatalog();
  const [q, set] = useState(""),
    [show, open] = useState(false);
  const hits = q.trim()
    ? entries
        .filter((x) =>
          (x.name + " " + x.detail)
            .toLowerCase()
            .includes(q.trim().toLowerCase()),
        )
        .slice(0, 5)
    : [];
  return (
    <form
      action="/en/events"
      className="finder"
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) open(false);
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") open(false);
      }}
    >
      <Search size={21} />
      <input
        aria-label="Search events, teams and artists"
        name="q"
        autoComplete="off"
        placeholder="Search events, teams or artists"
        value={q}
        onFocus={() => open(true)}
        onChange={(e) => {
          set(e.target.value);
          open(true);
        }}
      />
      <button>
        Search <ArrowRight size={17} />
      </button>
      {show && hits.length > 0 && (
        <div className="suggest">
          {hits.map((e) => (
            <Link key={e.path} href={"/en/" + e.path}>
              {e.name}
              <small>{e.detail}</small>
            </Link>
          ))}
        </div>
      )}
    </form>
  );
}
export function Recent({ entry }: { entry?: Entry }) {
  const { entries } = useCatalog();
  const [items, set] = useState<Entry[]>([]);
  useEffect(() => {
    try {
      const ids: string[] = JSON.parse(
        localStorage.getItem("tix-recent") || "[]",
      );
      if (entry)
        localStorage.setItem(
          "tix-recent",
          JSON.stringify(
            [entry.path, ...ids.filter((x) => x !== entry.path)].slice(0, 6),
          ),
        );
      else
        set(
          ids
            .map((i) => entries.find((e) => e.path === i))
            .filter((x): x is Entry => !!x),
        );
    } catch {}
  }, [entry, entries]);
  if (entry || !items.length) return null;
  return (
    <section>
      <h2>Recently viewed</h2>
      <div className="chips">
        {items.map((e) => (
          <Link href={"/en/" + e.path} key={e.path}>
            {e.name} ↗
          </Link>
        ))}
      </div>
    </section>
  );
}
export function Schedule({
  items,
  query = "",
}: {
  items: Fixture[];
  query?: string;
}) {
  const [q, set] = useState(query),
    [city, choose] = useState(""),
    [from, start] = useState("");
  const rows = items
    .filter(
      (e) =>
        (
          e.title +
          " " +
          e.city +
          " " +
          e.venue +
          " " +
          e.competition.replaceAll("-", " ")
        )
          .toLowerCase()
          .includes(q.trim().toLowerCase()) &&
        (!city || e.city === city) &&
        (!from || e.date >= from),
    )
    .sort((a, b) => a.date.localeCompare(b.date));
  return (
    <section>
      <h2>Event calendar</h2>
      <div className="filters">
        <label>
          <Search size={17} />
          <input
            aria-label="Filter events"
            placeholder="Filter events"
            value={q}
            onChange={(e) => set(e.target.value)}
          />
        </label>
        <select
          aria-label="City"
          value={city}
          onChange={(e) => choose(e.target.value)}
        >
          <option value="">All cities</option>
          {[...new Set(items.map((e) => e.city))].sort().map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
        <label>
          <CalendarDays size={16} />
          <input
            aria-label="From date"
            type="date"
            value={from}
            onChange={(e) => start(e.target.value)}
          />
        </label>
      </div>
      {rows.map((e) => (
        <a className="row" key={e.slug} href={booking(e)}>
          <span className="date">
            {date(e.date)}
            <small>{e.time}</small>
          </span>
          <span>
            <strong>{e.title}</strong>
            <small>
              <MapPin size={13} /> {e.venue} · {e.city}
            </small>
          </span>
          <span className="more">
            Browse tickets <ArrowUpRight size={16} />
          </span>
        </a>
      ))}
      {!rows.length && <p>No dates match this selection.</p>}
      <small className="note">
        Event dates are provided by the organizer and may change.
      </small>
    </section>
  );
}
export function SearchResults({
  query,
  category,
}: {
  query: string;
  category?: string;
}) {
  const { entries, events } = useCatalog();
  const hits = query
    ? entries
        .filter((e) => e.name.toLowerCase().includes(query.toLowerCase()))
        .slice(0, 20)
    : [];
  return (
    <>
      {hits.length > 0 && (
        <div className="chips">
          {hits.map((e) => (
            <Link key={e.path} href={"/en/" + e.path}>
              {e.name} →
            </Link>
          ))}
        </div>
      )}
      <Schedule
        items={
          category === "concerts"
            ? events.filter((e) => e.artist)
            : category === "sports"
              ? events.filter((e) => !e.home && !e.artist)
              : events
        }
        query={query}
      />
    </>
  );
}
