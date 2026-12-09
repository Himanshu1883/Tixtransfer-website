'use client';
import Link from 'next/link';
export default function ErrorPage({retry}: {error: unknown; retry: () => void}) {
  return <main id="main-content" tabIndex={-1} className="wrap inner"><section className="emptyState"><h1>Something didn’t load</h1><p>Please try again. If the problem continues, return to the homepage.</p><button onClick={retry}>Try again</button><Link href="/en">Back to homepage</Link></section></main>;
}
