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

A teammate's `.env.admin` file does **not** populate their database. After configuring
`tix-backend/.env` for their own `tixtransfer` database, run these commands from
`tix-backend`:

```sh
python manage.py migrate
python manage.py bootstrap_admin
```

The setup command reads `ADMIN_EMAIL` and `ADMIN_PASSWORD` from `tix-backend/.env.admin`,
or from the repository-root `.env.admin` if there is no backend copy. An explicit
`--credentials /path/to/.env.admin` overrides discovery. Existing matching accounts
are left unchanged; use `--reset-password` explicitly to change an existing admin's
password. Sign in through `/admin/`, using the email in that file. The file stays
ignored, and its password is never printed by the command.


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
the previous snapshot. The automatic homepage selects 24 upcoming events and small guide selections.
Manual cards may reference additional upcoming events within the same payload budget. Each snapshot has a 50 KB uncompressed payload limit.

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

Django and Next.js now share Redis-backed data caches. Snapshot changes queue durable,
signed invalidation deliveries; the worker retries failed deliveries. Next.js advances
cache generations so late requests cannot restore stale entries. HTTP responses remain
`no-store`; HTML/CDN caching and dedicated live/app pools remain subsequent phases.
Configure `STOREFRONT_REDIS_URL`, `STOREFRONT_CACHE_PREFIX`, and the same random
`STOREFRONT_REVALIDATE_SECRET` (at least 32 characters) in both applications. Set backend
`STOREFRONT_REVALIDATE_URL` to the frontend `/api/revalidate` endpoint. Use distinct
prefixes per environment. Production requires shared Redis configuration; development
can fall back to database/API reads when Redis is unavailable. The discovery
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

## Homepage editing

Open **Admin → Website → Storefront editor** (`/admin/storefront/homepage/`).
Choose a section to edit its heading, visibility, cards, text, images, or card order.
Search the synced catalog when adding competitions, clubs, artists, venues or events.
Editing cards switches the section to manual selection, which catalog sync preserves.
Choose Automatic to restore catalog selection. Recently viewed cards remain personal
to each visitor; administrators can rename or hide that section.

Champions League, Premier League and Serie A lead the automatic competition selection
when available. Clubs and artists are classified using catalog category relationships.
Only actual imported records are shown; the full directories remain paginated.
Keep `storefront_worker` running to publish edits and deliver cache invalidations.

If a copied database produces a saved-connection `InvalidToken` error, its credentials
may have been encrypted with a different Django `SECRET_KEY`. In API & sync, re-enter
the raw supplier API key and save it on that installation. Restart backend and sync
workers after environment changes. Never commit encryption secrets or provider keys.

The storefront editor also manages header navigation, footer groups, section order,
view-all links, and custom text/image sections. Custom sections can be created, hidden,
reordered or deleted. Built-in sections can be hidden without deleting catalog data.
Image uploads use the existing validated CMS media pipeline.

**Brand & site settings** (`/admin/storefront/settings/`) controls the site name, logo,
footer description, default SEO title/description, header actions, hero copy, search
placeholder, homepage note, and default event photography. These values are included
in the stored layout/home projections and use the shared invalidation path.

Catalog record creation and editing remain in Events, Competitions, Clubs & artists,
Venues and Categories, linked directly from the editor. The original homepage CMS
templates remain labelled as legacy; use the Storefront editor for this Next.js site.
The editor manages content within supported layouts; new application behavior or new
layout types still require code.
