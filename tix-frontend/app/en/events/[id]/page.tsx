import Link from 'next/link';
import { notFound } from 'next/navigation';
import { getEventCatalog } from '../../../../lib/catalog';
import { date } from '../../../data';
import { TicketRequestForm } from '../../../ticket-request';
export default async function EventPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const catalog = await getEventCatalog(id);
  if (!catalog.available) return <main id="main-content" tabIndex={-1} className="wrap inner"><h1>Event temporarily unavailable</h1><p>Please try again shortly.</p><Link href="/en/events">Back to events</Link></main>;
  const event = catalog.events.find(e => e.id === id);
  if (!event) notFound();
  return <><div className="banner"><div className="wrap"><Link href="/en/events">All events</Link><h1>{event.title}</h1><p>{date(event.date)} {event.time} · {[event.venue, event.city].filter(Boolean).join(', ')}</p></div></div>
    <main id="main-content" tabIndex={-1} className="wrap inner"><TicketRequestForm event={event} /></main></>;
}
