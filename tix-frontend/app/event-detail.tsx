import Link from 'next/link';
import {notFound} from 'next/navigation';
import {getEventCatalog} from '../lib/catalog';
import {date} from './data';
import {TicketRequestForm} from './ticket-request';
export async function EventDetail({id}:{id:string}) {
  const catalog=await getEventCatalog(id);
  if(!catalog.available)throw new Error('Event temporarily unavailable');
  const event=catalog.events.find(e=>e.id===id);
  if(!event)notFound();
  return <><div className="banner"><div className="wrap"><Link href="/en/advance-search">All events</Link><h1>{event.title}</h1><p>{date(event.date)} {event.time} · {[event.venue,event.city].filter(Boolean).join(', ')}</p></div></div><main id="main-content" tabIndex={-1} className="wrap inner"><TicketRequestForm event={event}/></main></>;
}
