import { backendFetch } from '../../../lib/backend';
export async function POST(request: Request) {
  // Only the same-origin storefront may submit through this server-side API key.
  if (request.headers.get('origin') !== new URL(request.url).origin) {
    return Response.json({ error: { message: 'Invalid request origin.' } }, { status: 403 });
  }
  if (!request.headers.get('content-type')?.includes('application/json')) {
    return Response.json({ error: { message: 'JSON required.' } }, { status: 415 });
  }
  const raw = await request.text();
  if (raw.length > 16000) return Response.json({ error: { message: 'Request too large.' } }, { status: 413 });
  let payload;
  try { payload = JSON.parse(raw); } catch {
    return Response.json({ error: { message: 'Invalid request.' } }, { status: 400 });
  }
  try {
    const result = await backendFetch('request-ticket/', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(payload) });
    if (result.status >= 500) throw new Error('Backend unavailable');
    return Response.json(await result.json(), { status: result.status, headers: { 'Cache-Control': 'no-store' } });
  } catch {
    return Response.json({ error: { message: 'Unable to submit your request. Please try again shortly.' } }, { status: 503 });
  }
}
