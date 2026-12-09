import Link from 'next/link';
import { Search } from 'lucide-react';
export default function NotFound() {
  return <main id="main-content" tabIndex={-1} className="wrap inner"><section className="emptyState"><Search size={32} aria-hidden="true"/><h1>We couldn’t find that page</h1><p>The link may have changed. Explore the event calendar or return to the homepage.</p><Link href="/en/advance-search">Explore events →</Link><Link href="/en">Back to homepage</Link></section></main>;
}
