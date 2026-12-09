import { createHmac, timingSafeEqual } from 'node:crypto';
import { CACHE_TAGS, invalidateTags, type CacheTag } from '../../../lib/shared-cache';
export const runtime = 'nodejs';

export async function POST(request: Request) {
  const secret = process.env.STOREFRONT_REVALIDATE_SECRET;
  if (!secret || secret.length < 32) return Response.json({error: 'Invalidation is not configured'}, {status: 503});
  if (Number(request.headers.get('content-length') || 0) > 4096) return new Response(null, {status: 413});
  const timestamp = request.headers.get('x-tix-timestamp') || '';
  const signature = request.headers.get('x-tix-signature') || '';
  if (!/^\d{10}$/.test(timestamp) || Math.abs(Date.now() / 1000 - Number(timestamp)) > 300 || !/^[a-f0-9]{64}$/.test(signature))
    return new Response(null, {status: 401});
  const reader = request.body?.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  if (reader) {
    while (true) {
      const {done, value} = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > 4096) {await reader.cancel(); return new Response(null, {status: 413});}
      chunks.push(value);
    }
  }
  const body = Buffer.concat(chunks).toString('utf8');
  const expected = createHmac('sha256', secret).update(timestamp + '.' + body).digest();
  if (!timingSafeEqual(expected, Buffer.from(signature, 'hex'))) return new Response(null, {status: 401});
  let data;
  try {data = JSON.parse(body);} catch {return new Response(null, {status: 400});}
  if (!data || typeof data !== 'object' || data.version !== 1 || typeof data.id !== 'string' || !/^[a-f0-9]{32}$/.test(data.id) || !Array.isArray(data.tags) || !data.tags.length || data.tags.length > 3 || data.tags.some((tag: string) => !CACHE_TAGS.includes(tag as CacheTag)))
    return new Response(null, {status: 400});
  try {await invalidateTags(data.tags, data.id);} catch {return Response.json({error: 'Shared cache unavailable; retry delivery'}, {status: 503});}
  return Response.json({ok: true}, {headers: {'Cache-Control': 'no-store'}});
}
