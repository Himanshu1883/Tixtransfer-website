'use client';

import { useState, useEffect, useRef } from 'react';
import { Music2, Shield, Trophy, MapPin, CalendarDays } from 'lucide-react';
import type { Fixture } from './data';
import { useCatalog } from './catalog-provider';

export function GuideImage({ src, path }: { src?: string; path: string }) {
  const [failed, setFailed] = useState('');
  const imageRef = useRef<HTMLImageElement>(null);
  useEffect(() => {if (src && imageRef.current?.complete && !imageRef.current.naturalWidth) setFailed(src);}, [src]);
  if (src && failed !== src) return <span className="guideArtwork"><img ref={imageRef} src={src} alt="" loading="lazy" onError={() => setFailed(src)} /></span>;
  const Icon = path.startsWith('competitions/') ? Trophy : path.startsWith('clubs/') ? Shield : path.startsWith('artists/') ? Music2 : /^(cities|venues)\//.test(path) ? MapPin : CalendarDays;
  return <span className="guideArtwork fallbackArtwork"><Icon size={24} aria-hidden="true" /></span>;
}

export function EventImage({ event }: { event: Fixture }) {
  const [failed, setFailed] = useState('');
  const [badgeFailed,setBadgeFailed] = useState(false);
  const {site} = useCatalog();
  const configured = site?.[(event.kind === 'music' ? 'music' : event.kind === 'football' ? 'football' : 'sport') + '_image'];
  const fallback = typeof configured === 'string' && configured ? configured : event.kind === 'music' && /oasis/i.test(event.title + event.artist)
    ? '/images/artists-oasis.webp'
    : '/images/optimized-stadium-3-640.webp';
  // Supplier team artwork is a badge, not a landscape event photograph.
  const photo = event.image && (event.imageOverride || !/\/teams\//i.test(event.image)) ? event.image : fallback;
  const src = failed === photo ? fallback : photo;
  const badge = !event.imageOverride && /\/teams\/[^/?]+\.(png|jpe?g|webp)(?:\?|$)/i.test(event.image) ? event.image : '';
  return <><img loading="lazy" alt="" className={badge ? 'eventBackdrop' : undefined} src={src} onError={() => setFailed(photo)} />{badge && !badgeFailed && <span className="eventBadge"><img src={badge} alt="" loading="lazy" onError={()=>setBadgeFailed(true)} /></span>}</>;
}
