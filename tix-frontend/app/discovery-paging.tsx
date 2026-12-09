"use client";
import { useEffect, useRef, useState, useCallback } from 'react';
import type { Catalog } from './data';

export function useDiscoveryPages(initial: Catalog, query: string, city = '', from = '') {
  const meta = initial.discovery;
  const [catalog, setCatalog] = useState(initial);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(false);
  const sentinel = useRef<HTMLDivElement>(null);
  const busy = useRef(false);
  const generation = useRef(0);
  const abort = useRef<AbortController | null>(null);
  const key = new URLSearchParams({path: meta?.path || 'events', q: query,
    category: meta?.category || '', city, from}).toString();
  const load = useCallback(async (offset: number, append: boolean, current: number) => {
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;
    busy.current = true; setPending(true); setError(false);
    try {
      const response = await fetch('/api/discovery?' + key + '&offset=' + offset, {signal: controller.signal});
      if (!response.ok) throw new Error('Discovery unavailable');
      const next: Catalog = await response.json();
      if (!next.available || !next.discovery) throw new Error('Invalid discovery response');
      if (current !== generation.current) return;
      setCatalog(previous => append ? {...next,
        events: [...previous.events, ...next.events.filter(e => !previous.events.some(p => p.id === e.id))],
        entries: [...previous.entries, ...next.entries.filter(e => !previous.entries.some(p => p.path === e.path))],
      } : next);
    } catch (cause) {
      if (!controller.signal.aborted && current === generation.current) setError(true);
    } finally {
      if (current === generation.current) { busy.current = false; setPending(false); }
    }
  }, [key]);
  useEffect(() => {
    generation.current += 1;
    const current = generation.current;
    abort.current?.abort(); busy.current = true;
    setError(false);
    if (!meta || (query === meta.query && !city && !from)) {
      setCatalog(initial); busy.current = false; setPending(false);
      return;
    }
    setPending(true);
    const timer = setTimeout(() => void load(0, false, current), 250);
    return () => { clearTimeout(timer); abort.current?.abort(); };
  }, [initial, query, city, from, load, meta]);
  const more = useCallback(() => {
    if (!busy.current && !error && catalog.discovery?.nextOffset != null)
      void load(catalog.discovery.nextOffset, true, generation.current);
  }, [catalog.discovery?.nextOffset, error, load]);
  useEffect(() => {
    if (!sentinel.current || pending || error) return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) more();
    }, {rootMargin: '300px'});
    observer.observe(sentinel.current);
    return () => observer.disconnect();
  }, [more, pending, error]);
  useEffect(() => () => {generation.current += 1; abort.current?.abort();}, []);
  return {catalog, pending, error, sentinel, retry: () => void load(0, false, generation.current)};
}
