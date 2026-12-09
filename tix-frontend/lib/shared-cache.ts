import 'server-only';
import { createHash, randomUUID } from 'node:crypto';
import { createClient } from 'redis';

type Client = ReturnType<typeof createClient>;
let client: Client | undefined;
let connecting: Promise<Client> | undefined;
let retryAfter = 0;
const prefix = () => process.env.STOREFRONT_CACHE_PREFIX || 'tt:local:storefront:v1';
export const CACHE_TAGS = ['snapshot:layout', 'snapshot:home', 'discovery'] as const;
export type CacheTag = typeof CACHE_TAGS[number];

async function connection(): Promise<Client> {
  if (client?.isReady) return client;
  if (connecting) return connecting;
  const url = process.env.STOREFRONT_REDIS_URL;
  if (!url || Date.now() < retryAfter) throw new Error('Shared cache unavailable');
  const next = createClient({url, disableOfflineQueue: true, socket: {connectTimeout: 300, reconnectStrategy: false}});
  next.on('error', () => {}); // Never log connection URLs/passwords.
  connecting = next.connect().then(() => {client = next; return next;}).catch(() => {
    retryAfter = Date.now() + 2000;
    if (next.isOpen) next.destroy();
    throw new Error('Shared cache unavailable');
  }).finally(() => {connecting = undefined;});
  return connecting;
}

export async function sharedCatalog<T extends {available: boolean}>(tag: CacheTag, identity: string, ttl: number, load: () => Promise<T>, cacheable: (value: T) => boolean = value => value.available): Promise<T> {
  if (!process.env.STOREFRONT_REDIS_URL && process.env.STOREFRONT_CACHE_REQUIRED === '1')
    throw new Error('STOREFRONT_REDIS_URL is required');
  let redis: Client;
  let key: string;
  let owner = false;
  const token = randomUUID();
  try {
    redis = (await connection()).withCommandOptions({timeout: 500}) as Client;
    const version = await redis.get(prefix() + ':tag:' + tag) || '0';
    const hash = createHash('sha256').update(JSON.stringify([process.env.BACKEND_URL, process.env.BACKEND_PUBLIC_URL, identity])).digest('hex');
    key = `${prefix()}:next:v2:${tag}:${version}:${hash}`;
    const cached = await redis.get(key);
    if (cached !== null) return JSON.parse(cached) as T;
    owner = await redis.set(key + ':lock', token, {NX: true, EX: 10}) === 'OK';
    if (!owner) {
      for (let attempt = 0; attempt < 10; attempt++) {
        await new Promise(resolve => setTimeout(resolve, 50));
        const filled = await redis.get(key);
        if (filled !== null) return JSON.parse(filled) as T;
      }
    }
  } catch {
    return load(); // Database-backed API remains available during Redis outages.
  }
  try {
    const value = await load();
    if (owner && cacheable(value)) {
      try { await redis.set(key, JSON.stringify(value), {EX: ttl}); } catch {}
    }
    return value;
  } finally {
    if (owner) {
      try {await redis.eval("if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) else return 0 end", {keys: [key + ':lock'], arguments: [token]});} catch {}
    }
  }
}

export async function invalidateTags(tags: CacheTag[], id: string) {
  const redis = (await connection()).withCommandOptions({timeout: 500});
  // Duplicate deliveries are safe; older deliveries can only invalidate again, never restore stale bytes.
  await redis.eval(`if redis.call('EXISTS', KEYS[1]) == 1 then return 0 end
    for i = 2, #KEYS do redis.call('INCR', KEYS[i]) end
    redis.call('SET', KEYS[1], '1', 'EX', 86400)
    return 1`, {keys: [prefix() + ':delivery:' + id, ...tags.map(tag => prefix() + ':tag:' + tag)], arguments: []});
}
