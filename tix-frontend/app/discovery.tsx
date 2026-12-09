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
import { useDiscoveryPages } from "./discovery-paging";
import { useCatalog } from "./catalog-provider";
export function Finder() {
  const { entries, site } = useCatalog();
  return <SearchBox entries={entries} placeholder={typeof site?.search_placeholder === 'string' ? site.search_placeholder : undefined} />;
}
export function SearchBox({entries = [], placeholder = 'Search events, teams or artists', compact = false}: {entries?: Entry[]; placeholder?: string; compact?: boolean}) {
  const [q, set] = useState(""),
    [show, open] = useState(false);
  const [suggestions, setSuggestions] = useState<Entry[] | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    setSuggestions(null);
    if (!q.trim()) return;
    const timer = setTimeout(async () => {
      try {
        const response = await fetch('/api/discovery?' + new URLSearchParams({mode: 'suggest', q: q.trim()}), {signal: controller.signal});
        if (response.ok) setSuggestions((await response.json()).entries);
      } catch {}
    }, 200);
    return () => {clearTimeout(timer); controller.abort();};
  }, [q]);
  const hits = suggestions?.slice(0, 5) ?? (q.trim()
    ? entries
        .filter((x) =>
          (x.name + " " + x.detail)
            .toLowerCase()
            .includes(q.trim().toLowerCase()),
        )
        .slice(0, 5)
    : []);
  return (
    <form
      action="/en/events"
      className={"finder" + (compact ? " compactFinder" : "")}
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
        placeholder={placeholder}
        value={q}
        onFocus={() => open(true)}
        onChange={(e) => {
          set(e.target.value);
          open(true);
        }}
      />
      <button aria-label="Search events">
        {compact ? <Search size={18} /> : <>Search <ArrowRight size={17} /></>}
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
  const { entries, sections } = useCatalog();
  const [items, set] = useState<Entry[]>([]);
  useEffect(() => {
    const controller = new AbortController();
    try {
      const saved: unknown = JSON.parse(localStorage.getItem('tix-recent') || '[]');
      const ids: string[] = Array.isArray(saved) ? saved.filter((value): value is string => typeof value === 'string' && value.length <= 300).slice(0, 6) : [];
      if (entry) {
        localStorage.setItem('tix-recent', JSON.stringify([entry.path, ...ids.filter(x => x !== entry.path)].slice(0, 6)));
      } else if (ids.length) {
        set(ids.map(id => entries.find(e => e.path === id)).filter((e): e is Entry => !!e));
        fetch('/api/discovery?' + new URLSearchParams({mode: 'recent', paths: ids.join(',')}), {signal: controller.signal})
          .then(async response => {
            if (!response.ok) return;
            const data = await response.json();
            set(ids.map(id => (data.entries as Entry[]).find(e => e.path === id)).filter((e): e is Entry => !!e));
          }).catch(() => {});
      }
    } catch {}
    return () => controller.abort();
  }, [entry, entries]);
  if (entry || !items.length || sections?.recent?.visible === false) return null;
  return (
    <section>
      <h2>{sections?.recent?.heading ?? 'Recently viewed'}</h2>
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
  useEffect(() => {set(query); choose(''); start('');}, [query]);
  const initial = useCatalog();
  const {catalog, pending, error, sentinel, retry} = useDiscoveryPages(initial, q, city, from);
  const rows = initial.discovery ? catalog.events : items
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
    <section aria-busy={pending}>
      <div className="head"><h2>Event calendar</h2><span className="resultCount" aria-live="polite">{pending ? "Updating events…" : `${rows.length} events shown`}</span></div>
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
          {(initial.discovery?.cities || [...new Set(items.map((e) => e.city))].sort()).map((c) => (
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
      {(q || city || from) && <button className="clearFilters" onClick={() => {set('');choose('');start('');}}>Clear filters</button>}
      {pending && <p className="loadingState" role="status">Finding matching events…</p>}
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
            View event <ArrowUpRight size={16} />
          </span>
        </a>
      ))}
      <div ref={sentinel} aria-hidden="true" />
      {error && <div className="emptyState" role="status"><h3>We couldn’t load these events</h3><p>Your filters are saved. Try loading the results again.</p><button onClick={retry}>Try again</button></div>}
      {!rows.length && !pending && !error && <div className="emptyState"><CalendarDays size={28} aria-hidden="true"/><h3>No matching events yet</h3><p>Try another date or city, or browse the full event calendar.</p><button onClick={() => {set('');choose('');start('');}}>Clear filters</button><Link href="/en/events">Browse all events →</Link></div>}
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
