'use client';
import { useState, type FormEvent } from 'react';
import type { Fixture } from './data';
export function TicketRequestForm({ event }: { event: Fixture }) {
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState('');
  const [sent, setSent] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setPending(true); setMessage('');
    const fields = Object.fromEntries(new FormData(e.currentTarget));
    try {
      const response = await fetch('/api/ticket-request', {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ ...fields, event_id: event.id, event_name: event.title, event_date: event.date || 'To be confirmed', venue: event.venue, locale: 'en' }),
      });
      const body = await response.json();
      if (!response.ok) {
        const details = body.error?.details;
        throw new Error(details ? Object.values(details).flat().join(' ') : body.error?.message || 'Your request could not be submitted.');
      }
      setSent(true); setMessage(body.data.detail);
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Please try again.'); }
    finally { setPending(false); }
  }
  return <section className="requestPanel"><h2>Request tickets</h2><p>Send your requirements to our team. This request does not reserve tickets or take payment.</p>
    {sent ? <p role="status">{message}</p> : <form onSubmit={submit}>
      <label>Full name<input name="full_name" required maxLength={255} autoComplete="name" /></label>
      <label>Email<input name="email" type="email" required maxLength={255} autoComplete="email" /></label>
      <label>Phone (optional)<input name="phone" type="tel" maxLength={64} autoComplete="tel" /></label>
      <label>Tickets<input name="quantity" type="number" min="1" max="50" defaultValue="2" required /></label>
      <label>Seating preferences (optional)<input name="seating" maxLength={500} /></label>
      <label>Message (optional)<textarea name="message" maxLength={2000} /></label>
      <button disabled={pending}>{pending ? 'Sending…' : 'Send ticket request'}</button>
      {message && <p role="alert">{message}</p>}
    </form>}
  </section>;
}
