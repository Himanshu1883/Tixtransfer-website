import { getDiscoveryCatalog } from '../../../lib/catalog';

export async function GET(request: Request) {
  const source = new URL(request.url).searchParams;
  const query = new URLSearchParams();
  for (const key of ['path', 'q', 'category', 'city', 'from', 'offset', 'mode', 'paths']) {
    const value = source.get(key);
    if (value !== null) {
      if (value.length > (key === 'paths' ? 1805 : 300)) return Response.json({error: 'Invalid search value'}, {status: 400});
      query.set(key, value);
    }
  }
  const catalog = await getDiscoveryCatalog(query.toString());
  return Response.json(catalog, {status: catalog.available ? 200 : 503, headers: {'Cache-Control': 'no-store'}});
}
