"use client";
import Link from 'next/link';
import { ArrowUpRight } from 'lucide-react';
import { useCatalog } from './catalog-provider';
import { useDiscoveryPages } from './discovery-paging';

export function GuideTiles() {
  const initial = useCatalog();
  const {catalog, pending, error, sentinel, retry} = useDiscoveryPages(initial, initial.discovery?.query || '');
  return <><div className="tiles" aria-busy={pending}>
    {catalog.entries.map(e => <Link href={'/en/' + e.path} key={e.path}>
      {e.image && <img alt="" src={e.image} loading="lazy" />}
      <div><small>{e.detail}</small><strong>{e.name}</strong></div><ArrowUpRight size={16} />
    </Link>)}
  </div>
  <div ref={sentinel} aria-hidden="true" />
  {error && <p role="status">Couldn’t load more results. <button onClick={retry}>Try again</button></p>}
  </>;
}
