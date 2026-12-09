# Tixtransfer

One repository for the Tixtransfer website and API.

```text
tixtransfer/
├── tix-backend/   # Django API, administration, and MySQL configuration
└── tix-frontend/  # Next.js storefront
```

## Local setup

Backend (terminal 1):

```sh
cd tix-backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# Configure .env from .env.example on a fresh checkout.
python manage.py migrate
python manage.py runserver 127.0.0.1:8000
```

Frontend (terminal 2):

```sh
cd tix-frontend
npm ci
# Configure .env.local from .env.example on a fresh checkout.
npm run dev
```

Local environment files are already configured on this development machine.
The frontend is http://localhost:3002; administration is http://127.0.0.1:8000/admin/.
Create your first administrator with `python manage.py create_admin --email you@example.com --password YOUR_PASSWORD` in tix-backend.
The backend connects to the local `tixtransfer` MySQL database, with catalog data managed through the admin sync screen.
Credentials and databases are not included in Git.

Set frontend `BACKEND_URL` to the Django origin, `BACKEND_API_KEY` to its `API_KEY`,
and `BACKEND_PUBLIC_URL` to the browser-accessible backend origin for uploaded images.
Keep the API key server-side. Configure Django hosts and origins for production.

The connected flow is catalog browsing → local event details → ticket requests.
Catalog data comes from Django; no preview fixtures are used. Ticket requests do not
reserve inventory or take payment. Checkout and account UI screens remain future work;
the backend APIs are retained. Legal/support footer links still use the existing website.

## Checks and deployment

Run `python manage.py check` in tix-backend and `npm run typecheck` / `npm run build`
in tix-frontend. Deploy Next.js with project root **tix-frontend** and Django with
project root **tix-backend**. See [backend setup](tix-backend/README.md) for more detail.

## Storefront architecture — content and discovery

`storefront/` in the backend owns bounded public projections, durable MySQL snapshots,
and a coalesced rebuild queue. It reuses the catalog models and serializers.
Navigation (`/api/public/layout/`) and homepage (`/api/public/pages/home/`) read stored
JSON only; a missing snapshot returns an uncached 503, and a failed rebuild keeps
the previous snapshot. The homepage contains at most 24 upcoming events and small
guide selections. Each snapshot has a 50 KB uncompressed payload limit.

After migrations, build the initial snapshots and keep a worker running:

```sh
cd tix-backend
.venv/bin/python manage.py storefront_worker --once --rebuild
.venv/bin/python manage.py storefront_worker
```

Catalog model saves/deletes request rebuilds transactionally. The worker also refreshes
time-dependent content every minute. Bulk updates that bypass model signals must
call `storefront.jobs.request_rebuild()` in their transaction. Run the worker under
a process supervisor in production; it makes no supplier sync calls. Redis uses
the existing environment-specific Django cache configuration; local development
can use its database snapshot fallback. The new endpoints retain server-side API-key
authentication, and do not expose that key to the browser.

Next.js root navigation now receives only its small guide selection. Homepage data
is scoped to the homepage; event detail requests fetch one event directly. Search
and guide routes use `/api/app/discovery/`, a dynamic read endpoint separate from
prebuilt public page snapshots. Each event/directory window contains at most 24 rows;
search, city and date filters run in Django before pagination. A rebuildable
`GuideEntry` index resolves existing name-based routes without loading every catalog
collection. The snapshot worker refreshes that index alongside navigation.

The Next.js `/api/discovery` handler keeps the backend key server-side. Existing
calendar rows and guide tiles progressively load subsequent windows on scrolling;
suggestions and recently viewed guides use bounded index queries. No storefront CSS,
fonts, hero, cards or navigation design is changed by this architecture migration.
The legacy whole-catalog frontend loader has been removed.

Independent HTML/CDN caching, signed invalidation, dedicated live/app pools, and
production Redis enforcement are subsequent phases. Responses deliberately use
`no-store` until those invalidation paths are implemented together. The discovery
endpoint does not contact the supplier. Its city facet is capped at 250 values and
offset pagination is capped at 100,000; these limits bound request size/work while
cursor pagination and larger-city faceting remain possible extensions.

Catalog imports use batched venue/event writes and skip inline CMS venue/performer
page generation. Admin edits retain their normal CMS behavior. Supplier requests
remain sequential, with the supported 50-row venue page size and no artificial
batch delays. Progress separates supplier fetching from database saving; a full
import duration depends on the provider's page count and response times.

Measured locally on 2026-12-09: a full refresh of the existing catalog completed in
164.93 seconds, including 135.71 seconds waiting across 44 supplier requests.
It processed 1,667 events; this is a refresh measurement, not a clean-database
initial-import benchmark. The supplier rejected venue `limit=100` with HTTP 403
and accepted `limit=50`. The alternative `/api/all-events` returned 10 rows per
page across 689 pages, so it is not used as a faster replacement. A guaranteed
two-minute full import requires a faster supplier response or a supported bulk/delta feed.
