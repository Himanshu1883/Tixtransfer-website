import Link from 'next/link';
import { notFound, permanentRedirect } from 'next/navigation';
import { getEventCatalog } from '../../../../lib/catalog';
import { booking } from '../../../data';
export default async function EventPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const catalog = await getEventCatalog(id);
  if (!catalog.available) return <main id="main-content" tabIndex={-1} className="wrap inner"><h1>Event temporarily unavailable</h1><p>Please try again shortly.</p><Link href="/en/advance-search">Back to events</Link></main>;
  const event = catalog.events.find(e => e.id === id);
  if (!event) notFound();
  permanentRedirect(booking(event));
}
