import 'server-only';

export async function backendFetch(path: string, init: RequestInit = {}) {
  const base = process.env.BACKEND_URL;
  const key = process.env.BACKEND_API_KEY;
  if (!base || !key) throw new Error('Backend connection is not configured');
  const headers = new Headers(init.headers);
  headers.set('x-api-key', key);
  headers.set('accept', 'application/json');
  return fetch(new URL('/api/' + path, base), {
    ...init, headers, cache: 'no-store', redirect: 'error', signal: init.signal ?? AbortSignal.timeout(15000),
  });
}
