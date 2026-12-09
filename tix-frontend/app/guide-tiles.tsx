"use client";
import { guideHref, publicHref, directoryKey } from "./urls";
import Link from 'next/link';
import { GuideImage } from './catalog-image';
import { ArrowUpRight } from 'lucide-react';
import { useCatalog } from './catalog-provider';
import { useDiscoveryPages } from './discovery-paging';

export function GuideTiles() {
  const initial = useCatalog();
  const {catalog, pending, error, sentinel, retry} = useDiscoveryPages(initial, initial.discovery?.query || '');
  return <><div className="tiles" aria-busy={pending}>
    {catalog.entries.map(e => <Link href={guideHref(e)} key={e.path}>
      <GuideImage src={e.image} path={e.path} />
      <div><small>{e.detail}</small><strong>{e.name}</strong></div><ArrowUpRight size={16} />
    </Link>)}
  </div>
  {!catalog.entries.length && !pending && !error && <div className="emptyState"><h2>More guides are on their way</h2><p>Browse the event calendar to find what’s happening next.</p><Link href="/en/advance-search">Explore events →</Link></div>}
  {pending && <p className="loadingState" role="status">Loading more guides…</p>}
  <div ref={sentinel} aria-hidden="true" />
  {error && <p role="status">Couldn’t load more results. <button onClick={retry}>Try again</button></p>}
  </>;
}
